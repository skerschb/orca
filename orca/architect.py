#!/usr/bin/env python3
"""
Architect mode: interactive planning interview that captures project context,
component structure, architecture, API contracts, and creates all necessary
repository scaffolding and artifacts.

Phase 1 (this script):
  interview → architecture config → repo creation → intake.yaml + OpenAPI docs + doc tasks

Phase 2 (Claude Code):
  explore repos → plan.md + implementation tasks
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


# ─── Root resolution ─────────────────────────────────────────────────────────

def _aitools_root() -> Path:
    override = os.environ.get("AITOOLS_HOME")
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).parent.parent


def _dirs() -> tuple[Path, Path, Path, Path]:
    root = _aitools_root()
    return (
        root / "architect" / "sessions",
        root / "architect" / "docs" / "API",
        root / "architect" / "architectures",
        root,
    )


DEFAULT_CODE_ROOT = Path("~/Code")


# ─── Pause / resume support ──────────────────────────────────────────────────

class _Pause(BaseException):
    """Raised on Ctrl-C during an interview to trigger save-and-exit."""


def _draft_path(project_slug: str) -> Path:
    _, _, arch_dir, _ = _dirs()
    return arch_dir / f"{project_slug}-draft.json"


def _save_draft(project_slug: str, state: dict) -> None:
    _, _, arch_dir, _ = _dirs()
    arch_dir.mkdir(parents=True, exist_ok=True)
    path = _draft_path(project_slug)
    state["saved_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    path.write_text(json.dumps(state, indent=2))


def _load_draft(project_slug: str) -> dict | None:
    path = _draft_path(project_slug)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _delete_draft(project_slug: str) -> None:
    path = _draft_path(project_slug)
    if path.exists():
        path.unlink()


# ─── Shared helpers ──────────────────────────────────────────────────────────

def slugify(text: str, max_len: int = 48) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")[:max_len]


def _endpoint_slug(method: str, path: str) -> str:
    m = re.sub(r"[^a-zA-Z0-9]", "", method.upper())
    p = re.sub(r"[^a-zA-Z0-9]+", "-", path.strip("/").lower()).strip("-")
    return f"{m}_{p}" if p else m


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _yaml_str(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _yaml_list(items: list[str], indent: int = 4) -> str:
    spaces = " " * indent
    if not items:
        return f"{spaces}- (none)"
    return "\n".join(f"{spaces}- {item}" for item in items)


def _shell_quote(path: Path) -> str:
    return "'" + str(path).replace("'", "'\\''") + "'"


# ─── Input helpers ───────────────────────────────────────────────────────────

def ask(hint: str = "", *, required: bool = True, default: str = "") -> str:
    if hint:
        print(f"    ({hint})")
    while True:
        try:
            raw = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            raise _Pause()
        if raw:
            return raw
        if default:
            print(f"    Using default: {default}")
            return default
        if not required:
            return ""
        print("    This field is required.")


def ask_multiline(hint: str = "", *, required: bool = True) -> list[str]:
    print("    (One item per line. Blank line to finish.)")
    if hint:
        print(f"    ({hint})")
    lines: list[str] = []
    while True:
        try:
            line = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            raise _Pause()
        if not line:
            if lines or not required:
                break
            print("    At least one item is required.")
        else:
            lines.append(line)
    return lines


def ask_choice(choices: list[str], default: str) -> str:
    for i, c in enumerate(choices, 1):
        marker = " (default)" if c == default else ""
        print(f"    {i}. {c}{marker}")
    while True:
        try:
            val = input("  > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            raise _Pause()
        if not val:
            return default
        if val.isdigit() and 1 <= int(val) <= len(choices):
            return choices[int(val) - 1]
        matches = [c for c in choices if c.lower() == val]
        if matches:
            return matches[0]
        print(f"    Enter a number (1-{len(choices)}) or the option name.")


def ask_yn(default: bool = True) -> bool:
    return ask_choice(["yes", "no"], default="yes" if default else "no") == "yes"


# ─── Architecture config — read/write ────────────────────────────────────────

def _parse_scalar(s: str) -> object:
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if s == "true":
        return True
    if s == "false":
        return False
    try:
        return int(s)
    except ValueError:
        return s


def load_arch_config(project_slug: str) -> dict | None:
    _, _, arch_dir, _ = _dirs()
    path = arch_dir / f"architecture-{project_slug}.yaml"
    if not path.exists():
        return None

    config: dict = {}
    components: list[dict] = []
    in_components = False
    current: dict | None = None

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line or line.strip().startswith("#"):
            continue
        stripped = line.strip()
        indent = len(raw) - len(raw.lstrip())

        if stripped == "components:":
            in_components = True
            continue

        if in_components:
            if indent == 2 and stripped.startswith("- "):
                if current is not None:
                    components.append(current)
                current = {}
                stripped = stripped[2:]
            if current is not None and ": " in stripped:
                k, _, v = stripped.partition(": ")
                current[k.strip()] = _parse_scalar(v)
        else:
            if ": " in stripped:
                k, _, v = stripped.partition(": ")
                config[k.strip()] = _parse_scalar(v)

    if current is not None:
        components.append(current)
    config["components"] = components
    return config


def _build_arch_yaml(config: dict) -> str:
    lines = [
        "# Auto-generated by orca architect — edit with care.",
        f"project: {_yaml_str(config['project'])}",
        f"display_name: {_yaml_str(config['display_name'])}",
        f"architecture: {_yaml_str(config['architecture'])}",
        f"root_dir: {_yaml_str(config.get('root_dir', ''))}",
    ]
    if config.get("repo_name"):
        lines.append(f"repo_name: {_yaml_str(config['repo_name'])}")
    if config.get("repo_path"):
        lines.append(f"repo_path: {_yaml_str(config['repo_path'])}")
    lines.append(f"created_at: {_yaml_str(config['created_at'])}")
    lines.append("")
    lines.append("components:")
    for comp in config.get("components", []):
        lines.append(f"  - name: {_yaml_str(comp['name'])}")
        if comp.get("description"):
            lines.append(f"    description: {_yaml_str(comp['description'])}")
        if comp.get("role"):
            lines.append(f"    role: {_yaml_str(comp['role'])}")
        if comp.get("repo_name"):
            lines.append(f"    repo_name: {_yaml_str(comp['repo_name'])}")
        if comp.get("repo_path"):
            lines.append(f"    repo_path: {_yaml_str(comp['repo_path'])}")
    return "\n".join(lines) + "\n"


def save_arch_config(project_slug: str, config: dict) -> Path:
    _, _, arch_dir, _ = _dirs()
    arch_dir.mkdir(parents=True, exist_ok=True)
    path = arch_dir / f"architecture-{project_slug}.yaml"
    path.write_text(_build_arch_yaml(config), encoding="utf-8")
    print(f"  wrote: {path}")
    return path


# ─── Repo creation ───────────────────────────────────────────────────────────

def _create_repo(repo_name: str, root_dir: Path) -> Path:
    """Create directory, git init, and orca scaffold. Returns repo path."""
    from orca.ai_repo_init_orchestrator import create_scaffold, InitOptions

    repo_path = root_dir / repo_name

    if repo_path.exists() and any(repo_path.iterdir()):
        print(f"  warning: {repo_path} already exists and is not empty — skipping scaffold.")
        if not (repo_path / ".git").exists():
            subprocess.run(["git", "init", str(repo_path)], check=False, capture_output=True)
        return repo_path

    print(f"  creating: {repo_path}")
    create_scaffold(
        InitOptions(
            project_name=repo_name,
            target_dir=repo_path,
            editors=(),
            provider="claude",
            force=False,
            dry_run=False,
        )
    )
    return repo_path


# ─── Component interview ─────────────────────────────────────────────────────

def _interview_components() -> list[dict]:
    print()
    print("9. What are the main components of this project at a high level?")
    print("   Enter each as:  ComponentName — brief description")
    print("   (Blank line to finish.)")
    components: list[dict] = []
    while True:
        try:
            raw = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.")
            raise SystemExit(0)
        if not raw:
            if components:
                break
            print("    At least one component is required.")
            continue
        if " — " in raw:
            name, _, desc = raw.partition(" — ")
        elif " - " in raw:
            name, _, desc = raw.partition(" - ")
        else:
            name, desc = raw, ""
        components.append({"name": name.strip(), "description": desc.strip()})
        print(f"    Added: {name.strip()}")
    return components


# ─── Architecture interview ───────────────────────────────────────────────────

def _interview_monorepo(
    project_name: str,
    project_slug: str,
    components: list[dict],
    existing: dict | None,
) -> dict:
    """Returns a minimal architecture config dict for a monorepo."""

    if existing and existing.get("architecture") == "monorepo":
        print()
        repo_path = existing.get("repo_path", "")
        print(f"  Existing monorepo found: {repo_path}")
        print("  Use this configuration?")
        if ask_yn(default=True):
            return existing

    print()
    print("  Does this monorepo already exist?")
    is_new = ask_choice(["new", "existing"], default="new") == "new"

    if is_new:
        print()
        print("  Root directory for repo creation:")
        root_str = ask(f"default: {DEFAULT_CODE_ROOT}", default=str(DEFAULT_CODE_ROOT))
        root_dir = Path(root_str).expanduser().resolve()

        print()
        print(f"  Monorepo name:")
        default_name = slugify(project_name)
        repo_name = ask(f"default: {default_name}", default=default_name)

        print()
        print("  Primary responsibility of this monorepo:")
        repo_role = ask("One sentence — what does this codebase own?")

        print()
        print(f"  Creating monorepo {repo_name} under {root_dir} ...")
        repo_path = _create_repo(repo_name, root_dir)

        # All components point to the same repo and share the role
        for comp in components:
            comp["repo_name"] = repo_name
            comp["repo_path"] = str(repo_path)
            comp.setdefault("role", repo_role)

        return {
            "architecture": "monorepo",
            "root_dir": str(root_dir),
            "repo_name": repo_name,
            "repo_path": str(repo_path),
            "components": components,
        }

    else:
        print()
        print("  Path to the existing monorepo:")
        repo_str = ask("absolute or ~ path")
        repo_path = Path(repo_str).expanduser().resolve()
        if not repo_path.exists():
            print(f"  warning: {repo_path} does not exist.")

        repo_name = repo_path.name
        for comp in components:
            comp["repo_name"] = repo_name
            comp["repo_path"] = str(repo_path)

        return {
            "architecture": "monorepo",
            "root_dir": str(repo_path.parent),
            "repo_name": repo_name,
            "repo_path": str(repo_path),
            "components": components,
        }


def _interview_distributed(
    project_name: str,
    project_slug: str,
    components: list[dict],
    existing: dict | None,
) -> dict:
    """Returns architecture config dict for a distributed multi-repo project."""

    if existing and existing.get("architecture") == "distributed":
        print()
        print("  Existing distributed architecture found:")
        for comp in existing.get("components", []):
            print(f"    {comp.get('name')} → {comp.get('repo_path', '(no path)')}")
        print("  Use this configuration?")
        if ask_yn(default=True):
            return existing

    print()
    print("  Is this a new project or do repos already exist?")
    is_new = ask_choice(["new", "existing"], default="new") == "new"

    if is_new:
        print()
        print("  Root directory for repo creation:")
        root_str = ask(f"default: {DEFAULT_CODE_ROOT}", default=str(DEFAULT_CODE_ROOT))
        root_dir = Path(root_str).expanduser().resolve()

        print()
        print("  Map each component to a repository name and role:")
        for comp in components:
            default_repo = slugify(comp["name"], max_len=40)
            print(f"\n  {comp['name']}:")
            print("  Primary responsibility (one sentence):")
            comp["role"] = ask(f"What does {comp['name']} own?")
            print("  Repo name:")
            repo_name = ask(f"default: {default_repo}", default=default_repo)
            comp["repo_name"] = repo_name
            comp["repo_path"] = str(root_dir / repo_name)

        print()
        print("  Creating repositories ...")
        for comp in components:
            repo_path = _create_repo(comp["repo_name"], root_dir)
            comp["repo_path"] = str(repo_path)

        return {
            "architecture": "distributed",
            "root_dir": str(root_dir),
            "components": components,
        }

    else:
        print()
        print("  Enter the path and role for each component's repository:")
        root_dir_str = ""
        for comp in components:
            print(f"\n  {comp['name']} — repo path:")
            repo_str = ask("absolute or ~ path")
            repo_path = Path(repo_str).expanduser().resolve()
            if not repo_path.exists():
                print(f"  warning: {repo_path} does not exist.")
            comp["repo_name"] = repo_path.name
            comp["repo_path"] = str(repo_path)
            if not root_dir_str:
                root_dir_str = str(repo_path.parent)
            if not comp.get("role"):
                print(f"  Primary responsibility of {comp['name']}:")
                comp["role"] = ask("One sentence — blank to skip", required=False)

        return {
            "architecture": "distributed",
            "root_dir": root_dir_str,
            "components": components,
        }


def _interview_architecture(
    arch_type: str | None,
    project_name: str,
    project_slug: str,
    components: list[dict],
    existing: dict | None,
) -> dict:
    """Conduct the full architecture interview. Returns architecture config dict."""

    if arch_type is None:
        print()
        print("10. What architecture will this project use?")
        arch_type = ask_choice(["monorepo", "distributed"], default="monorepo")
    else:
        print()
        print(f"10. Architecture: {arch_type} (from --architecture flag)")

    if arch_type == "monorepo":
        config = _interview_monorepo(project_name, project_slug, components, existing)
    else:
        config = _interview_distributed(project_name, project_slug, components, existing)

    config["project"] = project_slug
    config["display_name"] = project_name
    config["created_at"] = _now_iso()
    return config


# ─── Contract / endpoint interview ───────────────────────────────────────────

def _parse_endpoint_input(text: str, contract_type: str) -> tuple[str, str]:
    text = text.strip()
    if contract_type == "grpc":
        return "RPC", text
    parts = text.split(None, 1)
    if len(parts) == 2:
        return parts[0].upper(), parts[1]
    return "CALL", text


def _find_existing_version(
    api_docs_dir: Path, service: str, method: str, path: str, exposure: str
) -> str | None:
    doc_dir = api_docs_dir / exposure / slugify(service) / _endpoint_slug(method, path)
    if not doc_dir.exists():
        return None
    best: tuple[int, int, int] | None = None
    for f in doc_dir.glob("v*.yaml"):
        m = re.match(r"v(\d+)\.(\d+)\.(\d+)\.yaml$", f.name)
        if m:
            t = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if best is None or t > best:
                best = t
    return f"{best[0]}.{best[1]}.{best[2]}" if best else None


def _bump_version(version: str, bump: str) -> str:
    ma, mi, pa = (int(x) for x in version.split("."))
    if bump == "major":
        return f"{ma + 1}.0.0"
    if bump == "minor":
        return f"{ma}.{mi + 1}.0"
    return f"{ma}.{mi}.{pa + 1}"


def _interview_endpoint(
    contract_type: str,
    service_name: str,
    api_docs_dir: Path,
    component_names: list[str],  # non-empty only for distributed
) -> dict | None:
    if contract_type == "rest":
        hint = "METHOD /path — e.g. POST /api/v1/orders (blank to finish)"
    elif contract_type == "grpc":
        hint = "RPC method name — e.g. GetUser (blank to finish)"
    elif contract_type == "graphql":
        hint = "TYPE OperationName — e.g. Mutation CreateOrder (blank to finish)"
    else:
        hint = "Operation name or path (blank to finish)"

    print()
    print("    Endpoint:")
    raw = ask(hint, required=False)
    if not raw:
        return None

    method, path = _parse_endpoint_input(raw, contract_type)

    print()
    print("    Exposure:")
    exposure = ask_choice(["external", "internal"], default="external")

    existing = _find_existing_version(api_docs_dir, service_name, method, path, exposure)
    if existing:
        print()
        print(f"    Found existing doc at v{existing}.")
        print("    Release type:")
        bump = ask_choice(["major", "minor", "patch"], default="minor")
        version = _bump_version(existing, bump)
        is_new = False
        bump_type: str | None = bump
        print(f"    New version: {version}")
    else:
        version = "1.0.0"
        is_new = True
        bump_type = None

    print()
    print("    Description:")
    description = ask("What does this endpoint do?")

    print()
    print("    Allowed consumers:")
    consumers = ask_multiline("Service names or teams — blank to skip", required=False)

    # For distributed architectures, ask which component owns this endpoint
    component: str | None = None
    if len(component_names) > 1:
        print()
        print("    Which component owns this endpoint?")
        component = ask_choice(component_names, default=component_names[0])
    elif component_names:
        component = component_names[0]

    return {
        "method": method,
        "path": path,
        "description": description,
        "exposure": exposure,
        "consumers": consumers,
        "version": version,
        "is_new": is_new,
        "bump_type": bump_type,
        "component": component,
    }


def _interview_contract(
    api_docs_dir: Path,
    component_names: list[str],
) -> dict | None:
    print()
    print("  Contract type:")
    contract_type = ask_choice(["rest", "grpc", "graphql", "other"], default="rest")

    print()
    print("  Service or API name:")
    service_name = ask("e.g. OrderService, user-service, PaymentsAPI")

    endpoints: list[dict] = []
    print()
    print(f"  Add endpoints for {service_name}:")
    while True:
        ep = _interview_endpoint(contract_type, service_name, api_docs_dir, component_names)
        if ep is None:
            break
        endpoints.append(ep)
        print(f"    Added: {ep['method']} {ep['path']}  v{ep['version']}  ({ep['exposure']})")

    if not endpoints:
        print("  (No endpoints added — skipping this contract.)")
        return None

    return {"contract_type": contract_type, "service_name": service_name, "endpoints": endpoints}


def _interview_contracts(api_docs_dir: Path, component_names: list[str]) -> list[dict]:
    print()
    print("  Does this project expose any APIs or service contracts?")
    if ask_choice(["yes", "no"], default="no") == "no":
        return []

    contracts: list[dict] = []
    while True:
        contract = _interview_contract(api_docs_dir, component_names)
        if contract:
            contracts.append(contract)
        print()
        print("  Add another contract?")
        if ask_choice(["yes", "no"], default="no") == "no":
            break

    return contracts


# ─── OpenAPI YAML ────────────────────────────────────────────────────────────

def _build_openapi_yaml(
    endpoint: dict,
    service_name: str,
    contract_type: str,
    session_id: str,
    project_name: str,
) -> str:
    method = endpoint["method"]
    path = endpoint["path"]
    description = endpoint["description"]
    exposure = endpoint["exposure"]
    consumers = endpoint["consumers"]
    version = endpoint["version"]

    title = f"{service_name} — {method} {path}"
    consumers_block = (
        "\n".join(f"    - {_yaml_str(c)}" for c in consumers)
        if consumers
        else "    - \"(any)\""
    )

    if contract_type == "rest":
        http_method = method.lower() if method != "CALL" else "post"
        body = (
            f"paths:\n"
            f"  {path}:\n"
            f"    {http_method}:\n"
            f"      summary: {_yaml_str(description)}\n"
            f"      description: \"\"\n"
            f"      responses:\n"
            f"        \"200\":\n"
            f"          description: \"Success\"\n"
        )
    elif contract_type == "grpc":
        body = (
            f"x-grpc:\n"
            f"  service: {_yaml_str(service_name)}\n"
            f"  method: {_yaml_str(path)}\n"
            f"  description: {_yaml_str(description)}\n"
        )
    elif contract_type == "graphql":
        op = method.lower() if method != "CALL" else "query"
        body = (
            f"x-graphql:\n"
            f"  operation-type: {op}\n"
            f"  operation-name: {_yaml_str(path)}\n"
            f"  description: {_yaml_str(description)}\n"
        )
    else:
        body = (
            f"x-contract:\n"
            f"  operation: {_yaml_str(f'{method} {path}')}\n"
            f"  description: {_yaml_str(description)}\n"
        )

    return (
        f'openapi: "3.1.0"\n'
        f"info:\n"
        f"  title: {_yaml_str(title)}\n"
        f"  version: {_yaml_str(version)}\n"
        f"  description: {_yaml_str(description)}\n"
        f"  x-service: {_yaml_str(service_name)}\n"
        f"  x-contract-type: {_yaml_str(contract_type)}\n"
        f"  x-exposure: {_yaml_str(exposure)}\n"
        f"  x-allowed-consumers:\n"
        f"{consumers_block}\n"
        f"  x-session: {_yaml_str(session_id)}\n"
        f"  x-project: {_yaml_str(project_name)}\n"
        f"\n"
        f"{body}"
    )


# ─── Doc writing ─────────────────────────────────────────────────────────────

def _repo_path_for_endpoint(arch_config: dict, endpoint: dict) -> Path | None:
    """Return the project repo path where this endpoint's docs should be written."""
    arch = arch_config.get("architecture", "monorepo")
    if arch == "monorepo":
        p = arch_config.get("repo_path", "")
        return Path(p) if p else None

    component_name = endpoint.get("component")
    if not component_name:
        return None
    for comp in arch_config.get("components", []):
        if comp.get("name") == component_name:
            p = comp.get("repo_path", "")
            return Path(p) if p else None
    return None


def _write_endpoint_doc(
    endpoint: dict,
    service_name: str,
    contract_type: str,
    session_id: str,
    project_name: str,
    arch_config: dict,
    api_docs_dir: Path,
) -> tuple[Path, Path | None]:
    """Write OpenAPI YAML to aitools and (if known) to the project repo. Returns both paths."""
    method = endpoint["method"]
    path = endpoint["path"]
    exposure = endpoint["exposure"]
    version = endpoint["version"]
    svc_slug = slugify(service_name)
    ep_slug = _endpoint_slug(method, path)
    filename = f"v{version}.yaml"
    content = _build_openapi_yaml(endpoint, service_name, contract_type, session_id, project_name)

    aitools_dir = api_docs_dir / exposure / svc_slug / ep_slug
    aitools_dir.mkdir(parents=True, exist_ok=True)
    aitools_path = aitools_dir / filename
    aitools_path.write_text(content, encoding="utf-8")
    print(f"  wrote: {aitools_path}")

    repo_path = _repo_path_for_endpoint(arch_config, endpoint)
    project_path_out: Path | None = None
    if repo_path:
        proj_dir = repo_path / "docs" / "api" / exposure / svc_slug / ep_slug
        proj_dir.mkdir(parents=True, exist_ok=True)
        project_path_out = proj_dir / filename
        project_path_out.write_text(content, encoding="utf-8")
        print(f"  wrote: {project_path_out}")

    return aitools_path, project_path_out


# ─── Doc task generation ──────────────────────────────────────────────────────

def _doc_task_id(service_name: str, method: str, path: str) -> str:
    svc = slugify(service_name, max_len=16)
    ep = _endpoint_slug(method, path)[:28]
    return f"DOC-{svc}-{ep}"


def _build_doc_task_yaml(
    endpoint: dict,
    service_name: str,
    contract_type: str,
    project_doc_path: Path | None,
    repo_path: Path | None,
    task_id: str,
) -> str:
    method = endpoint["method"]
    path = endpoint["path"]
    exposure = endpoint["exposure"]
    version = endpoint["version"]

    if project_doc_path and repo_path:
        try:
            rel_doc = str(project_doc_path.relative_to(repo_path))
        except ValueError:
            rel_doc = str(project_doc_path)
        doc_note = f"The document lives at {rel_doc}."
    else:
        doc_note = "The document path will be determined when repos are configured."

    title = f"Document {method} {path} ({service_name})"
    goal = (
        f"Write and maintain the OpenAPI contract document for "
        f"{method} {path} ({exposure}, v{version}). {doc_note}"
    )
    slug = slugify(title, max_len=48)
    created_at = _now_iso()

    doc_path_criterion = (
        f"  - OpenAPI YAML at {rel_doc} is complete and valid\n"
        if project_doc_path and repo_path
        else "  - OpenAPI YAML is complete and valid\n"
    )

    return (
        f"id: {task_id}\n"
        f"slug: {slug}\n"
        f"created_at: {_yaml_str(created_at)}\n"
        f"created_by: architect\n"
        f"source: architect\n"
        f"state: ready\n"
        f"provider: claude\n"
        f"\n"
        f"title: {_yaml_str(title)}\n"
        f"goal: >\n"
        f"  {goal}\n"
        f"\n"
        f"scope:\n"
        f"  allowed_paths:\n"
        f"    - docs/api/**\n"
        f"  forbidden_paths:\n"
        f"    - .env\n"
        f"    - infra/**\n"
        f"    - migrations/**\n"
        f"    - secrets/**\n"
        f"\n"
        f"agents:\n"
        f"  planner: .agent/agents/planner.md\n"
        f"  implementer: .agent/agents/implementer.md\n"
        f"  reviewer: .agent/agents/reviewer.md\n"
        f"\n"
        f"skills:\n"
        f"  - .agent/skills/code-review/SKILL.md\n"
        f"\n"
        f"acceptance_criteria:\n"
        f"{doc_path_criterion}"
        f"  - info.version is {_yaml_str(version)}\n"
        f"  - x-exposure is {_yaml_str(exposure)}\n"
        f"  - x-allowed-consumers lists all known consumers\n"
        f"\n"
        f"flow:\n"
        f"  - planner\n"
        f"  - implementer\n"
        f"  - reviewer\n"
        f"\n"
        f"human_approval_required:\n"
        f"  - touching_forbidden_paths\n"
        f"  - dependency_changes\n"
    )


def _build_doc_task_state(task_id: str) -> str:
    now = _now_iso()
    return json.dumps(
        {
            "task": task_id,
            "status": "ready",
            "current_step": "planner",
            "completed_steps": [],
            "created_at": now,
            "updated_at": now,
        },
        indent=2,
    ) + "\n"


# ─── Intake YAML serialisation ────────────────────────────────────────────────

def _components_yaml_block(components: list[dict]) -> str:
    if not components:
        return "components: []\n"
    lines = ["components:"]
    for c in components:
        lines.append(f"  - name: {_yaml_str(c['name'])}")
        if c.get("description"):
            lines.append(f"    description: {_yaml_str(c['description'])}")
        if c.get("repo_name"):
            lines.append(f"    repo_name: {_yaml_str(c['repo_name'])}")
        if c.get("repo_path"):
            lines.append(f"    repo_path: {_yaml_str(c['repo_path'])}")
    return "\n".join(lines) + "\n"


def _architecture_yaml_block(arch: dict) -> str:
    arch_type = arch.get("architecture", "monorepo")
    lines = [
        "architecture:",
        f"  type: {_yaml_str(arch_type)}",
    ]
    if arch.get("root_dir"):
        lines.append(f"  root_dir: {_yaml_str(arch['root_dir'])}")
    if arch.get("repo_name"):
        lines.append(f"  repo_name: {_yaml_str(arch['repo_name'])}")
    if arch.get("repo_path"):
        lines.append(f"  repo_path: {_yaml_str(arch['repo_path'])}")
    return "\n".join(lines) + "\n"


def _contracts_yaml_block(contracts: list[dict]) -> str:
    if not contracts:
        return "contracts: []\n"
    lines = ["contracts:"]
    for c in contracts:
        lines.append(f"  - contract_type: {_yaml_str(c['contract_type'])}")
        lines.append(f"    service_name: {_yaml_str(c['service_name'])}")
        lines.append(f"    endpoints:")
        for ep in c["endpoints"]:
            lines.append(f"      - method: {_yaml_str(ep['method'])}")
            lines.append(f"        path: {_yaml_str(ep['path'])}")
            lines.append(f"        description: {_yaml_str(ep['description'])}")
            lines.append(f"        exposure: {_yaml_str(ep['exposure'])}")
            lines.append(f"        version: {_yaml_str(ep['version'])}")
            lines.append(f"        is_new: {'true' if ep['is_new'] else 'false'}")
            if ep.get("bump_type"):
                lines.append(f"        bump_type: {_yaml_str(ep['bump_type'])}")
            if ep.get("component"):
                lines.append(f"        component: {_yaml_str(ep['component'])}")
            consumers = ep.get("consumers", [])
            if consumers:
                lines.append("        consumers:")
                for con in consumers:
                    lines.append(f"          - {_yaml_str(con)}")
            else:
                lines.append("        consumers: []")
            doc = ep.get("doc", {})
            if doc:
                lines.append("        doc:")
                lines.append(f"          task_id: {_yaml_str(doc.get('task_id', ''))}")
                lines.append(f"          aitools_path: {_yaml_str(doc.get('aitools_path', ''))}")
                if doc.get("project_path"):
                    lines.append(f"          project_path: {_yaml_str(doc['project_path'])}")
    return "\n".join(lines) + "\n"


def _doc_tasks_yaml_block(doc_tasks: list[dict]) -> str:
    if not doc_tasks:
        return "doc_tasks: []\n"
    lines = ["doc_tasks:"]
    for t in doc_tasks:
        lines.append(f"  - task_id: {_yaml_str(t['task_id'])}")
        lines.append(f"    title: {_yaml_str(t['title'])}")
        lines.append(f"    exposure: {_yaml_str(t['exposure'])}")
        if t.get("project_doc_path"):
            lines.append(f"    project_doc_path: {_yaml_str(t['project_doc_path'])}")
        if t.get("component"):
            lines.append(f"    component: {_yaml_str(t['component'])}")
    return "\n".join(lines) + "\n"


def _build_intake_yaml(
    session_id: str,
    project_name: str,
    project_slug: str,
    answers: dict[str, object],
) -> str:
    created_at = _now_iso()

    def s(key: str) -> str:
        return _yaml_str(str(answers.get(key, "")))

    def lst(key: str) -> str:
        items = answers.get(key, [])
        return _yaml_list(items if isinstance(items, list) else [])

    arch: dict = answers.get("arch_config", {})  # type: ignore[assignment]
    components: list[dict] = arch.get("components", [])
    contracts: list[dict] = answers.get("contracts", [])  # type: ignore[assignment]
    doc_tasks: list[dict] = answers.get("doc_tasks", [])  # type: ignore[assignment]

    return (
        f"session_id: {_yaml_str(session_id)}\n"
        f"created_at: {_yaml_str(created_at)}\n"
        f"\n"
        f"project:\n"
        f"  name: {_yaml_str(project_slug)}\n"
        f"  display_name: {_yaml_str(project_name)}\n"
        f"\n"
        f"interview:\n"
        f"  description: {s('description')}\n"
        f"\n"
        f"  user_and_problem: {s('user_and_problem')}\n"
        f"\n"
        f"  mvp_scope:\n"
        f"{lst('mvp_scope')}\n"
        f"\n"
        f"  out_of_scope:\n"
        f"{lst('out_of_scope')}\n"
        f"\n"
        f"  technical_context:\n"
        f"{lst('technical_context')}\n"
        f"\n"
        f"  sensitive_areas:\n"
        f"{lst('sensitive_areas')}\n"
        f"\n"
        f"  done_definition:\n"
        f"{lst('done_definition')}\n"
        f"\n"
        f"  timeline: {s('timeline')}\n"
        f"\n"
        f"{_components_yaml_block(components)}\n"
        f"{_architecture_yaml_block(arch)}\n"
        f"{_contracts_yaml_block(contracts)}\n"
        f"{_doc_tasks_yaml_block(doc_tasks)}\n"
        f"# Filled in after the Claude Code planning step\n"
        f"plan_artifact: plan.md\n"
        f"tasks_dir: tasks/\n"
    )


# ─── Main interview ───────────────────────────────────────────────────────────

def conduct_interview(
    project_name: str,
    project_slug: str,
    arch_type: str | None,
    existing_arch: dict | None,
    draft: dict | None = None,
) -> dict[str, object]:
    draft = draft or {}
    answers: dict[str, object] = dict(draft.get("answers", {}))
    completed: set[str] = set(draft.get("completed_sections", []))
    saved_components: list[dict] | None = draft.get("components")

    print()
    print("=" * 60)
    print("  Architect — Planning Interview")
    print(f"  Project: {project_name}  ({project_slug})")
    print("=" * 60)
    print()
    if draft:
        print("  Resuming from saved draft.")
    print("  Answer a few questions to capture what you're building.")
    print("  The intake will be saved as a learning artifact in aitools.")
    print("  Press Ctrl-C at any time to save progress and exit.")
    print()

    def _checkpoint() -> None:
        _save_draft(project_slug, {
            "version": 1,
            "project_name": project_name,
            "project_slug": project_slug,
            "arch_type": arch_type,
            "completed_sections": list(completed),
            "answers": answers,
            "components": saved_components,
        })

    # Q1-Q8 — checkpoint after each question
    basic_qs: list[tuple[str, str, str | None]] = [
        ("description",      "1. What are you building?",
         "One or two sentences. Focus on the outcome."),
        ("user_and_problem", "2. Who is the primary user, and what problem does this solve?",
         "e.g. 'Backend engineers managing webhook reliability'"),
        ("done_definition",  "7. What does 'done' look like at the initiative level?", None),
        ("timeline",         "8. What's the timeline pressure?", None),
    ]
    multiline_qs: list[tuple[str, str, str, bool]] = [
        ("mvp_scope",        "3. What's in scope for the MVP?",
         "List the key features or outcomes", True),
        ("out_of_scope",     "4. What's explicitly out of scope?",
         "Blank line to skip", False),
        ("technical_context","5. What are the main technical constraints or existing integrations?",
         "Language, frameworks, external services, databases — blank line to skip", False),
        ("sensitive_areas",  "6. Are there any sensitive or off-limits areas of the codebase?",
         "e.g. billing/, migrations/, auth/ — blank line to skip", False),
    ]

    for key, label, hint in basic_qs:
        if key == "timeline":
            if key not in answers:
                print(label)
                answers[key] = ask_choice(["none", "sprint", "urgent-mvp"], default="none")
                _checkpoint()
            else:
                print(f"  [saved] {label}  → {answers[key]}")
        else:
            if key not in answers:
                print(label)
                answers[key] = ask(hint or "")
                _checkpoint()
            else:
                val = answers[key]
                preview = (val[:60] + "…") if isinstance(val, str) and len(val) > 60 else val
                print(f"  [saved] {label}  → {preview}")
        print()

    for key, label, hint, required in multiline_qs:
        if key not in answers:
            print(label)
            answers[key] = ask_multiline(hint, required=required)
            _checkpoint()
        else:
            items = answers[key]
            count = len(items) if isinstance(items, list) else 1
            print(f"  [saved] {label}  → {count} item(s)")
        print()

    # Components section
    if "components" not in completed:
        saved_components = _interview_components()
        completed.add("components")
        _checkpoint()
    else:
        names = [c["name"] for c in (saved_components or [])]
        print(f"  [saved] Components: {', '.join(names)}")
        print()

    # Architecture section
    if "architecture" not in completed:
        arch_config = _interview_architecture(
            arch_type, project_name, project_slug, saved_components or [], existing_arch
        )
        answers["arch_config"] = arch_config
        completed.add("architecture")
        _checkpoint()
    else:
        arch_config = answers["arch_config"]  # type: ignore[assignment]
        atype = arch_config.get("architecture", {}).get("type", "unknown")
        print(f"  [saved] Architecture: {atype}")
        print()

    # Contracts section
    if "contracts" not in completed:
        _, api_docs_dir, _, _ = _dirs()
        component_names = [c["name"] for c in arch_config.get("components", [])]
        print()
        print("11. API / service contracts")
        answers["contracts"] = _interview_contracts(api_docs_dir, component_names)
        completed.add("contracts")
        _checkpoint()
    else:
        count = len(answers.get("contracts", []))  # type: ignore[arg-type]
        print(f"  [saved] Contracts: {count} defined")
        print()

    return answers


# ─── Session saving ───────────────────────────────────────────────────────────

def save_session(
    session_id: str,
    project_name: str,
    project_slug: str,
    answers: dict[str, object],
) -> Path:
    sessions_dir, api_docs_dir, _, aitools_root = _dirs()
    session_dir = sessions_dir / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "tasks").mkdir(exist_ok=True)

    arch_config: dict = answers.get("arch_config", {})  # type: ignore[assignment]
    contracts: list[dict] = answers.get("contracts", [])  # type: ignore[assignment]
    doc_tasks_info: list[dict] = []

    for contract in contracts:
        service_name = contract["service_name"]
        contract_type = contract["contract_type"]

        for endpoint in contract["endpoints"]:
            aitools_doc, project_doc = _write_endpoint_doc(
                endpoint, service_name, contract_type, session_id,
                project_name, arch_config, api_docs_dir,
            )

            endpoint["doc"] = {
                "task_id": "",
                "aitools_path": str(aitools_doc.relative_to(aitools_root)),
                "project_path": (
                    str(project_doc.relative_to(_repo_path_for_endpoint(arch_config, endpoint)))
                    if project_doc and _repo_path_for_endpoint(arch_config, endpoint)
                    else ""
                ),
            }

            task_id = _doc_task_id(service_name, endpoint["method"], endpoint["path"])
            endpoint["doc"]["task_id"] = task_id

            repo_path = _repo_path_for_endpoint(arch_config, endpoint)
            task_yaml = _build_doc_task_yaml(
                endpoint, service_name, contract_type, project_doc, repo_path, task_id
            )
            state_json = _build_doc_task_state(task_id)

            # Always write to session tasks dir
            (session_dir / "tasks" / f"{task_id}.yaml").write_text(task_yaml, encoding="utf-8")
            print(f"  wrote: {session_dir / 'tasks' / f'{task_id}.yaml'}")

            # Write to project .agent if initialized
            if repo_path and (repo_path / ".agent" / "tasks").exists():
                (repo_path / ".agent" / "tasks" / f"{task_id}.yaml").write_text(task_yaml, encoding="utf-8")
                (repo_path / ".agent" / "state" / f"{task_id}.json").write_text(state_json, encoding="utf-8")
                print(f"  wrote: {repo_path / '.agent' / 'tasks' / f'{task_id}.yaml'}")

            doc_tasks_info.append({
                "task_id": task_id,
                "title": f"Document {endpoint['method']} {endpoint['path']} ({service_name})",
                "exposure": endpoint["exposure"],
                "project_doc_path": endpoint["doc"]["project_path"],
                "component": endpoint.get("component", ""),
            })

    answers["doc_tasks"] = doc_tasks_info

    intake_path = session_dir / "intake.yaml"
    intake_path.write_text(
        _build_intake_yaml(session_id, project_name, project_slug, answers), encoding="utf-8"
    )
    print(f"  wrote: {intake_path}")

    readme_path = session_dir / "README.md"
    readme_path.write_text(
        _build_session_readme(session_id, project_name, session_dir, arch_config, doc_tasks_info),
        encoding="utf-8",
    )
    print(f"  wrote: {readme_path}")

    return session_dir


# ─── Session README ───────────────────────────────────────────────────────────

def _build_session_readme(
    session_id: str,
    project_name: str,
    session_dir: Path,
    arch_config: dict,
    doc_tasks: list[dict],
) -> str:
    intake = session_dir / "intake.yaml"
    plan = session_dir / "plan.md"
    tasks_dir = session_dir / "tasks/"

    arch_type = arch_config.get("architecture", "monorepo")

    if arch_type == "monorepo":
        repo_path = arch_config.get("repo_path", "(not set)")
        repos_block = f"**Repository:** `{repo_path}`\n"
        cd_cmd = f"cd {repo_path} && claude"
    else:
        comps = arch_config.get("components", [])
        repo_lines = "\n".join(
            f"- `{c.get('name')}` → `{c.get('repo_path', '(unknown)')}`"
            for c in comps
        )
        repos_block = f"**Repositories:**\n{repo_lines}\n"
        first_path = comps[0].get("repo_path", ".") if comps else "."
        cd_cmd = f"cd {first_path} && claude  # or open each repo separately"

    doc_rows = ""
    if doc_tasks:
        rows = "\n".join(
            f"| `{t['task_id']}` | {t['exposure']} | {t.get('component', '')} |"
            for t in doc_tasks
        )
        doc_rows = (
            f"\n## API Documentation Tasks (pre-created)\n\n"
            f"| Task ID | Exposure | Component |\n"
            f"|---------|----------|-----------|\n"
            f"{rows}\n"
        )

    return (
        f"# Architect Session: {session_id}\n"
        f"\n"
        f"**Project:** {project_name}\n"
        f"{repos_block}\n"
        f"## Next Step — Complete the Plan\n"
        f"\n"
        f"Open Claude Code in the relevant repository and say:\n"
        f"\n"
        f"```\n"
        f"Read {intake} to understand what I'm building.\n"
        f"Explore this repository to understand the existing codebase.\n"
        f"Generate an implementation plan and save it to {plan}.\n"
        f"Create implementation tasks with:\n"
        f"  orca create-task --repo-dir <repo-path> --title \"...\" --goal \"...\" --acceptance \"...\"\n"
        f"Then copy each created task YAML into {tasks_dir}.\n"
        f"(API documentation tasks are already created — see intake.yaml doc_tasks.)\n"
        f"```\n"
        f"\n"
        f"```bash\n"
        f"{cd_cmd}\n"
        f"```\n"
        f"{doc_rows}\n"
        f"## Session Artifacts\n"
        f"\n"
        f"| File | Status | Description |\n"
        f"|------|--------|-------------|\n"
        f"| `intake.yaml` | Ready | Interview answers, components, and architecture |\n"
        f"| `plan.md` | Pending | Implementation plan (written by Claude Code) |\n"
        f"| `tasks/` | Partial | Doc tasks pre-created; impl tasks added by Claude Code |\n"
        f"| `outcome.md` | Future | Retrospective after the work is complete |\n"
    )


# ─── Next-step output ─────────────────────────────────────────────────────────

def print_next_steps(
    session_dir: Path,
    arch_config: dict,
    doc_count: int,
) -> None:
    arch_type = arch_config.get("architecture", "monorepo")
    intake = session_dir / "intake.yaml"

    print()
    print("=" * 60)
    print("  Intake saved.")
    print(f"  Session: {session_dir}")
    if doc_count:
        print(f"  API doc tasks created: {doc_count}")
    print("=" * 60)
    print()

    if arch_type == "monorepo":
        repo_path = arch_config.get("repo_path", ".")
        print(f"  Open Claude Code in your monorepo:")
        print(f"    cd {repo_path} && claude")
    else:
        comps = arch_config.get("components", [])
        print(f"  Open Claude Code in each service repo:")
        for comp in comps:
            print(f"    cd {comp.get('repo_path', '.')} && claude")

    print()
    print(f'  Tell Claude: "Read {intake} and complete the plan."')
    print()


# ─── Task registry ───────────────────────────────────────────────────────────

def _task_registry_path(project_slug: str) -> Path:
    _, _, arch_dir, _ = _dirs()
    return arch_dir / f"project-tasks-{project_slug}.json"


def load_task_registry(project_slug: str) -> dict:
    path = _task_registry_path(project_slug)
    if not path.exists():
        return {"project": project_slug, "last_synced": _now_iso(), "components": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"project": project_slug, "last_synced": _now_iso(), "components": {}}


def save_task_registry(project_slug: str, registry: dict) -> None:
    path = _task_registry_path(project_slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    registry["last_synced"] = _now_iso()
    path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")


def _scan_repo_tasks(repo_path: Path) -> list[dict]:
    """Read task files from a repo's .agent/tasks/ and return a task list."""
    tasks_dir = repo_path / ".agent" / "tasks"
    state_dir = repo_path / ".agent" / "state"
    if not tasks_dir.exists():
        return []

    tasks = []
    for task_file in sorted(tasks_dir.glob("*.yaml")):
        if task_file.name.startswith("."):
            continue
        task_id = task_file.stem

        title = task_id
        for line in task_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("title:"):
                title = str(_parse_scalar(line.split("title:", 1)[1].strip()))
                break

        state = "unknown"
        state_file = state_dir / f"{task_id}.json"
        if state_file.exists():
            try:
                state = json.loads(state_file.read_text(encoding="utf-8")).get("status", "unknown")
            except Exception:
                pass

        tasks.append({"id": task_id, "title": title, "state": state})

    return tasks


def sync_task_registry(project_slug: str, arch_config: dict) -> dict:
    """Scan all component repos and merge task state into the registry."""
    registry = load_task_registry(project_slug)

    for comp in arch_config.get("components", []):
        comp_name = comp["name"]
        repo_path_str = comp.get("repo_path", "")
        if not repo_path_str:
            continue
        repo_path = Path(repo_path_str)
        scanned = _scan_repo_tasks(repo_path)

        existing = {t["id"]: t for t in registry.get("components", {}).get(comp_name, [])}
        for t in scanned:
            if t["id"] in existing:
                existing[t["id"]]["state"] = t["state"]
            else:
                existing[t["id"]] = {**t, "source": "manual"}

        registry.setdefault("components", {})[comp_name] = list(existing.values())

    save_task_registry(project_slug, registry)
    return registry


# ─── Task routing ─────────────────────────────────────────────────────────────

def _rank_components(title: str, goal: str, components: list[dict]) -> list[dict]:
    """Return components sorted by keyword relevance to the task (best first)."""
    text = (title + " " + goal).lower()
    scored: list[tuple[int, dict]] = []
    for comp in components:
        score = 0
        for word in re.sub(r"[^a-z0-9]", " ", comp["name"].lower()).split():
            if len(word) > 3 and word in text:
                score += 3
        for word in re.sub(r"[^a-z0-9]", " ", comp.get("role", "").lower()).split():
            if len(word) > 3 and word in text:
                score += 1
        for word in re.sub(r"[^a-z0-9]", " ", comp.get("description", "").lower()).split():
            if len(word) > 3 and word in text:
                score += 1
        scored.append((score, comp))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored]


def _route_task(title: str, goal: str, components: list[dict]) -> dict | None:
    """Keyword-score the task against component names and roles. Returns best match or None."""
    if len(components) == 1:
        return components[0]
    ranked = _rank_components(title, goal, components)
    scores = []
    text = (title + " " + goal).lower()
    for comp in components:
        s = 0
        for word in re.sub(r"[^a-z0-9]", " ", comp["name"].lower()).split():
            if len(word) > 3 and word in text: s += 3
        for word in re.sub(r"[^a-z0-9]", " ", comp.get("role", "").lower()).split():
            if len(word) > 3 and word in text: s += 1
        scores.append(s)
    scores.sort(reverse=True)
    if scores[0] == 0:
        return None
    if len(scores) < 2 or scores[0] > scores[1]:
        return ranked[0]
    return None  # tie — ambiguous


# ─── Task creation helper ─────────────────────────────────────────────────────

def _create_impl_task(
    repo_path: Path,
    title: str,
    goal: str,
    acceptance: list[str],
    sensitive_areas: list[str] | None = None,
    model: str = "claude",
) -> str | None:
    """Create an implementation task in a repo. Returns task_id or None on failure."""
    from orca.ai_repo_init_orchestrator import create_task, TaskOptions, next_task_id

    if not (repo_path / ".agent").exists():
        print(f"  warning: {repo_path} has no .agent/ — skipping task creation.")
        return None

    tasks_dir = repo_path / ".agent" / "tasks"
    task_id = next_task_id(tasks_dir)
    forbidden = tuple(sensitive_areas or [".env", "infra/**", "migrations/**", "secrets/**"])

    options = TaskOptions(
        repo_dir=repo_path,
        title=title,
        goal=goal,
        task_id=task_id,
        allowed_paths=("src/**", "tests/**"),
        forbidden_paths=forbidden,
        acceptance_criteria=tuple(acceptance) if acceptance else ("TODO: define acceptance criteria",),
        provider=model if model in _SUPPORTED_MODELS else "claude",
        force=False,
        dry_run=False,
    )
    try:
        create_task(options)
        return task_id
    except SystemExit:
        return None


# ─── Project-aware task creation ─────────────────────────────────────────────

def create_task_for_project(project: str) -> None:
    """Interactively create a task routed to the right repo via project architecture."""
    project_name = project.strip()
    project_slug = slugify(project_name)
    arch_config = load_arch_config(project_slug)
    if not arch_config:
        print(f"error: no architecture config found for '{project_name}'.", file=sys.stderr)
        print(f"  Run: orca architect --project \"{project_name}\"", file=sys.stderr)
        raise SystemExit(1)

    components = arch_config.get("components", [])
    if not components:
        print("error: no components defined in architecture.", file=sys.stderr)
        raise SystemExit(1)

    print()
    print(f"  New task for: {project_name}")
    print()

    try:
        print("  Task title:")
        title = ask("")

        print()
        print("  Goal (what observable outcome does this task achieve?):")
        goal = ask("")

        print()
        print("  Acceptance criteria:")
        acceptance = ask_multiline("One per line — blank to skip", required=False)

        print()
        print("  Model to use for this task?")
        model = ask_choice(_SUPPORTED_MODELS, default="claude")
    except _Pause:
        print("\n  Aborted.")
        raise SystemExit(0)

    # Rank components and propose in order
    ranked = _rank_components(title, goal, components)
    chosen: dict | None = None

    try:
        for comp in ranked:
            repo_path = Path(comp.get("repo_path", ""))
            role = comp.get("role", "")
            print()
            print(f"  Route to: {comp['name']}")
            if role:
                print(f"  Role: {role[:72]}")
            print(f"  Repo: {repo_path}")
            print("  Use this component?")
            if ask_yn(default=True):
                chosen = comp
                break
            print("  Trying next match...")

        if chosen is None:
            print()
            print("  No match accepted. Pick a component:")
            names = [c["name"] for c in components]
            chosen_name = ask_choice(names, default=names[0])
            chosen = next(c for c in components if c["name"] == chosen_name)
    except _Pause:
        print("\n  Aborted.")
        raise SystemExit(0)

    repo_path = Path(chosen.get("repo_path", ""))
    if not repo_path.exists():
        print(f"error: repo path does not exist: {repo_path}", file=sys.stderr)
        raise SystemExit(1)

    # Load sensitive areas from latest session intake
    sensitive: list[str] = []
    session_dir = _latest_session_dir(project_slug)
    if session_dir:
        intake_path = session_dir / "intake.yaml"
        if intake_path.exists():
            for line in intake_path.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("- ") and "sensitive" in "".join(
                    intake_path.read_text().splitlines()[
                        max(0, intake_path.read_text().splitlines().index(line) - 5):
                        intake_path.read_text().splitlines().index(line)
                    ]
                ).lower():
                    sensitive.append(line.strip()[2:])

    task_id = _create_impl_task(repo_path, title, goal, acceptance, sensitive, model=model)
    if not task_id:
        raise SystemExit(1)

    # Register in task registry
    registry = load_task_registry(project_slug)
    comp_name = chosen["name"]
    registry.setdefault("components", {}).setdefault(comp_name, []).append(
        {"id": task_id, "title": title, "state": "ready", "source": "manual", "model": model}
    )
    save_task_registry(project_slug, registry)

    print()
    print(f"  Registered in architecture: {comp_name}  (model: {model})")


# ─── First-release task interview ─────────────────────────────────────────────

def _interview_first_release_tasks(arch_config: dict) -> list[dict]:
    """Ask for initial implementation tasks for the first release."""
    components = arch_config.get("components", [])
    if not components:
        return []

    print()
    print("12. First release tasks")
    print("   Define the implementation tasks that agents will execute for v1.")
    print("   (Blank title to finish.)")

    tasks: list[dict] = []
    num = 1
    while True:
        print(f"\n  Task {num} title: (blank to finish)")
        title = ask("", required=False)
        if not title:
            break

        print("  Goal:")
        goal = ask("What observable outcome does this task achieve?")

        print("  Acceptance criteria:")
        acceptance = ask_multiline("One per line — blank to skip", required=False)

        component = _route_task(title, goal, components)
        if component:
            print(f"  Auto-routing → {component['name']}")
            if component.get("role"):
                print(f"  (role: {component['role'][:60]})")
            print("  Correct?")
            if not ask_yn(default=True):
                component = None

        if component is None and len(components) > 1:
            print("  Which component should handle this task?")
            names = [c["name"] for c in components]
            chosen = ask_choice(names, default=names[0])
            component = next((c for c in components if c["name"] == chosen), components[0])
        elif component is None:
            component = components[0]

        tasks.append({"title": title, "goal": goal, "acceptance": acceptance, "component": component})
        num += 1

    return tasks


# ─── Status display ───────────────────────────────────────────────────────────

def _show_project_status(arch_config: dict, registry: dict) -> None:
    print()
    print("=" * 60)
    print(f"  {arch_config.get('display_name', arch_config.get('project', ''))}")
    print(f"  Architecture: {arch_config.get('architecture', 'unknown')}")
    print("=" * 60)

    for comp in arch_config.get("components", []):
        name = comp["name"]
        role = comp.get("role", comp.get("description", ""))
        repo_path = comp.get("repo_path", "(no path)")
        tasks = registry.get("components", {}).get(name, [])

        by_state: dict[str, int] = {}
        for t in tasks:
            by_state[t["state"]] = by_state.get(t["state"], 0) + 1
        state_str = ", ".join(f"{v} {k}" for k, v in by_state.items()) if by_state else "no tasks"

        print(f"\n  {name}  —  {state_str}")
        if role:
            print(f"    role: {role[:72]}")
        print(f"    repo: {repo_path}")
        for t in tasks:
            marker = "→" if t["state"] == "ready" else "✓" if t["state"] in ("done", "complete") else "·"
            print(f"      {marker} {t['id']}: {t['title'][:55]}")


# ─── Agent launching ──────────────────────────────────────────────────────────

def _agent_prompt(
    intake_path: Path,
    repo_path: Path,
    pending: list[dict],
    plan_path: Path | None = None,
) -> str:
    task_list = "\n".join(f"- {t['id']}: {t['title']}" for t in pending)
    plan_section = (
        f"\nApproved implementation plan: {plan_path}\n"
        f"Read this plan first to understand the implementation order and key decisions.\n"
    ) if plan_path else ""
    return (
        f"You are an AI agent working in the {repo_path.name} repository.\n\n"
        f"Project context: {intake_path}\n"
        f"{plan_section}\n"
        f"Your pending tasks:\n{task_list}\n\n"
        f"For each task:\n"
        f"1. Read .agent/tasks/<task_id>.yaml\n"
        f"2. Follow the agent workflow in .agent/agents/: "
        f"planner → test_writer → implementer → test_runner → reviewer\n"
        f"3. Update .agent/state/<task_id>.json as you complete each step\n"
        f"4. Follow AGENTS.md and CLAUDE.md for operating instructions\n"
        f"5. Stay within each task's allowed_paths and avoid forbidden_paths"
    )


def _write_token_script(repo_path: Path, task_ids: list[str]) -> Path:
    """Write a helper script that reads stream-json from stdin and updates state files."""
    import tempfile
    n = len(task_ids) or 1
    note = f"session total shared across {n} task(s)" if n > 1 else None
    note_repr = repr(note)
    ids_repr = repr(task_ids)
    repo_repr = repr(str(repo_path))
    script = f"""\
import sys, json
from pathlib import Path

ids = {ids_repr}
repo = Path({repo_repr})
usage = {{}}
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        ev = json.loads(line)
        if ev.get("type") == "result" and "usage" in ev:
            usage = ev["usage"]
    except Exception:
        pass

if not usage:
    sys.exit(0)

tokens = {{
    "input": usage.get("input_tokens"),
    "output": usage.get("output_tokens"),
    "cache_read": usage.get("cache_read_input_tokens"),
    "cache_write": usage.get("cache_creation_input_tokens"),
    "note": {note_repr},
}}
for tid in ids:
    sp = repo / ".agent" / "state" / f"{{tid}}.json"
    if not sp.exists():
        continue
    try:
        state = json.loads(sp.read_text())
        state["tokens"] = tokens
        sp.write_text(json.dumps(state, indent=2))
    except Exception:
        pass
"""
    fd, path = tempfile.mkstemp(suffix=".py", prefix="orca_tokens_")
    import os
    os.close(fd)
    Path(path).write_text(script)
    return Path(path)


_SUPPORTED_MODELS = ["claude", "codex", "gemini"]


def _agent_log_path(repo_path: Path, model: str = "claude") -> Path:
    log_dir = repo_path / ".agent" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    return log_dir / f"{stamp}-{model}-agent.log"


def _model_shell_command(model: str, escaped_prompt: str) -> str | None:
    """Return the shell command string for a given model, or None if not available."""
    import shutil
    if model == "claude":
        if not shutil.which("claude"):
            return None
        return f"claude --dangerously-skip-permissions -p '{escaped_prompt}'"
    elif model == "codex":
        if not shutil.which("codex"):
            return None
        return f"codex --approval-mode full-auto '{escaped_prompt}'"
    elif model == "gemini":
        if not shutil.which("gemini"):
            return None
        return f"gemini -p '{escaped_prompt}'"
    return None


def _model_sync_command(model: str, prompt: str) -> list[str] | None:
    """Return the subprocess argv for a synchronous (blocking) model call, or None."""
    import shutil
    if model == "claude":
        if not shutil.which("claude"):
            return None
        return ["claude", "--dangerously-skip-permissions", "-p", prompt]
    elif model == "codex":
        if not shutil.which("codex"):
            return None
        return ["codex", "--approval-mode", "full-auto", prompt]
    elif model == "gemini":
        if not shutil.which("gemini"):
            return None
        return ["gemini", "-p", prompt]
    return None


def _task_model(repo_path: Path, task_id: str) -> str:
    """Read the provider/model from a task YAML. Defaults to 'claude'."""
    task_file = repo_path / ".agent" / "tasks" / f"{task_id}.yaml"
    if task_file.exists():
        for line in task_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("provider:"):
                val = line.split(":", 1)[1].strip()
                if val in _SUPPORTED_MODELS:
                    return val
    return "claude"


def _launch_agent(
    repo_path: Path,
    prompt: str,
    task_ids: list[str] | None = None,
    model: str = "claude",
) -> bool:
    ids = task_ids or []
    log_path = _agent_log_path(repo_path, model)
    escaped_prompt = prompt.replace("'", "'\\''")
    log_q = _shell_quote(str(log_path))

    agent_cmd = _model_shell_command(model, escaped_prompt)
    if agent_cmd is None:
        print(f"  warning: '{model}' not found in PATH.", file=sys.stderr)
        return False

    # Run without --output-format stream-json — that flag prevents tool execution
    # when stdout is not a terminal. Log everything; agents self-report tokens via AGENTS.md.
    wrapper = f"{agent_cmd} >{log_q} 2>&1"

    try:
        subprocess.Popen(
            ["bash", "-c", wrapper],
            cwd=str(repo_path),
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(f"    log: {log_path}")
        return True
    except Exception as exc:
        print(f"  warning: could not launch {model} — {exc}", file=sys.stderr)
        return False


def _find_approved_plan(repo_path: Path) -> dict | None:
    """Return the state dict of the most recently approved plan, or None."""
    plans_dir = repo_path / ".agent" / "plans"
    if not plans_dir.exists():
        return None
    approved: list[tuple[float, dict]] = []
    for state_file in plans_dir.glob("*-state.json"):
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
            if state.get("status") == "approved":
                approved.append((state_file.stat().st_mtime, state))
        except Exception:
            pass
    if not approved:
        return None
    approved.sort(key=lambda x: -x[0])
    return approved[0][1]


def _generate_plan_for_repo(
    repo_path: Path,
    intake_path: Path,
    tasks: list[dict],
) -> str | None:
    import shutil
    task_list = "\n".join(f"- {t['id']}: {t['title']}" for t in tasks)
    prompt = (
        f"Read {intake_path} to understand the project context. "
        f"Read each task file in .agent/tasks/ for the {repo_path.name} component. "
        f"The pending tasks are:\n{task_list}\n\n"
        f"Generate a concise implementation plan covering:\n"
        f"1. Summary of what is being built\n"
        f"2. Implementation order and task dependencies\n"
        f"3. Key architectural decisions\n"
        f"4. Technical risks and mitigations\n"
        f"5. Testing strategy\n"
        f"Output markdown only. Be concise."
    )
    if not shutil.which("claude"):
        return None
    try:
        result = subprocess.run(
            ["claude", "--dangerously-skip-permissions", "-p", prompt],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            timeout=180,
        )
        text = result.stdout.strip()
        return text if text else None
    except Exception as exc:
        print(f"  warning: plan generation failed — {exc}")
        return None


def _generate_fallback_plan(tasks: list[dict], component_name: str) -> str:
    task_list = "\n".join(f"- **{t['id']}**: {t['title']}" for t in tasks)
    return (
        f"# Implementation Plan — {component_name}\n\n"
        f"## Pending Tasks\n\n"
        f"{task_list}\n\n"
        f"## Implementation Order\n\n"
        f"Execute tasks in the order listed above.\n\n"
        f"## Notes\n\n"
        f"_Auto-generated summary. Edit this file to add architectural decisions, "
        f"dependencies, and risks before approving._\n"
    )


def _save_plan(repo_path: Path, content: str) -> Path:
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    plans_dir = repo_path / ".agent" / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    base = f"{date_str}-plan"
    idx = 1
    while (plans_dir / f"{base}.md").exists():
        base = f"{date_str}-plan-{idx}"
        idx += 1
    plan_path = plans_dir / f"{base}.md"
    plan_path.write_text(content, encoding="utf-8")
    print(f"  wrote: {plan_path}")
    return plan_path


def _save_plan_state(repo_path: Path, plan_path: Path, *, approved: bool) -> None:
    plans_dir = repo_path / ".agent" / "plans"
    state_path = plans_dir / (plan_path.stem + "-state.json")
    now = _now_iso()
    state: dict[str, object] = {
        "plan_file": str(plan_path.relative_to(repo_path)),
        "status": "approved" if approved else "pending",
        "created_at": now,
    }
    if approved:
        state["approved_at"] = now
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(f"  wrote: {state_path}")


def _ticket_approval_step(
    project_slug: str,
    arch_config: dict,
    registry: dict,
    sensitive: list[str],
) -> dict:
    """Show all ready tickets and let the user approve or add more before planning."""
    print()
    print("=" * 60)
    print("  Ticket Review")
    print("=" * 60)
    _show_project_status(arch_config, registry)
    print()
    print("  You can edit task YAML files in .agent/tasks/ directly to modify tickets.")

    while True:
        print()
        print("  Approve these tickets or add more?")
        action = ask_choice(["approve", "add-tickets", "cancel"], default="approve")
        if action == "approve":
            return registry
        elif action == "cancel":
            print("  Cancelled.")
            raise SystemExit(0)
        else:
            registry = _add_tasks_interactive(project_slug, arch_config, registry, sensitive)
            _show_project_status(arch_config, registry)


def _generate_and_approve_plan_step(
    arch_config: dict,
    registry: dict,
    session_dir: Path,
) -> None:
    """Generate a plan per component, show it, and ask for approval."""
    intake_path = session_dir / "intake.yaml"
    generated: list[tuple[str, Path, Path, str]] = []  # (name, repo_path, plan_path, content)

    for comp in arch_config.get("components", []):
        name = comp["name"]
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        ready_tasks = [
            t for t in registry.get("components", {}).get(name, [])
            if t["state"] == "ready"
        ]
        if not ready_tasks:
            continue

        print()
        print(f"  Generating plan for {name} ...")
        content = _generate_plan_for_repo(repo_path, intake_path, ready_tasks)
        if content is None:
            print("  claude not available — using summary plan.")
            content = _generate_fallback_plan(ready_tasks, name)

        plan_path = _save_plan(repo_path, content)
        generated.append((name, repo_path, plan_path, content))

    if not generated:
        print("  No components with ready tasks — nothing to plan.")
        return

    for name, repo_path, plan_path, content in generated:
        print()
        print(f"  {'=' * 56}")
        print(f"  Plan: {name}")
        print(f"  {'=' * 56}")
        print()
        print(content)
        print()
        print(f"  (saved to {plan_path})")

    print()
    print("  You can edit the plan files before approving.")
    print("  Approve this plan?")
    approved = ask_yn(default=True)

    for _, repo_path, plan_path, _ in generated:
        _save_plan_state(repo_path, plan_path, approved=approved)

    print()
    if approved:
        project_slug = slugify(arch_config.get("display_name", arch_config.get("project", "")))
        print(f"  Plan approved.")
        print(f"  When ready to build, run:")
        print(f"    orca build {project_slug}")
    else:
        print("  Plan not approved. Edit the plan files, then re-approve by running:")
        print("    orca architect --project ...")


def _offer_and_launch_agents(
    arch_config: dict,
    registry: dict,
    session_dir: Path,
    include_plan: bool = False,
) -> None:
    intake_path = session_dir / "intake.yaml"
    ready_by_comp: list[tuple[str, Path, list[dict], Path | None]] = []

    for comp in arch_config.get("components", []):
        name = comp["name"]
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        ready = [t for t in registry.get("components", {}).get(name, []) if t["state"] == "ready"]
        if ready:
            plan_path: Path | None = None
            if include_plan:
                plan_state = _find_approved_plan(repo_path)
                if plan_state:
                    plan_path = repo_path / plan_state["plan_file"]
            ready_by_comp.append((name, repo_path, ready, plan_path))

    if not ready_by_comp:
        print("  No ready tasks found.")
        return

    print()
    print("  Ready tasks by component:")
    for name, repo_path, ready, plan_path in ready_by_comp:
        print(f"    {name}: {len(ready)} task(s)")
        for t in ready:
            print(f"      · {t['id']}: {t['title'][:55]}")
        if plan_path:
            print(f"      plan: {plan_path}")

    print()
    print("  Launch Claude Code agents for these tasks now?")
    if not ask_yn(default=True):
        print()
        print("  To launch manually:")
        for name, repo_path, _, _ in ready_by_comp:
            print(f"    cd {repo_path} && claude")
        return

    launched = 0
    for name, repo_path, ready, plan_path in ready_by_comp:
        # Group tasks by model so each model gets its own agent invocation
        by_model: dict[str, list[dict]] = {}
        for t in ready:
            m = _task_model(repo_path, t["id"])
            by_model.setdefault(m, []).append(t)

        for model, tasks in by_model.items():
            prompt = _agent_prompt(intake_path, repo_path, tasks, plan_path)
            ids = [t["id"] for t in tasks]
            if _launch_agent(repo_path, prompt, task_ids=ids, model=model):
                print(f"  launched {model} agent: {name}  ({len(tasks)} task(s))")
                launched += 1
            else:
                print(f"  could not launch {model} for {name} — start manually:")
                print(f"    cd {repo_path} && {model}")

    if launched:
        print()
        print(f"  {launched} agent(s) running in background.")
        print("  Check .agent/state/ in each repo for progress.")


# ─── Add-tasks (re-run) ───────────────────────────────────────────────────────

def _add_tasks_interactive(
    project_slug: str,
    arch_config: dict,
    registry: dict,
    sensitive_areas: list[str],
) -> dict:
    """Interactively add tasks routed to the right repos. Returns updated registry."""
    components = arch_config.get("components", [])

    while True:
        print()
        print("  New task title: (blank to stop)")
        title = ask("", required=False)
        if not title:
            break

        print("  Goal:")
        goal = ask("")

        print("  Acceptance criteria:")
        acceptance = ask_multiline("One per line — blank to skip", required=False)

        print("  Model to use for this task?")
        model = ask_choice(_SUPPORTED_MODELS, default="claude")

        component = _route_task(title, goal, components)
        if component:
            print(f"  Auto-routing → {component['name']}")
            if component.get("role"):
                print(f"  (role: {component['role'][:60]})")
            print("  Correct?")
            if not ask_yn(default=True):
                component = None

        if component is None:
            if len(components) > 1:
                print("  Which component?")
                names = [c["name"] for c in components]
                chosen = ask_choice(names, default=names[0])
                component = next((c for c in components if c["name"] == chosen), components[0])
            else:
                component = components[0] if components else None

        if not component:
            print("  No components defined — cannot create task.")
            continue

        repo_path = Path(component.get("repo_path", ""))
        if not repo_path.exists():
            print(f"  warning: {repo_path} does not exist.")
            continue

        task_id = _create_impl_task(repo_path, title, goal, acceptance, sensitive_areas, model=model)
        if task_id:
            comp_name = component["name"]
            print(f"  Created: {task_id} in {comp_name}  (model: {model})")
            registry.setdefault("components", {}).setdefault(comp_name, []).append(
                {"id": task_id, "title": title, "state": "ready", "source": "manual", "model": model}
            )
            save_task_registry(project_slug, registry)

    return registry


# ─── Latest session helper ────────────────────────────────────────────────────

def _latest_session_dir(project_slug: str) -> Path | None:
    sessions_dir, _, _, _ = _dirs()
    matches = sorted(sessions_dir.glob(f"*-{project_slug}"))
    return matches[-1] if matches else None


# ─── First-run and re-run modes ───────────────────────────────────────────────

def _first_run_mode(
    project_name: str,
    project_slug: str,
    architecture: str | None,
    draft: dict | None = None,
) -> None:
    try:
        answers = conduct_interview(project_name, project_slug, architecture, None, draft=draft)
        arch_config: dict = answers.get("arch_config", {})  # type: ignore[assignment]
        sensitive: list[str] = answers.get("sensitive_areas", [])  # type: ignore[assignment]
        if not isinstance(sensitive, list):
            sensitive = []

        completed = set((draft or {}).get("completed_sections", []))

        if "first_tasks" not in completed:
            first_tasks = _interview_first_release_tasks(arch_config)
            completed.add("first_tasks")
            _save_draft(project_slug, {
                "version": 1,
                "project_name": project_name,
                "project_slug": project_slug,
                "arch_type": architecture,
                "completed_sections": list(completed),
                "answers": answers,
                "components": draft.get("components") if draft else None,
                "first_tasks": first_tasks,
            })
        else:
            first_tasks = (draft or {}).get("first_tasks", [])
            print(f"  [saved] First-release tasks: {len(first_tasks)} already captured")

    except _Pause:
        print()
        print("  Progress saved. Resume any time with:")
        print(f"    orca architect --project {_shell_quote(project_name)}")
        raise SystemExit(0)

    save_arch_config(project_slug, arch_config)

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    session_id = f"{date_str}-{project_slug}"

    print()
    session_dir = save_session(session_id, project_name, project_slug, answers)

    # Build initial task registry from doc tasks + first-release impl tasks
    registry = load_task_registry(project_slug)

    doc_tasks: list[dict] = answers.get("doc_tasks", [])  # type: ignore[assignment]
    for dt in doc_tasks:
        comp_name = dt.get("component", "")
        if comp_name:
            registry.setdefault("components", {}).setdefault(comp_name, []).append(
                {"id": dt["task_id"], "title": dt["title"], "state": "ready", "source": "architect"}
            )

    for task_def in first_tasks:
        comp = task_def.get("component")
        if not comp:
            continue
        repo_path = Path(comp.get("repo_path", ""))
        if not repo_path.exists():
            print(f"  warning: {repo_path} does not exist — skipping task '{task_def['title']}'")
            continue
        task_id = _create_impl_task(
            repo_path, task_def["title"], task_def["goal"], task_def["acceptance"], sensitive
        )
        if task_id:
            comp_name = comp["name"]
            registry.setdefault("components", {}).setdefault(comp_name, []).append(
                {"id": task_id, "title": task_def["title"], "state": "ready", "source": "architect"}
            )

    save_task_registry(project_slug, registry)
    _delete_draft(project_slug)

    registry = _ticket_approval_step(project_slug, arch_config, registry, sensitive)
    save_task_registry(project_slug, registry)

    _generate_and_approve_plan_step(arch_config, registry, session_dir)


# ─── Component editing ───────────────────────────────────────────────────────

_STACK_LABELS = {
    "go":           "Go",
    "react-native": "React Native",
    "react":        "React (web)",
    "next":         "Next.js",
    "vue":          "Vue",
    "python":       "Python",
    "rust":         "Rust",
    "node":         "Node.js",
}


def _write_stack_files(repo_path: Path, stack: str) -> None:
    """Write minimal language-specific bootstrap files for a given stack."""
    if stack == "react":
        pkg = {
            "name": repo_path.name.lower(),
            "version": "0.1.0",
            "private": True,
            "scripts": {
                "dev": "vite",
                "build": "vite build",
                "preview": "vite preview",
                "test": "vitest run",
                "lint": "eslint src --ext .ts,.tsx",
                "format": "prettier --write \"src/**/*.{ts,tsx}\"",
            },
            "dependencies": {
                "react": "^18.3.1",
                "react-dom": "^18.3.1",
            },
            "devDependencies": {
                "@types/react": "^18.3.1",
                "@types/react-dom": "^18.3.1",
                "@vitejs/plugin-react": "^4.3.1",
                "typescript": "^5.5.4",
                "vite": "^5.4.1",
                "vitest": "^2.0.5",
                "eslint": "^8.57.0",
                "prettier": "^3.3.3",
            },
        }
        (repo_path / "package.json").write_text(json.dumps(pkg, indent=2) + "\n")

        mk = """\
.PHONY: setup dev build test lint format clean

NVM = export NVM_DIR="$$HOME/.nvm" && source "$$NVM_DIR/nvm.sh"

setup:
\t$(NVM) && npm install

dev:
\t$(NVM) && npm run dev

build:
\t$(NVM) && npm run build

test:
\t$(NVM) && npm test

lint:
\t$(NVM) && npm run lint

format:
\t$(NVM) && npm run format

clean:
\trm -rf node_modules dist
"""
        (repo_path / "Makefile").write_text(mk)

        # Vite entry point files
        (repo_path / "index.html").write_text(
            '<!doctype html>\n<html lang="en">\n  <head>\n'
            '    <meta charset="UTF-8" />\n'
            '    <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
            f'    <title>{repo_path.name}</title>\n'
            '  </head>\n  <body>\n    <div id="root"></div>\n'
            '    <script type="module" src="/src/main.tsx"></script>\n'
            '  </body>\n</html>\n'
        )
        (repo_path / "vite.config.ts").write_text(
            'import { defineConfig } from \'vite\'\n'
            'import react from \'@vitejs/plugin-react\'\n\n'
            'export default defineConfig({\n'
            '  plugins: [react()],\n'
            '  server: { port: 5173 },\n'
            '  test: {\n'
            '    environment: \'jsdom\',\n'
            '    setupFiles: [\'./tests/setup.ts\'],\n'
            '    globals: true,\n'
            '  },\n'
            '})\n'
        )
        src = repo_path / "src"
        src.mkdir(exist_ok=True)
        (src / "main.tsx").write_text(
            'import React from \'react\'\n'
            'import ReactDOM from \'react-dom/client\'\n'
            'import App from \'./App\'\n\n'
            'ReactDOM.createRoot(document.getElementById(\'root\')!).render(\n'
            '  <React.StrictMode>\n'
            '    <App />\n'
            '  </React.StrictMode>\n'
            ')\n'
        )
        (src / "App.tsx").write_text(
            'import React from \'react\'\n\n'
            'export default function App() {\n'
            '  return <div>Loading...</div>\n'
            '}\n'
        )

    elif stack == "next":
        pkg = {
            "name": repo_path.name.lower(),
            "version": "0.1.0",
            "private": True,
            "scripts": {
                "dev": "next dev",
                "build": "next build",
                "start": "next start",
                "test": "jest",
                "lint": "next lint",
            },
            "dependencies": {
                "next": "^14.2.5",
                "react": "^18.3.1",
                "react-dom": "^18.3.1",
            },
            "devDependencies": {
                "@types/node": "^20",
                "@types/react": "^18",
                "typescript": "^5",
            },
        }
        (repo_path / "package.json").write_text(json.dumps(pkg, indent=2) + "\n")

    elif stack == "go":
        mod_name = f"github.com/{repo_path.name.lower()}"
        if not (repo_path / "go.mod").exists():
            (repo_path / "go.mod").write_text(f"module {mod_name}\n\ngo 1.22\n")

    elif stack == "python":
        if not (repo_path / "pyproject.toml").exists():
            (repo_path / "pyproject.toml").write_text(
                f"[project]\nname = \"{repo_path.name.lower()}\"\nversion = \"0.1.0\"\n"
            )


def _edit_component_interactive(project_slug: str, arch_config: dict) -> dict:
    """Let the user pick a component, edit its metadata, and optionally re-scaffold."""
    components = arch_config.get("components", [])
    if not components:
        print("  No components defined.")
        return arch_config

    print()
    print("  Which component do you want to edit?")
    names = [c["name"] for c in components]
    chosen_name = ask_choice(names, default=names[0])
    comp = next(c for c in components if c["name"] == chosen_name)

    print()
    print(f"  Editing: {chosen_name}")
    print(f"  Current role: {comp.get('role', '(none)')}")
    print(f"  Current repo: {comp.get('repo_path', '(none)')}")
    print()

    print("  Update the component role/description? (blank to keep current)")
    new_role = ask("", required=False)
    if new_role:
        comp["role"] = new_role

    repo_path_str = comp.get("repo_path", "")
    if repo_path_str:
        repo_path = Path(repo_path_str)
        current_stack = _detect_stack(repo_path, comp)
        print()
        print(f"  Detected stack: {_STACK_LABELS.get(current_stack, current_stack)}")
        print("  Change the tech stack?")
        if ask_yn(default=False):
            stack_choices = list(_STACK_LABELS.keys())
            stack_labels = [_STACK_LABELS[s] for s in stack_choices]
            print()
            print("  New stack:")
            chosen_label = ask_choice(stack_labels, default=_STACK_LABELS.get(current_stack, stack_labels[0]))
            new_stack = stack_choices[stack_labels.index(chosen_label)]

            if new_stack != current_stack:
                print()
                print(f"  This will replace language-specific files in {repo_path.name}.")
                print(f"  ({current_stack} → {new_stack})")
                print("  Proceed?")
                if ask_yn(default=True):
                    _write_stack_files(repo_path, new_stack)
                    _update_readme(repo_path, comp)
                    print(f"  Stack updated. README.md refreshed.")
                    print(f"  Note: run `npm install` / `go mod tidy` / etc. to install deps.")

    save_arch_config(project_slug, arch_config)
    print()
    print("  Architecture config saved.")
    return arch_config


def _rerun_mode(
    project_name: str,
    project_slug: str,
    arch_config: dict,
    architecture: str | None,
    review: bool = False,
) -> None:
    print()
    print(f"  Resuming project: {project_name}")
    registry = sync_task_registry(project_slug, arch_config)
    _show_project_status(arch_config, registry)

    try:
        while True:
            print()
            print("  What would you like to do?")
            action = ask_choice(
                ["add-tasks", "edit-component", "generate-plan", "kick-off", "status", "quit"],
                default="status",
            )

            if action == "quit":
                break
            elif action == "status":
                registry = sync_task_registry(project_slug, arch_config)
                _show_project_status(arch_config, registry)
            elif action == "add-tasks":
                sensitive: list[str] = []
                session_dir = _latest_session_dir(project_slug)
                registry = _add_tasks_interactive(project_slug, arch_config, registry, sensitive)
            elif action == "edit-component":
                arch_config = _edit_component_interactive(project_slug, arch_config)
            elif action == "generate-plan":
                registry = sync_task_registry(project_slug, arch_config)
                session_dir = _latest_session_dir(project_slug)
                if session_dir:
                    _generate_and_approve_plan_step(arch_config, registry, session_dir)
                    if review:
                        print()
                        print("  Adversarial plan review enabled. Which model should review the plan?")
                        try:
                            reviewer = ask_choice(_SUPPORTED_MODELS, default=_SUPPORTED_MODELS[0])
                            _review_completed_tasks(arch_config, registry, reviewer, project_slug)
                        except _Pause:
                            pass
                else:
                    print("  No session found — run architect on a new project first.")
            elif action == "kick-off":
                registry = sync_task_registry(project_slug, arch_config)
                session_dir = _latest_session_dir(project_slug)
                if session_dir:
                    _offer_and_launch_agents(arch_config, registry, session_dir)
                else:
                    print("  No session found — run architect on a new project first.")
    except _Pause:
        print()
        print("  Exiting.")


# ─── Entry point ──────────────────────────────────────────────────────────────

def run_architect(project: str, architecture: str | None = None, review: bool = False) -> None:
    project_name = project.strip()
    if not project_name:
        print("error: --project cannot be empty.", file=sys.stderr)
        raise SystemExit(1)

    project_slug = slugify(project_name)
    existing_arch = load_arch_config(project_slug)

    if existing_arch:
        _rerun_mode(project_name, project_slug, existing_arch, architecture, review=review)
        return

    draft = _load_draft(project_slug)

    if draft:
        saved_at = draft.get("saved_at", "unknown time")
        completed = draft.get("completed_sections", [])
        print()
        print(f"  Found a saved draft for '{project_name}' from {saved_at}.")
        print(f"  Completed sections: {', '.join(completed) if completed else 'none'}")
        print()
        print("  Resume from where you left off?")
        try:
            if ask_yn(default=True):
                _first_run_mode(project_name, project_slug, architecture, draft=draft)
            else:
                print("  Discard saved draft and start over?")
                if ask_yn(default=False):
                    _delete_draft(project_slug)
                    print("  Draft discarded.")
                _first_run_mode(project_name, project_slug, architecture)
        except _Pause:
            print()
            print("  Progress saved. Resume any time with:")
            print(f"    orca architect --project {_shell_quote(project_name)}")
            raise SystemExit(0)
    else:
        _first_run_mode(project_name, project_slug, architecture)


# ─── README local-dev instructions ───────────────────────────────────────────

def _detect_stack(repo_path: Path, component: dict) -> str:
    """Return a short stack identifier based on files present in the repo."""
    if (repo_path / "go.mod").exists():
        return "go"
    if (repo_path / "package.json").exists():
        try:
            pkg = json.loads((repo_path / "package.json").read_text())
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            if "react-native" in deps:
                return "react-native"
            if "react" in deps:
                return "react"
        except Exception:
            pass
        return "node"
    if (repo_path / "pyproject.toml").exists() or (repo_path / "requirements.txt").exists():
        return "python"
    if (repo_path / "Cargo.toml").exists():
        return "rust"
    if (repo_path / "pom.xml").exists():
        return "java-maven"
    if (repo_path / "build.gradle").exists() or (repo_path / "build.gradle.kts").exists():
        return "java-gradle"
    # Fall back to description keywords
    desc = (component.get("name", "") + " " + component.get("role", "")).lower()
    for kw, stack in [("golang", "go"), ("python", "python"), ("react native", "react-native"),
                      ("react", "react"), ("node", "node"), ("rust", "rust")]:
        if kw in desc:
            return stack
    return "unknown"


def _makefile_targets(repo_path: Path) -> dict[str, str]:
    """Parse Makefile and return {target: recipe} for known targets."""
    mf = repo_path / "Makefile"
    if not mf.exists():
        return {}
    targets: dict[str, str] = {}
    current: str | None = None
    for line in mf.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line and not line.startswith(("\t", " ", "#", ".")):
            if ":" in line and not line.startswith("include"):
                current = line.split(":")[0].strip()
        elif current and line.startswith("\t"):
            recipe = line.strip().replace("$(NVM) && ", "").replace("$(NVM) &&", "")
            if recipe and not recipe.startswith("#"):
                targets.setdefault(current, recipe)
    return targets


def _local_dev_section(repo_path: Path, component: dict) -> str:
    stack = _detect_stack(repo_path, component)
    mk = _makefile_targets(repo_path)
    has_make = bool(mk)

    lines = ["## Local Development", ""]

    if stack == "go":
        module = ""
        try:
            for ln in (repo_path / "go.mod").read_text().splitlines():
                if ln.startswith("module "):
                    module = ln.split()[1]
                    break
        except Exception:
            pass
        lines += [
            "**Prerequisites:** Go 1.21+",
            "",
            "```bash",
            f"# Install dependencies",
            mk.get("setup", "go mod download"),
            "",
            "# Run",
            mk.get("run", "go run ./..."),
            "",
            "# Test",
            mk.get("test", "go test ./..."),
            "",
            "# Lint / format",
            mk.get("lint", "go vet ./..."),
            mk.get("format", "gofmt -w ."),
            "```",
        ]
        if module:
            lines += ["", f"Module: `{module}`"]

    elif stack == "react-native":
        lines += [
            "**Prerequisites:** Node 18+, nvm, Xcode (iOS) or Android Studio (Android)",
            "",
            "```bash",
            "# Install dependencies",
            mk.get("setup", "npm install"),
            "",
            "# Start Metro bundler",
            mk.get("run", "npm start"),
            "",
            "# Run on iOS simulator",
            mk.get("ios", "npx react-native run-ios"),
            "",
            "# Run on Android emulator",
            mk.get("android", "npx react-native run-android"),
            "",
            "# Test",
            mk.get("test", "npm test"),
            "",
            "# Lint / format",
            mk.get("lint", "npm run lint"),
            mk.get("format", "npm run format"),
            "```",
        ]

    elif stack == "react":
        lines += [
            "**Prerequisites:** Node 18+",
            "",
            "```bash",
            mk.get("setup", "npm install"),
            "",
            mk.get("run", "npm run dev"),
            "",
            mk.get("test", "npm test"),
            "```",
        ]

    elif stack == "python":
        pip_cmd = "pip install -r requirements.txt"
        if (repo_path / "pyproject.toml").exists():
            pip_cmd = "pip install -e ."
        lines += [
            "**Prerequisites:** Python 3.11+",
            "",
            "```bash",
            mk.get("setup", pip_cmd),
            "",
            mk.get("run", "python -m app"),
            "",
            mk.get("test", "pytest"),
            "```",
        ]

    elif stack == "rust":
        lines += [
            "**Prerequisites:** Rust (stable)",
            "",
            "```bash",
            mk.get("setup", "cargo build"),
            "",
            mk.get("run", "cargo run"),
            "",
            mk.get("test", "cargo test"),
            "```",
        ]

    else:
        if has_make:
            lines += [
                "```bash",
                mk.get("setup", "make setup"),
                mk.get("run", "make run"),
                mk.get("test", "make test"),
                "```",
            ]
        else:
            lines += ["See project documentation for build and run instructions."]

    if has_make:
        lines += ["", "All targets are also available via `make`:"]
        lines += ["```bash"]
        for t in ["setup", "run", "test", "lint", "format", "clean"]:
            if t in mk:
                lines.append(f"make {t}   # {mk[t]}")
        lines += ["```"]

    return "\n".join(lines)


def _update_readme(repo_path: Path, component: dict) -> bool:
    """Replace the ## Local Development section in README.md with stack-specific content."""
    readme_path = repo_path / "README.md"
    if not readme_path.exists():
        return False

    content = readme_path.read_text(encoding="utf-8")
    new_section = _local_dev_section(repo_path, component)

    # Find and replace the existing Local Development section
    import re as _re
    pattern = r"(## Local Development\n).*?(?=\n## |\Z)"
    replacement = new_section + "\n"
    updated, count = _re.subn(pattern, replacement, content, flags=_re.DOTALL)

    if count == 0:
        # Section doesn't exist — insert after the first heading
        lines = content.split("\n")
        insert_at = next(
            (i + 2 for i, ln in enumerate(lines) if ln.startswith("# ")), len(lines)
        )
        lines.insert(insert_at, "\n" + new_section + "\n")
        updated = "\n".join(lines)

    readme_path.write_text(updated, encoding="utf-8")
    return True


# ─── Component reset ─────────────────────────────────────────────────────────

def _reset_component(project_slug: str, arch_config: dict, comp: dict) -> None:
    import shutil
    repo_path = Path(comp.get("repo_path", ""))
    if not repo_path.exists():
        print(f"  error: {repo_path} does not exist.", file=sys.stderr)
        return

    # Clear src/ and tests/
    for dirname in ["src", "tests"]:
        d = repo_path / dirname
        if d.exists():
            shutil.rmtree(d)
            d.mkdir()
            print(f"  cleared: {d}")
        else:
            d.mkdir()

    # Reset all task state files to ready
    state_dir = repo_path / ".agent" / "state"
    reset_count = 0
    if state_dir.exists():
        for state_file in sorted(state_dir.glob("*.json")):
            if _reset_task_to_ready(repo_path, state_file.stem):
                reset_count += 1
    print(f"  reset {reset_count} task(s) to ready")

    # Update the task registry
    registry = load_task_registry(project_slug)
    comp_name = comp["name"]
    for t in registry.get("components", {}).get(comp_name, []):
        t["state"] = "ready"
    save_task_registry(project_slug, registry)


def run_architect_reset(project: str) -> None:
    project_name = project.strip()
    if not project_name:
        print("error: --project cannot be empty.", file=sys.stderr)
        raise SystemExit(1)

    project_slug = slugify(project_name)
    arch_config = load_arch_config(project_slug)
    if not arch_config:
        print(f"error: no architecture config found for '{project_name}'.", file=sys.stderr)
        print(f"  Run: orca architect --project \"{project_name}\"", file=sys.stderr)
        raise SystemExit(1)

    components = arch_config.get("components", [])
    if not components:
        print("  No components found in architecture config.")
        return

    print()
    print(f"  Reset components for: {project_name}")
    print()

    for comp in components:
        repo_path = Path(comp.get("repo_path", ""))
        state_dir = repo_path / ".agent" / "state"
        task_states: dict[str, str] = {}
        if state_dir.exists():
            for sf in state_dir.glob("*.json"):
                try:
                    task_states[sf.stem] = json.loads(sf.read_text()).get("status", "?")
                except Exception:
                    pass
        done = sum(1 for s in task_states.values() if s in _DONE_STATES)
        total = len(task_states)
        print(f"  {comp['name']}")
        print(f"    repo: {repo_path}")
        print(f"    tasks: {done}/{total} completed")

    print()
    print("  Select components to reset.")
    print("  WARNING: this deletes all code in src/ and tests/ and resets task states.")
    print()

    selected: list[dict] = []
    for comp in components:
        print(f"  Reset '{comp['name']}'?")
        try:
            if ask_yn(default=False):
                selected.append(comp)
        except _Pause:
            print("\n  Aborted.")
            raise SystemExit(0)

    if not selected:
        print("\n  Nothing selected — no changes made.")
        return

    print()
    print(f"  About to reset {len(selected)} component(s):")
    for comp in selected:
        print(f"    · {comp['name']}  ({comp.get('repo_path', '?')})")
    print()
    print("  Are you sure? This cannot be undone.")
    try:
        if not ask_yn(default=False):
            print("  Aborted.")
            return
    except _Pause:
        print("\n  Aborted.")
        raise SystemExit(0)

    for comp in selected:
        print()
        print(f"  Resetting: {comp['name']}")
        _reset_component(project_slug, arch_config, comp)

    print()
    print(f"  Done. Run `orca build \"{project_name}\"` to rebuild.")


# ─── Build entry point ────────────────────────────────────────────────────────

_DONE_STATES = {"completed", "done", "complete"}
_TERMINAL_STATES = _DONE_STATES | {"ready"}


def _reset_task_to_ready(repo_path: Path, task_id: str) -> bool:
    """Reset an interrupted task's state file back to ready."""
    state_path = repo_path / ".agent" / "state" / f"{task_id}.json"
    if not state_path.exists():
        return False
    try:
        state = json.loads(state_path.read_text())
        state["status"] = "ready"
        state["current_step"] = "planner"
        state["completed_steps"] = []
        state["updated_at"] = _now_iso()
        state_path.write_text(json.dumps(state, indent=2))
        return True
    except Exception as exc:
        print(f"  warning: could not reset {task_id}: {exc}", file=sys.stderr)
        return False


# ─── Adversarial review ───────────────────────────────────────────────────────

def _find_existing_review(repo_path: Path, task_id: str) -> Path | None:
    review_dir = repo_path / "plans" / "review"
    if not review_dir.exists():
        return None
    matches = sorted(review_dir.glob(f"{task_id}-*.md"))
    return matches[-1] if matches else None


def _save_review(repo_path: Path, task_id: str, reviewer_model: str, review_text: str) -> Path:
    review_dir = repo_path / "plans" / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    path = review_dir / f"{task_id}-{reviewer_model}-{stamp}.md"
    path.write_text(review_text, encoding="utf-8")
    return path


def _run_adversarial_review(repo_path: Path, task_id: str, reviewer_model: str) -> str | None:
    """Run a blocking adversarial review of a completed task. Returns review text or None."""
    task_file = repo_path / ".agent" / "tasks" / f"{task_id}.yaml"
    if not task_file.exists():
        return None

    task_yaml = task_file.read_text(encoding="utf-8")
    src_path = repo_path / "src"
    tests_path = repo_path / "tests"

    prompt = (
        f"You are an adversarial code reviewer. Critically review the implementation of task {task_id}.\n\n"
        f"Task definition:\n{task_yaml}\n\n"
        f"Review the implementation in {src_path} and tests in {tests_path}.\n\n"
        f"Check for:\n"
        f"1. Correctness — does the implementation match the goal and acceptance criteria?\n"
        f"2. Security — vulnerabilities, missing validation, insecure patterns\n"
        f"3. Edge cases — scenarios that are not handled\n"
        f"4. Code quality — naming, structure, testability\n"
        f"5. Test coverage — what meaningful test cases are missing?\n\n"
        f"Be concise and specific. Group findings by severity: Critical / High / Medium / Low.\n"
        f"End with a one-line verdict: PASS, PASS WITH CONCERNS, or FAIL."
    )

    cmd = _model_sync_command(reviewer_model, prompt)
    if cmd is None:
        print(f"  warning: '{reviewer_model}' not found in PATH — skipping review.", file=sys.stderr)
        return None

    print(f"  Running {reviewer_model} review of {task_id}...")
    try:
        result = subprocess.run(
            cmd,
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            timeout=180,
        )
        text = result.stdout.strip()
        return text if text else None
    except subprocess.TimeoutExpired:
        print(f"  warning: review timed out for {task_id}.", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"  warning: review failed for {task_id} — {exc}", file=sys.stderr)
        return None


def _review_completed_tasks(
    arch_config: dict,
    registry: dict,
    reviewer_model: str,
    project_slug: str,
) -> None:
    """Find completed tasks without reviews, run adversarial review, offer follow-up tasks."""
    completed_without_review: list[tuple[str, Path, dict]] = []

    for comp in arch_config.get("components", []):
        name = comp["name"]
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        for t in registry.get("components", {}).get(name, []):
            if t["state"] in _DONE_STATES:
                if not _find_existing_review(repo_path, t["id"]):
                    completed_without_review.append((name, repo_path, t))

    if not completed_without_review:
        print("  No completed tasks pending review.")
        return

    print()
    print(f"  {len(completed_without_review)} completed task(s) pending adversarial review:")
    for comp_name, _, t in completed_without_review:
        print(f"    · {t['id']} ({comp_name}): {t['title'][:55]}")

    print()
    print(f"  Run {reviewer_model} adversarial review on these tasks?")
    try:
        if not ask_yn(default=True):
            return
    except _Pause:
        return

    for comp_name, repo_path, t in completed_without_review:
        review_text = _run_adversarial_review(repo_path, t["id"], reviewer_model)
        if not review_text:
            continue

        review_path = _save_review(repo_path, t["id"], reviewer_model, review_text)
        print()
        print(f"  ── Review: {t['id']} ({'─' * 40})")
        for line in review_text.splitlines()[:40]:
            print(f"  {line}")
        if len(review_text.splitlines()) > 40:
            print(f"  ... ({len(review_text.splitlines()) - 40} more lines)")
        print(f"  saved: {review_path}")

        # Check verdict
        verdict_line = next(
            (l for l in reversed(review_text.splitlines()) if l.strip().startswith(("PASS", "FAIL"))),
            None,
        )
        if verdict_line:
            print(f"  verdict: {verdict_line.strip()}")

        print()
        print(f"  Create a follow-up task to address review findings for {t['id']}?")
        try:
            if ask_yn(default=False):
                create_task_for_project(arch_config.get("display_name", project_slug))
        except _Pause:
            break


def run_build(project: str, review: bool = False) -> None:
    project_name = project.strip()
    if not project_name:
        print("error: project cannot be empty.", file=sys.stderr)
        raise SystemExit(1)

    project_slug = slugify(project_name)
    arch_config = load_arch_config(project_slug)
    reviewer_model: str | None = None
    if not arch_config:
        print(f"error: no architecture config found for '{project_name}'.", file=sys.stderr)
        print(f"  Run: orca architect --project \"{project_name}\"", file=sys.stderr)
        raise SystemExit(1)

    registry = sync_task_registry(project_slug, arch_config)
    _show_project_status(arch_config, registry)

    # If review mode, choose reviewer model upfront and run any pending reviews
    if review:
        print()
        print("  Adversarial review enabled. Which model should review completed tasks?")
        other_models = _SUPPORTED_MODELS.copy()
        try:
            reviewer_model = ask_choice(other_models, default=other_models[0])
        except _Pause:
            reviewer_model = None
        if reviewer_model:
            _review_completed_tasks(arch_config, registry, reviewer_model, project_slug)
            registry = sync_task_registry(project_slug, arch_config)

    # Detect interrupted tasks (started but not finished)
    interrupted: list[tuple[str, Path, dict]] = []  # (comp_name, repo_path, task)
    for comp in arch_config.get("components", []):
        name = comp["name"]
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        for t in registry.get("components", {}).get(name, []):
            if t["state"] not in _TERMINAL_STATES:
                interrupted.append((name, repo_path, t))

    if interrupted:
        print()
        print(f"  {len(interrupted)} interrupted task(s) detected:")
        for comp_name, _, t in interrupted:
            print(f"    · {t['id']} ({comp_name[:40]}): stopped at '{t['state']}'")
        print()
        print("  Reset interrupted tasks to ready and re-launch?")
        if ask_yn(default=True):
            for comp_name, repo_path, t in interrupted:
                if _reset_task_to_ready(repo_path, t["id"]):
                    t["state"] = "ready"
                    print(f"    reset: {t['id']}")
            save_task_registry(project_slug, registry)

    # Check each component with ready tasks has an approved plan
    missing_plan: list[str] = []
    has_ready = False
    for comp in arch_config.get("components", []):
        name = comp["name"]
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        ready_tasks = [
            t for t in registry.get("components", {}).get(name, [])
            if t["state"] == "ready"
        ]
        if not ready_tasks:
            continue
        has_ready = True
        if not _find_approved_plan(repo_path):
            missing_plan.append(name)

    if not has_ready:
        print("\n  No ready tasks found — nothing to build.")
        return

    if missing_plan:
        print()
        print(f"  Warning: no approved plan for: {', '.join(missing_plan)}")
        print(f"  Run `orca architect --project \"{project_name}\"` to generate and approve a plan.")
        print()
        print("  Continue without an approved plan?")
        if not ask_yn(default=False):
            return

    session_dir = _latest_session_dir(project_slug)
    if not session_dir:
        print("  error: no session found. Run `orca architect` first.")
        raise SystemExit(1)

    # Update README.md in each repo with stack-specific build/run instructions
    print()
    for comp in arch_config.get("components", []):
        repo_str = comp.get("repo_path", "")
        if not repo_str:
            continue
        repo_path = Path(repo_str)
        if _update_readme(repo_path, comp):
            stack = _detect_stack(repo_path, comp)
            print(f"  README updated: {repo_path.name}  (stack: {stack})")

    _offer_and_launch_agents(arch_config, registry, session_dir, include_plan=True)
