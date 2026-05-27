#!/usr/bin/env python3
import argparse
import sys


def main() -> None:
    parser = argparse.ArgumentParser(prog="orca")
    sub = parser.add_subparsers(dest="command", required=True)

    init_parser = sub.add_parser("init", help="Create a vendor-neutral AI-ready project scaffold.")
    init_parser.add_argument("project_name", help="Name of the project/repo to create.")
    init_parser.add_argument("--parent", default=".", help="Parent directory. Defaults to current directory.")
    init_parser.add_argument("--gen-model", default="claude", choices=["claude", "gpt", "gemini", "none"])
    init_parser.add_argument("--editor", action="append", choices=["cursor", "claude", "none"], help="Editor adapter to generate. Can be repeated.")
    init_parser.add_argument("--force", action="store_true", help="Overwrite existing files.")
    init_parser.add_argument("--dry-run", action="store_true", help="Print what would be created without writing.")

    task_parser = sub.add_parser("create-task", help="Create a task routed to the right repo via project architecture.")
    task_parser.add_argument("--project", default=None, help="Project name. Orca proposes the repo based on architecture.")
    task_parser.add_argument("--title", default=None, help="Task title (prompted if omitted with --project).")
    task_parser.add_argument("--goal", default=None, help="Task goal/outcome (prompted if omitted with --project).")
    task_parser.add_argument("--repo-dir", default=None, help="Repo directory (legacy: bypasses architecture routing).")
    task_parser.add_argument("--task-id", help="Optional explicit task id, e.g. TICKET-123.")
    task_parser.add_argument("--allowed-path", action="append", default=[], help="Allowed path glob. Can be repeated.")
    task_parser.add_argument("--forbidden-path", action="append", default=[], help="Forbidden path glob. Can be repeated.")
    task_parser.add_argument("--acceptance", action="append", default=[], help="Acceptance criterion. Can be repeated.")
    task_parser.add_argument("--provider", default="claude", choices=["claude", "gpt", "gemini", "none"], help="Preferred model provider for this task.")
    task_parser.add_argument("--force", action="store_true", help="Overwrite an existing task/state file.")
    task_parser.add_argument("--dry-run", action="store_true", help="Print what would be created without writing.")

    status_parser = sub.add_parser("status", help="Show task state.")
    status_parser.add_argument("task_id", help="Task id, e.g. TICKET-001.")
    status_parser.add_argument("--repo-dir", default=".", help="Repo directory containing .agent/. Defaults to current directory.")

    architect_parser = sub.add_parser(
        "architect",
        help="Conduct a planning interview and create repo scaffolding for a project.",
    )
    architect_parser.add_argument(
        "--project",
        required=True,
        help="Project name, e.g. 'order management'. Used to find/create the architecture config.",
    )
    architect_parser.add_argument(
        "--architecture",
        choices=["monorepo", "distributed"],
        default=None,
        help="Architecture type. If omitted, asked during the interview.",
    )
    architect_parser.add_argument(
        "--reset",
        action="store_true",
        default=False,
        help="Reset one or more components: clear src/tests and reset task states to ready.",
    )
    architect_parser.add_argument(
        "--review",
        action="store_true",
        default=False,
        help="Enable adversarial review after each plan generation phase.",
    )

    build_parser = sub.add_parser(
        "build",
        help="Launch agents for all ready tasks using the approved plan.",
    )
    build_parser.add_argument(
        "project",
        help="Project name (same as used in orca architect).",
    )
    build_parser.add_argument(
        "--review",
        action="store_true",
        default=False,
        help="Enable adversarial review of completed tasks before launching new agents.",
    )

    args = parser.parse_args()

    if args.command == "init":
        rebuilt = [
            "orca init",
            args.project_name,
            "--parent", args.parent,
            "--provider", args.gen_model,
            *(["--force"] if args.force else []),
            *(["--dry-run"] if args.dry_run else []),
        ]
        for e in (args.editor or []):
            rebuilt += ["--editor", e]
        sys.argv = rebuilt
        from orca.ai_repo_init_orchestrator import main as init_main
        init_main()

    elif args.command == "create-task":
        if args.project:
            from orca.architect import create_task_for_project
            create_task_for_project(args.project)
        else:
            repo_dir = args.repo_dir or "."
            if not args.title or not args.goal:
                print("error: --title and --goal are required when not using --project.", file=sys.stderr)
                raise SystemExit(1)
            rebuilt = [
                "orca create-task",
                "--title", args.title,
                "--goal", args.goal,
                "--repo-dir", repo_dir,
                "--provider", args.provider,
                *(["--task-id", args.task_id] if args.task_id else []),
                *(["--force"] if args.force else []),
                *(["--dry-run"] if args.dry_run else []),
            ]
            for p in args.allowed_path:
                rebuilt += ["--allowed-path", p]
            for p in args.forbidden_path:
                rebuilt += ["--forbidden-path", p]
            for a in args.acceptance:
                rebuilt += ["--acceptance", a]
            sys.argv = rebuilt
            from orca.ai_repo_init_orchestrator import main as task_main
            task_main()

    elif args.command == "status":
        sys.argv = [
            "orca status",
            args.task_id,
            "--repo-dir", args.repo_dir,
        ]
        from orca.ai_repo_init_orchestrator import main as status_main
        status_main()

    elif args.command == "architect":
        from orca.architect import run_architect, run_architect_reset
        if args.reset:
            run_architect_reset(args.project)
        else:
            run_architect(args.project, args.architecture, review=args.review)

    elif args.command == "build":
        from orca.architect import run_build
        run_build(args.project, review=args.review)
