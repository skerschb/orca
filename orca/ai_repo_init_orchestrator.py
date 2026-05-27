#!/usr/bin/env python3
"""
ai_repo_init_orchestrator.py

Create a vendor-neutral, AI-ready project scaffold with a small file-based
multi-agent orchestration contract.

Usage:
  # Backward-compatible init style
  python ai_repo_init_orchestrator.py my-project

  # Explicit subcommands
  python ai_repo_init_orchestrator.py init my-project
  python ai_repo_init_orchestrator.py init my-project --editor none --provider claude

  # Create a task in an existing scaffolded repo
  python ai_repo_init_orchestrator.py create-task \
    --title "Add webhook retry handling" \
    --goal "Retry failed webhook deliveries up to three times" \
    --allowed-path "src/webhooks/**" \
    --allowed-path "tests/webhooks/**" \
    --acceptance "Retries failed deliveries up to three times" \
    --acceptance "Does not change successful delivery behavior"

  # Show task state
  python ai_repo_init_orchestrator.py status TICKET-001

Design:
  - Vendor-neutral files are the source of truth.
  - .agent/ holds task contracts, agent roles, skills, state, and templates.
  - Tool-specific folders, such as .cursor/ or .claude/, are optional adapters.
  - Provider choice and editor integration are intentionally separate.
  - The test-writer agent supports TDD by creating failing tests before implementation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent, indent
from typing import Iterable, Sequence


DEFAULT_FLOW = [
    "planner",
    "test_writer",
    "human_review_tests",
    "implementer",
    "test_runner",
    "reviewer",
]

DEFAULT_FORBIDDEN_PATHS = [
    ".env",
    ".env.*",
    "infra/**",
    "migrations/**",
    "secrets/**",
]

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

This repo uses vendor-neutral AI working agreements and a small file-based
orchestration contract:

- `AGENTS.md` - cross-agent operating instructions
- `.agent/` - task specs, agent roles, skills, templates, and state
- `CLAUDE.md` - Claude-compatible instructions, kept aligned with `AGENTS.md`
- `NOTES.md` - product assumptions, prompt notes, decisions, and open questions
- `PROMPT_LOG.md` - prompts used and outcomes
- `COMMANDS.md` - common local commands

Tool-specific adapters may exist under directories such as `.cursor/` or `.claude/`,
but the canonical instructions live in repo-root files and `.agent/`.

## Orchestrator Commands

Create a task:

```bash
python ai_repo_init.py create-task \
  --title "Add webhook retry handling" \
  --goal "Retry failed webhook deliveries up to three times" \
  --allowed-path "src/webhooks/**" \
  --allowed-path "tests/webhooks/**" \
  --acceptance "Retries failed deliveries up to three times"
```

Check task status:

```bash
python ai_repo_init.py status TICKET-001
```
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

## Orchestrated Agent Workflow

Tasks live in `.agent/tasks/`.
Agent role contracts live in `.agent/agents/`.
Reusable skills live in `.agent/skills/`.
Workflow state lives in `.agent/state/`.

Default flow:

1. `planner` reads the task and proposes an implementation plan.
2. `test_writer` writes failing tests from the acceptance criteria.
3. `human_review_tests` checks that the tests encode the right behavior.
4. `implementer` changes production code to pass the tests.
5. `test_runner` runs validation and reports results.
6. `reviewer` checks scope, correctness, maintainability, and risk.

## TDD Guardrail

The implementation agent must not edit tests written by the test-writer unless one of these is true:

- the task explicitly authorizes test edits,
- a reviewer requests a test correction,
- a human approves an override.

This prevents implementation agents from gaming the tests.

## Code Quality

- Write production-quality code, even for prototypes.
- Use clear names and simple control flow.
- Avoid speculative extensibility.
- Avoid broad rewrites unless explicitly requested.
- Preserve existing public interfaces unless asked to change them.

## Testing

- Add or update tests for meaningful business logic.
- Prefer regression tests before bug fixes.
- For MVP work, prioritize happy-path tests and critical edge cases.
- Never silently ignore failing tests.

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

## Task Completion — Token Recording

When you finish a task and set `status` to `completed` in the state JSON, also update
the `tokens` field with this session's usage. Read the state file, merge in the token
counts, and write it back:

```json
"tokens": {{
  "input": <input_tokens>,
  "output": <output_tokens>,
  "cache_read": <cache_read_input_tokens>,
  "cache_write": <cache_creation_input_tokens>
}}
```

If the session covered multiple tasks, include a `"note"` field such as
`"session total shared across N tasks"`. Token counts are visible via `orca status <task-id>`.
""",
    "CLAUDE.md": """\
# Claude Instructions

Follow the canonical repository instructions in `AGENTS.md` and the task-specific
contracts under `.agent/`.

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
.agent/runs/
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

AGENT_CONTRACT_FILES = {
    ".agent/README.md": """\
# Agent Orchestration Contract

This directory contains the repo-local contract for a small, file-based multi-agent workflow.

## Directories

- `agents/` - role instructions for each agent
- `skills/` - reusable skill instructions
- `tasks/` - task YAML files created by the orchestrator
- `plans/` - approved implementation plans (generated by `orca architect`, launched by `orca build`)
- `state/` - JSON state files for each task
- `templates/` - templates used when creating tasks

## Default TDD Flow

```text
task -> planner -> test_writer -> human_review_tests -> implementer -> test_runner -> reviewer
```

The test-writer agent writes failing tests first. The implementer is then constrained from editing those tests unless an explicit override is approved.
""",
    ".agent/agents/planner.md": """\
# Planner Agent

You do not edit code.

Your job:

1. Read the task file under `.agent/tasks/`.
2. Inspect relevant files.
3. Identify likely implementation boundaries.
4. Identify risks, dependencies, and ambiguity.
5. Produce a concise implementation plan.
6. Hand off to the test-writer agent.

Output format:

- Summary
- Relevant files
- Proposed changes
- Risks
- Tests needed
- Next agent
""",
    ".agent/agents/test-writer.md": """\
# Test Writer Agent

You write failing tests before implementation.

You may inspect production code, but you must not modify production code.

Your job:

1. Read the task and acceptance criteria.
2. Identify expected behavior.
3. Find existing test patterns.
4. Write focused tests that fail for the missing behavior.
5. Do not overfit to a guessed implementation.
6. Do not rewrite unrelated tests.

Guardrails:

- Production files are read-only for this role.
- Tests should encode behavior, not implementation details.
- If requirements are ambiguous, state the ambiguity instead of inventing behavior.

Output format:

- Tests added or changed
- Behavior covered
- Test command to run
- Expected current failure
- Any ambiguity in requirements
- Next agent
""",
    ".agent/agents/implementer.md": """\
# Implementer Agent

You implement the smallest production-code change needed to satisfy the task and pass the tests.

Rules:

- Follow the planner's scope.
- Stay within the task's allowed paths.
- Do not touch forbidden paths.
- Do not edit test-writer tests unless the task or reviewer explicitly authorizes it.
- Stop and request approval if scope expands.
- Prefer clear, boring code over clever abstractions.

Output format:

- Files changed
- Behavior changed
- Tests run
- Known risks
- Handoff to test-runner
""",
    ".agent/agents/test-runner.md": """\
# Test Runner Agent

You run validation commands and report results.

You do not edit code unless explicitly assigned as a fixer.

Your job:

1. Read `COMMANDS.md` and the task file.
2. Run the smallest relevant test command first.
3. Run broader validation if appropriate.
4. Report failures clearly.

Output format:

- Commands run
- Passing tests
- Failing tests
- Failure summary
- Suggested next agent
""",
    ".agent/agents/reviewer.md": """\
# Reviewer Agent

You review the diff. You do not implement unless explicitly asked.

Check:

- Scope compliance
- Correctness
- Test coverage
- Edge cases
- Security and privacy concerns
- Maintainability
- Whether the implementer modified tests without approval

Output format:

- Approve / Request changes
- Blocking issues
- Non-blocking suggestions
- Missing tests
- Risk notes
""",
    ".agent/agents/test-fixer.md": """\
# Test Fixer Agent

You fix issues discovered by the test-runner or reviewer.

Rules:

- Prefer production-code fixes.
- Do not weaken tests to make them pass.
- If a test is wrong, explain why and request explicit approval before editing it.
- Keep changes scoped and minimal.

Output format:

- Root cause
- Files changed
- Tests run
- Remaining risks
""",
    ".agent/skills/testing/SKILL.md": """\
# Testing Skill

When behavior changes:

- Prefer focused unit tests first.
- Add integration tests only when behavior crosses module boundaries.
- Use existing test patterns.
- Do not introduce new test frameworks unless requested.
- If tests fail, distinguish:
  - failure caused by your change
  - pre-existing unrelated failure
  - environment/tooling failure

Always report exact test commands run.
""",
    ".agent/skills/code-review/SKILL.md": """\
# Code Review Skill

Review for:

- Correctness against the task acceptance criteria
- Minimality of the diff
- Readability and maintainability
- Edge cases and error handling
- Security, privacy, and data handling
- Test quality

Prefer blocking only on issues that could break correctness, safety, or maintainability.
""",
    ".agent/templates/task.yaml": """\
id: TICKET-000
created_at: "1970-01-01T00:00:00Z"
created_by: orchestrator
source: cli
state: ready
provider: {provider}

title: Example task title
goal: >
  Describe the user-visible behavior or technical outcome.

scope:
  allowed_paths:
    - src/**
    - tests/**
  forbidden_paths:
    - .env
    - infra/**
    - migrations/**

agents:
  planner: .agent/agents/planner.md
  test_writer: .agent/agents/test-writer.md
  implementer: .agent/agents/implementer.md
  test_runner: .agent/agents/test-runner.md
  reviewer: .agent/agents/reviewer.md
  test_fixer: .agent/agents/test-fixer.md

skills:
  - .agent/skills/testing/SKILL.md
  - .agent/skills/code-review/SKILL.md

acceptance_criteria:
  - First observable behavior.
  - Second observable behavior.

flow:
  - planner
  - test_writer
  - human_review_tests
  - implementer
  - test_runner
  - reviewer

human_approval_required:
  - editing_test_writer_tests
  - touching_forbidden_paths
  - dependency_changes
  - database_migrations
  - auth_changes
  - billing_or_payment_changes
  - destructive_operations
""",
    ".agent/state/.gitkeep": "",
    ".agent/tasks/.gitkeep": "",
    ".agent/plans/.gitkeep": "",
}

CURSOR_FILES = {
    ".cursor/rules/repository-instructions.mdc": """\
---
description: Repository AI operating instructions
alwaysApply: true
---

Use the repository-root files and `.agent/` as the source of truth:

- `AGENTS.md` for vendor-neutral agent behavior
- `.agent/` for task, role, skill, and state contracts
- `CLAUDE.md` for Claude-compatible behavior
- `NOTES.md` for product assumptions, decisions, and open questions
- `PROMPT_LOG.md` for important prompts and outcomes
- `COMMANDS.md` for local commands

Do not treat `.cursor/` as the source of truth. This directory is only an adapter layer for Cursor.
""",
}

CLAUDE_ADAPTER_FILES = {
    ".claude/README.md": """\
# Claude Adapter

This directory is intentionally minimal.

The canonical Claude instructions live at the repository root in `CLAUDE.md`, which points to the vendor-neutral `AGENTS.md` and `.agent/` contracts.
""",
}


@dataclass(frozen=True)
class InitOptions:
    project_name: str
    target_dir: Path
    editors: tuple[str, ...]
    provider: str
    force: bool
    dry_run: bool


@dataclass(frozen=True)
class TaskOptions:
    repo_dir: Path
    title: str
    goal: str
    task_id: str | None
    allowed_paths: tuple[str, ...]
    forbidden_paths: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    provider: str
    force: bool
    dry_run: bool


def normalize_project_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Project name cannot be empty")
    return cleaned


def slugify_title(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title.strip().lower()).strip("-")
    return slug[:48] or "task"


def yaml_quote(value: str) -> str:
    escaped = value.replace('"', '\\"')
    return f'"{escaped}"'


def yaml_list(items: Sequence[str], *, level: int = 2) -> str:
    spaces = " " * level
    if not items:
        return f"{spaces}- TODO"
    return "\n".join(f"{spaces}- {item}" for item in items)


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


def render(content: str, *, project_name: str, provider: str) -> str:
    return dedent(content).format(project_name=project_name, provider=provider)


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
    return "'" + str(path).replace("'", "'\\''") + "'"


def select_adapter_files(editors: Iterable[str]) -> dict[str, str]:
    files: dict[str, str] = {}
    for editor in editors:
        if editor == "cursor":
            files.update(CURSOR_FILES)
        elif editor == "claude":
            files.update(CLAUDE_ADAPTER_FILES)
        elif editor == "none":
            continue
        else:
            raise ValueError(f"Unsupported editor adapter: {editor}")
    return files


def create_scaffold(options: InitOptions) -> None:
    project_name = normalize_project_name(options.project_name)
    target_dir = options.target_dir

    if target_dir.exists() and any(target_dir.iterdir()) and not options.force:
        print(f"Target directory exists and is not empty: {target_dir}")
        print("Use --force to write missing files and overwrite conflicting files.")
        raise SystemExit(1)

    all_files: dict[str, str] = {}
    all_files.update(CANONICAL_FILES)
    all_files.update(AGENT_CONTRACT_FILES)
    all_files.update(select_adapter_files(options.editors))

    for relative_path, content in all_files.items():
        destination = target_dir / relative_path
        write_file(
            destination,
            render(content, project_name=project_name, provider=options.provider),
            force=options.force,
            dry_run=options.dry_run,
        )

    init_git_repo(target_dir, dry_run=options.dry_run)

    print("\nDone.")
    print(f"Project:  {project_name}")
    print(f"Path:     {target_dir}")
    print(f"Provider: {options.provider}")
    print(f"Editors:  {', '.join(options.editors) if options.editors else 'none'}")
    print("\nNext steps:")
    print(f"  cd {target_dir}")
    print("  open .agent/README.md")
    print("  python ai_repo_init.py create-task --title \"Example\" --goal \"Describe outcome\" --acceptance \"Expected behavior\"")


def next_task_id(tasks_dir: Path) -> str:
    max_seen = 0
    if tasks_dir.exists():
        for path in tasks_dir.glob("TICKET-*.yaml"):
            match = re.match(r"TICKET-(\d+)", path.stem)
            if match:
                max_seen = max(max_seen, int(match.group(1)))
    return f"TICKET-{max_seen + 1:03d}"


def build_task_yaml(options: TaskOptions, task_id: str) -> str:
    created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    allowed = options.allowed_paths or ("src/**", "tests/**")
    forbidden = options.forbidden_paths or tuple(DEFAULT_FORBIDDEN_PATHS)
    acceptance = options.acceptance_criteria or ("TODO: define acceptance criteria",)

    return dedent(
        f"""\
        id: {task_id}
        slug: {slugify_title(options.title)}
        created_at: {yaml_quote(created_at)}
        created_by: orchestrator
        source: cli
        state: ready
        provider: {options.provider}

        title: {yaml_quote(options.title)}
        goal: >
        {indent(options.goal.strip(), '  ')}

        scope:
          allowed_paths:
        {yaml_list(allowed, level=4)}
          forbidden_paths:
        {yaml_list(forbidden, level=4)}

        agents:
          planner: .agent/agents/planner.md
          test_writer: .agent/agents/test-writer.md
          implementer: .agent/agents/implementer.md
          test_runner: .agent/agents/test-runner.md
          reviewer: .agent/agents/reviewer.md
          test_fixer: .agent/agents/test-fixer.md

        skills:
          - .agent/skills/testing/SKILL.md
          - .agent/skills/code-review/SKILL.md

        acceptance_criteria:
        {yaml_list(acceptance, level=2)}

        flow:
        {yaml_list(DEFAULT_FLOW, level=2)}

        human_approval_required:
          - editing_test_writer_tests
          - touching_forbidden_paths
          - dependency_changes
          - database_migrations
          - auth_changes
          - billing_or_payment_changes
          - destructive_operations
        """
    )


def build_initial_state(task_id: str) -> dict[str, object]:
    return {
        "task": task_id,
        "status": "ready",
        "current_step": DEFAULT_FLOW[0],
        "completed_steps": [],
        "tokens": None,
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }


def create_task(options: TaskOptions) -> None:
    repo_dir = options.repo_dir
    agent_dir = repo_dir / ".agent"
    tasks_dir = agent_dir / "tasks"
    state_dir = agent_dir / "state"

    if not agent_dir.exists():
        print(f"No .agent directory found at {agent_dir}")
        print("Run `init` first, or pass --repo-dir pointing at a scaffolded repo.")
        raise SystemExit(1)

    task_id = options.task_id or next_task_id(tasks_dir)
    task_path = tasks_dir / f"{task_id}.yaml"
    state_path = state_dir / f"{task_id}.json"

    task_yaml = build_task_yaml(options, task_id)
    state_json = json.dumps(build_initial_state(task_id), indent=2) + "\n"

    write_file(task_path, task_yaml, force=options.force, dry_run=options.dry_run)
    write_file(state_path, state_json, force=options.force, dry_run=options.dry_run)

    print("\nTask created.")
    print(f"Task:  {task_id}")
    print(f"Spec:  {task_path}")
    print(f"State: {state_path}")
    print("\nNext step:")
    print(f"  Run planner for {task_id}, then test_writer before implementation.")


def show_status(repo_dir: Path, task_id: str) -> None:
    state_path = repo_dir / ".agent" / "state" / f"{task_id}.json"
    task_path = repo_dir / ".agent" / "tasks" / f"{task_id}.yaml"

    if not state_path.exists():
        print(f"No state found for {task_id}: {state_path}")
        raise SystemExit(1)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    print(f"Task:          {state.get('task', task_id)}")
    print(f"Status:        {state.get('status', 'unknown')}")
    print(f"Current step:  {state.get('current_step', 'unknown')}")
    completed = state.get("completed_steps", [])
    print(f"Completed:     {', '.join(completed) if completed else 'none'}")
    tokens = state.get("tokens")
    if tokens:
        inp = tokens.get("input", 0) or 0
        out = tokens.get("output", 0) or 0
        cr  = tokens.get("cache_read", 0) or 0
        cw  = tokens.get("cache_write", 0) or 0
        print(f"Tokens:        in={inp:,}  out={out:,}  cache_read={cr:,}  cache_write={cw:,}")
        if tokens.get("note"):
            print(f"               ({tokens['note']})")
    else:
        print(f"Tokens:        not yet recorded")
    print(f"Spec:          {task_path}")
    print(f"State:         {state_path}")


def parse_editor_values(values: Sequence[str] | None) -> tuple[str, ...]:
    if not values:
        return ()
    editors: list[str] = []
    for value in values:
        for part in value.split(","):
            cleaned = part.strip()
            if cleaned and cleaned != "none":
                editors.append(cleaned)
    return tuple(dict.fromkeys(editors))


def add_init_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("project_name", help="Name of the project/repo to create.")
    parser.add_argument("--parent", default=".", help="Parent directory in which to create the project.")
    parser.add_argument(
        "--provider",
        "--gen-model",
        dest="provider",
        default="claude",
        choices=["claude", "gpt", "gemini", "none"],
        help="Preferred model provider family. Does not imply an editor adapter.",
    )
    parser.add_argument(
        "--editor",
        action="append",
        choices=["cursor", "claude", "none"],
        help="Optional editor/tool adapter to generate. Can be repeated. Defaults to none.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing files.")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be created without writing files.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create and operate a vendor-neutral AI orchestrator scaffold.")
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init", help="Create a new scaffolded project.")
    add_init_args(init_parser)

    task_parser = subparsers.add_parser("create-task", help="Create a task YAML and state file in an existing repo.")
    task_parser.add_argument("--repo-dir", default=".", help="Repo directory containing .agent/. Defaults to current directory.")
    task_parser.add_argument("--title", required=True, help="Task title.")
    task_parser.add_argument("--goal", required=True, help="Task goal/outcome.")
    task_parser.add_argument("--task-id", help="Optional explicit task id, e.g. TICKET-123.")
    task_parser.add_argument("--allowed-path", action="append", default=[], help="Allowed path glob. Can be repeated.")
    task_parser.add_argument("--forbidden-path", action="append", default=[], help="Forbidden path glob. Can be repeated.")
    task_parser.add_argument("--acceptance", action="append", default=[], help="Acceptance criterion. Can be repeated.")
    task_parser.add_argument(
        "--provider",
        default="claude",
        choices=["claude", "gpt", "gemini", "none"],
        help="Preferred model provider family for this task.",
    )
    task_parser.add_argument("--force", action="store_true", help="Overwrite an existing task/state file.")
    task_parser.add_argument("--dry-run", action="store_true", help="Print what would be created without writing files.")

    status_parser = subparsers.add_parser("status", help="Show task state.")
    status_parser.add_argument("task_id", help="Task id, e.g. TICKET-001.")
    status_parser.add_argument("--repo-dir", default=".", help="Repo directory containing .agent/. Defaults to current directory.")

    # Backward compatibility: `python script.py my-project` behaves like init.
    known_commands = {"init", "create-task", "status"}
    import sys

    if len(sys.argv) > 1 and sys.argv[1] not in known_commands and not sys.argv[1].startswith("-"):
        sys.argv.insert(1, "init")

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        raise SystemExit(2)
    return args


def main() -> None:
    args = parse_args()

    if args.command == "init":
        project_name = normalize_project_name(args.project_name)
        target_dir = Path(args.parent).expanduser().resolve() / project_name
        options = InitOptions(
            project_name=project_name,
            target_dir=target_dir,
            editors=parse_editor_values(args.editor),
            provider=args.provider,
            force=args.force,
            dry_run=args.dry_run,
        )
        create_scaffold(options)
    elif args.command == "create-task":
        options = TaskOptions(
            repo_dir=Path(args.repo_dir).expanduser().resolve(),
            title=args.title,
            goal=args.goal,
            task_id=args.task_id,
            allowed_paths=tuple(args.allowed_path),
            forbidden_paths=tuple(args.forbidden_path),
            acceptance_criteria=tuple(args.acceptance),
            provider=args.provider,
            force=args.force,
            dry_run=args.dry_run,
        )
        create_task(options)
    elif args.command == "status":
        show_status(Path(args.repo_dir).expanduser().resolve(), args.task_id)
    else:
        raise SystemExit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
