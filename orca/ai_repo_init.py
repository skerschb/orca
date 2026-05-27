#!/usr/bin/env python3
"""
ai_repo_init.py

Create a cursor-agnostic AI-ready project scaffold.

Usage:
  python ai_repo_init.py my-project
  python ai_repo_init.py my-project --dev-env cursor
  python ai_repo_init.py my-project --dev-env cursor --gen-model claude
  python ai_repo_init.py my-project --force

Design:
  - Vendor-neutral files are the source of truth.
  - Tool-specific folders, such as .cursor/, only point back to the canonical files.
  - No project logic depends on Cursor, Claude, or any single AI vendor.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from typing import Iterable


CANONICAL_FILES = {
    "README.md": """\
# {project_name}

## Overview

Describe the product, user, and problem here.

## Local Development

```bash
make setup
make test
make run
```

## AI Workflow

This repo uses vendor-neutral AI working agreements:

- `AGENTS.md` - cross-agent operating instructions
- `CLAUDE.md` - Claude-compatible instructions, kept aligned with `AGENTS.md`
- `NOTES.md` - product assumptions, prompt notes, decisions, and open questions
- `PROMPT_LOG.md` - prompts used and outcomes
- `COMMANDS.md` - common local commands

Tool-specific adapters may exist under directories such as `.cursor/`, but the canonical instructions live at the repo root.
""",
    "AGENTS.md": """\
# Agent Operating Instructions

These instructions are vendor-neutral and apply to any AI coding assistant working in this repository.

## Working Principles

- Build the smallest useful MVP first.
- Prefer explicit, readable code over premature abstraction.
- Keep changes scoped to the requested task.
- Do not make large architectural decisions silently.
- Surface assumptions, risks, and tradeoffs clearly.
- Ask for clarification only when ambiguity would materially change the solution.

## Code Quality

- Write production-quality code, even for prototypes.
- Use clear names and simple control flow.
- Avoid speculative extensibility.
- Avoid broad rewrites unless explicitly requested.
- Preserve existing public interfaces unless asked to change them.

## Testing

- Add or update tests for meaningful business logic.
- For MVP work, prioritize happy-path tests and critical edge cases.
- When fixing bugs, prefer a regression test first when practical.

## Debugging

When something fails:

1. Explain the likely cause.
2. Propose the smallest safe fix.
3. Avoid unrelated rewrites.
4. Run or describe the relevant verification step.

## Security and Data Handling

- Do not commit secrets, tokens, credentials, or personal data.
- Use environment variables for secrets.
- Do not invent external service behavior; mock integrations when needed.

## Interview / Prototype Mode

When working under time pressure:

- Optimize for a demoable happy path.
- Mock integrations and persistence unless they are central to the prompt.
- Keep architecture intentionally simple.
- Record assumptions and follow-up work in `NOTES.md`.
""",
    "CLAUDE.md": """\
# Claude Instructions

Follow the canonical repository instructions in `AGENTS.md`.

Additional Claude-specific behavior:

- Before making multi-file changes, briefly summarize the intended plan.
- Prefer small, reviewable diffs.
- Do not replace working code with a broader rewrite unless explicitly asked.
- When using tools, inspect current files before editing them.
- After changes, state what was changed and how to verify it.
""",
    "NOTES.md": """\
# Notes

## User / Persona

-

## Problem

-

## MVP Goal

-

## Assumptions

-

## Open Questions

-

## Risks

-

## Decisions

-

## Next Steps

-
""",
    "PROMPT_LOG.md": """\
# Prompt Log

Use this file to record important AI prompts, generated results, and follow-up decisions.

## Entry Template

### Prompt

```text

```

### Result

-

### Review Notes

-

### Follow-up

-
""",
    "COMMANDS.md": """\
# Commands

## Setup

```bash
make setup
```

## Run

```bash
make run
```

## Test

```bash
make test
```

## Lint

```bash
make lint
```

## Format

```bash
make format
```
""",
    ".gitignore": """\
# OS
.DS_Store

# Editors
.vscode/
.idea/

# Environment
.env
.env.*
!.env.example

# Python
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/

# Node
node_modules/
dist/
build/
.next/
coverage/

# Logs
*.log

# AI/local scratch
.ai-scratch/
""",
    ".env.example": """\
# Copy to .env for local development.
""",
    "Makefile": """\
.PHONY: setup run test lint format clean

setup:
	@echo "No setup command configured yet."

run:
	@echo "No run command configured yet."

test:
	@echo "No test command configured yet."

lint:
	@echo "No lint command configured yet."

format:
	@echo "No format command configured yet."

clean:
	@echo "No clean command configured yet."
""",
}


CURSOR_FILES = {
    ".cursor/rules/repository-instructions.mdc": """\
---
description: Repository AI operating instructions
alwaysApply: true
---

Use the repository-root files as the source of truth:

- `AGENTS.md` for vendor-neutral agent behavior
- `CLAUDE.md` for Claude-compatible behavior
- `NOTES.md` for product assumptions, decisions, and open questions
- `PROMPT_LOG.md` for important prompts and outcomes
- `COMMANDS.md` for local commands

Do not treat `.cursor/` as the source of truth. This directory is only an adapter layer for Cursor.

Before making significant changes:

1. Inspect the relevant files.
2. Follow `AGENTS.md`.
3. Keep changes scoped and reviewable.
4. Update `NOTES.md` when you make assumptions or decisions.
""",
    ".cursor/rules/prototype-mode.mdc": """\
---
description: Prototype and interview build mode
alwaysApply: false
---

When working in prototype or interview mode:

- Start with the user and the smallest useful workflow.
- Build a demoable happy path before adding breadth.
- Prefer explicit code over abstraction.
- Mock external integrations unless they are central to the exercise.
- Keep a running list of assumptions, non-goals, and next steps in `NOTES.md`.
""",
}


CLAUDE_ADAPTER_FILES = {
    ".claude/README.md": """\
# Claude Adapter

This directory is intentionally minimal.

The canonical Claude instructions live at the repository root in `CLAUDE.md`, which points to the vendor-neutral `AGENTS.md` file.
""",
}


@dataclass(frozen=True)
class ScaffoldOptions:
    project_name: str
    target_dir: Path
    dev_envs: tuple[str, ...]
    force: bool
    dry_run: bool


def normalize_project_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Project name cannot be empty")
    return cleaned


def write_file(path: Path, content: str, *, force: bool, dry_run: bool) -> bool:
    """Write a file. Return True if the file would be or was written."""
    if path.exists() and not force:
        print(f"skip existing: {path}")
        return False

    if dry_run:
        action = "overwrite" if path.exists() else "create"
        print(f"dry-run {action}: {path}")
        return True

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"wrote: {path}")
    return True


def render(content: str, *, project_name: str) -> str:
    return dedent(content).format(project_name=project_name)


def init_git_repo(target_dir: Path, *, dry_run: bool) -> None:
    if dry_run:
        print(f"dry-run init git repo: {target_dir}")
        return

    if (target_dir / ".git").exists():
        print("git repo already initialized")
        return

    exit_code = os.system(f"cd {shell_quote(target_dir)} && git init >/dev/null 2>&1")
    if exit_code == 0:
        print("initialized git repo")
    else:
        print("warning: git init failed or git is unavailable")


def shell_quote(path: Path) -> str:
    # Good enough for local paths on macOS/Linux without pulling in subprocess complexity.
    return "'" + str(path).replace("'", "'\\''") + "'"


def select_adapter_files(dev_envs: Iterable[str]) -> dict[str, str]:
    files: dict[str, str] = {}
    for env in dev_envs:
        if env == "cursor":
            files.update(CURSOR_FILES)
        elif env == "claude":
            files.update(CLAUDE_ADAPTER_FILES)
        elif env == "none":
            continue
        else:
            raise ValueError(f"Unsupported dev environment: {env}")
    return files


def create_scaffold(options: ScaffoldOptions) -> None:
    project_name = normalize_project_name(options.project_name)
    target_dir = options.target_dir

    if target_dir.exists() and any(target_dir.iterdir()) and not options.force:
        print(f"Target directory exists and is not empty: {target_dir}")
        print("Use --force to write missing files and overwrite conflicting files.")
        raise SystemExit(1)

    all_files: dict[str, str] = {}
    all_files.update(CANONICAL_FILES)
    all_files.update(select_adapter_files(options.dev_envs))

    for relative_path, content in all_files.items():
        destination = target_dir / relative_path
        write_file(
            destination,
            render(content, project_name=project_name),
            force=options.force,
            dry_run=options.dry_run,
        )

    init_git_repo(target_dir, dry_run=options.dry_run)

    print("\nDone.")
    print(f"Project: {project_name}")
    print(f"Path:    {target_dir}")
    print("\nNext steps:")
    print(f"  cd {target_dir}")
    print("  open README.md")
    if "cursor" in options.dev_envs:
        print("  cursor .")


def parse_args() -> ScaffoldOptions:
    parser = argparse.ArgumentParser(
        description="Create a vendor-neutral AI-ready project scaffold."
    )
    parser.add_argument(
        "project_name",
        help="Name of the project/repo to create.",
    )
    parser.add_argument(
        "--parent",
        default=".",
        help="Parent directory in which to create the project. Defaults to current directory.",
    )
    parser.add_argument(
        "--gen-model",
        default="claude",
        choices=["claude", "gpt", "gemini", "none"],
        help=(
            "Preferred code generation model family for adapter configuration. "
            "This influences generated tool adapter defaults but does not change canonical repo files."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing files if the target directory already exists.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be created without writing files.",
    )

    args = parser.parse_args()
    project_name = normalize_project_name(args.project_name)
    target_dir = Path(args.parent).expanduser().resolve() / project_name

    dev_envs = tuple(["cursor"] if args.gen_model != "none" else [])

    return ScaffoldOptions(
        project_name=project_name,
        target_dir=target_dir,
        dev_envs=dev_envs,
        force=args.force,
        dry_run=args.dry_run,
    )


def main() -> None:
    options = parse_args()
    create_scaffold(options)


if __name__ == "__main__":
    main()

