# Architect Session: 2026-05-26-tax-review

**Project:** tax review
**Repositories:**
- `BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries` → `/Users/suek/Code/Tax-BE`
- `FE service in React native that handles user interaction` → `/Users/suek/Code/Tax-FE`

## Next Step — Complete the Plan

Open Claude Code in the relevant repository and say:

```
Read /Users/suek/Code/aitools/architect/sessions/2026-05-26-tax-review/intake.yaml to understand what I'm building.
Explore this repository to understand the existing codebase.
Generate an implementation plan and save it to /Users/suek/Code/aitools/architect/sessions/2026-05-26-tax-review/plan.md.
Create implementation tasks with:
  orca create-task --repo-dir <repo-path> --title "..." --goal "..." --acceptance "..."
Then copy each created task YAML into /Users/suek/Code/aitools/architect/sessions/2026-05-26-tax-review/tasks.
(API documentation tasks are already created — see intake.yaml doc_tasks.)
```

```bash
cd /Users/suek/Code/Tax-BE && claude  # or open each repo separately
```

## API Documentation Tasks (pre-created)

| Task ID | Exposure | Component |
|---------|----------|-----------|
| `DOC-taxapi-POST_api-v1-auth` | external | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |
| `DOC-taxapi-POST_api-v1-upload` | external | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |
| `DOC-taxapi-POST_api-v1-validate` | external | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |
| `DOC-taxapi-POST_api-v1-amend` | external | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |
| `DOC-taxapi-POST_api-v1-download` | external | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |
| `DOC-taxapi-POST_api-v1-checkform` | internal | BE service in Golang to handle file uploads, form parsing, persistence of fields, validation layer, and call out to PolicyEngine libraries |

## Session Artifacts

| File | Status | Description |
|------|--------|-------------|
| `intake.yaml` | Ready | Interview answers, components, and architecture |
| `plan.md` | Pending | Implementation plan (written by Claude Code) |
| `tasks/` | Partial | Doc tasks pre-created; impl tasks added by Claude Code |
| `outcome.md` | Future | Retrospective after the work is complete |
