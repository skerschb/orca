# Skills

## Learning from Mistakes

When you make a mistake, add a rule to this file so it is not repeated.

## CLI / Orchestrator Sync

When adding or changing commands in `orca/ai_repo_init_orchestrator.py`, always update `orca/cli.py` to expose the same subcommands with matching arguments.

## Architect Plan (Completing an Intake)

When a user asks you to complete an architect session from an `intake.yaml` file,
follow these steps in order:

1. **Read the intake.** Parse `intake.yaml` to understand:
   - `project.display_name` — the human-readable project name
   - `interview.*` — description, MVP scope, constraints, sensitive areas, done definition
   - `components` — the project's high-level components and their repo paths
   - `architecture.type` — monorepo or distributed
   - `architecture.repo_path` — (monorepo) single repo path
   - `contracts` — API/gRPC/GraphQL endpoints already documented; each has a `component` field
   - `doc_tasks` — documentation tasks pre-created by `orca architect`

2. **Determine the target repos.** For monorepo: one repo at `architecture.repo_path`.
   For distributed: one repo per component at `components[*].repo_path`.

3. **Inspect the repositories.** For each repo, read its README, AGENTS.md, and relevant
   source directories. Understand the existing architecture before planning.

4. **Initialize repos if needed.** If `.agent/` does not exist in a repo, run:
   ```
   orca init <repo-name> --parent <parent-dir>
   ```
   The repos were created by `orca architect`; scaffolding should already be present.

5. **Generate the plan.** Write `plan.md` to the session directory. Structure it as:

   ```markdown
   # Implementation Plan: <initiative title>

   ## Summary
   <2-3 sentence overview>

   ## Architecture
   - Type: monorepo | distributed
   - Repos: list repos and their roles

   ## Approach
   <technical strategy, key decisions, risks>

   ## Task Breakdown
   | # | Repo | Title | Goal | Depends on |
   |---|------|-------|------|-----------|
   | 1 | ...  | ...   | ...  | —         |

   ## Open Questions
   - ...

   ## Risks
   - ...
   ```

6. **Create implementation tasks only.** The DOC-* tasks are pre-created — do NOT
   re-create them. Create TICKET-* implementation tasks per repo:
   ```
   orca create-task \
     --repo-dir <repo-path> \
     --title "<title>" \
     --goal "<goal>" \
     --allowed-path "<path>" \
     --acceptance "<criterion>"
   ```
   Use `interview.sensitive_areas` as `--forbidden-path` values.
   For distributed: route each task to the correct component's repo.

7. **Copy implementation tasks to session.** Copy each created `.agent/tasks/TICKET-*.yaml`
   into `<session-dir>/tasks/` so the aitools repo has a complete record.

8. **Report back.** Summarize:
   - Plan path
   - Implementation task IDs, titles, and which repo each belongs to
   - Pre-existing DOC-* task IDs (from `doc_tasks` in the intake)
   - Any open questions the user should resolve before agents begin work.
