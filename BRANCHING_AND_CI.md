# StudioFlow — Branching, Merging & CI Strategy (`BRANCHING_AND_CI.md`)

## 1. Branch Topology

| Branch | Purpose | Rules |
| --- | --- | --- |
| `main` | Stable releases & phase baselines | No direct feature commits; receives vetted releases only |
| `develop` | Long-lived integration baseline | Receives reviewed PRs from `integration/*` branches |
| `integration/<batch>` | Batch integration branch (e.g., `integration/p1-foundation`) | Created from `develop`; collects sequential `feature/*` merges for one batch PR |
| `feature/<scope>` | Scoped feature work (e.g., `feature/p1-identity`) | Branched from latest `integration/<batch>` so dependent features build cleanly without drift |

## 2. Sequential Feature Workflow

For dependent features within a batch (e.g., Identity -> RBAC -> Tenant Isolation):

1. Create `integration/<batch>` from `develop`.
2. Branch Feature A from `integration/<batch>`, implement, run Level 1 + Level 2 tests, commit locally, and merge locally (`git merge --no-ff`) into `integration/<batch>`.
3. Branch Feature B from the updated `integration/<batch>`, implement, test, commit locally, and merge locally into `integration/<batch>`.
4. Repeat for remaining batch features.
5. Run full Level 3 verification on `integration/<batch>`.
6. Wait for explicit user approval before pushing `integration/<batch>` and opening a single PR into `develop`.

**Prohibited operations:**
- No force-push (`git push --force`) on shared branches.
- No destructive resets (`git reset --hard`) on committed history without approval.
- No unapproved branch deletion, remote push, or automated PR merge.

## 3. Tiered Verification Levels

### Level 1 — During Feature Implementation
- `uv run ruff check <changed paths>`
- `uv run pyright` (when typing/interfaces change)
- Relevant unit tests and module tests

### Level 2 — Before Merging a Feature Branch into `integration/<batch>`
- Relevant unit tests
- Affected PostgreSQL integration & security tests
- Alembic migration verification if schema changed
- **Gate:** Do not merge locally until all relevant Level 2 checks pass.

### Level 3 — Batch Completion Gate (Every 2–3 Features on `integration/<batch>`)
- `uv run ruff check .`
- `uv run pyright`
- `uv run lint-imports`
- `uv run pytest -v` (all unit, integration, security, concurrency, and empty-DB migration tests)
- `docker compose config --quiet`

### Level 4 — Pre-PR (Only With Explicit User Authorization)
- Push `integration/<batch>` to `origin`
- Open one PR: `integration/<batch>` -> `develop`
- Confirm hosted GitHub Actions CI passes completely
- Wait for human review (never self-merge)
