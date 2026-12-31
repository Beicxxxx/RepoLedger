# Agents Instructions — RepoLedger

Canonical instructions for all coding harnesses. Keep this file <= 65 lines.

## Scope
- RepoLedger CLI, its own Skill, tests, examples and documentation only.
- cross-harness-sync is an independent optional partner; do not vendor or modify it.
- Python 3.11+, standard library first, tomllib, Git-native text storage.
- No remote creation, publication, global plugin installation or old-project migration without a new request.
- RepoLedger's own work is registered in `.ledger/ENTITY_REGISTRY.md` (root `ledger.toml`, DECISION-1): a change lands together with its row; a project that uses RepoLedger registers only its adoption.

## Session start
1. Inspect git status; preserve unrelated user changes.
2. Read docs/rfc-architecture.md.
3. Inspect `.ledger/ENTITY_REGISTRY.md` and the relevant tests. No remote issue tracker is assumed.

## Invariants
- TYPE-N: uppercase type, no zero padding, per-type monotonic, append-only. With [namespaces] the canonical form is KEY-TYPE-N (docs/namespaces.md); a key is 1-5 A-Z/0-9 with a letter, a one-character key is a domain hub, former keys stay resolvable and are never reassigned. A ledger without a default key stores KEY-TYPE-N and counts per key and type; migrate-namespace previews unless --apply, which writes only a READY preview and rewrites prose only in --rewrite globs; namespace rename keeps the old key as former; suspects only reports.
- legacy is an immutable historical alias: non-empty values are unique; decode old references to the current ID.
- Gaps are allowed by default; never recycle or renumber issued entities.
- Drafts, task briefs and reviews do not mint IDs; allocate only when the landing change can carry the row and ID together.
- Require a physical anchor by default; proposals are valid evidence carriers.
- anchor means evidence, not assignee; existence does not prove completion.
- Strict schema/table parsing; never skip corrupt records.
- check is read-only and must not auto-register unknown references.
- Retired-code checks use enumerated literal tokens, declared scope and narrow exemptions; the guard must be aggregated by check.
- The allocation lock protects one write, not uniqueness across clones; duplicate IDs must remain a visible check failure.
- Spelling equivalences are only: TYPE_N in code/JSON versus TYPE-N in prose, declared type aliases (one counter), and this ledger's own or former project-key prefix; consumers must not silently invent others.
- Cross-project checks read only committed snapshots ([[external]]), never another repository or the network; a stale snapshot is reported, never a failure; a key belongs to one project.
- The public guard scans every character of declared published files, code and comments included; its exemptions are exact file-and-token pairs.
- Accepted registry layouts are exactly the canonical ten-column, the project owner-layout ten-column, and the legacy nine-column header; never guess an unknown header.
- independent_order only decouples the render-only plan position; it never lets order carry identity, status or completion.
- Narrow reference exemptions are declared per file and literal token, and their hits stay visible in the audit.
- Naming guards are opt-in and aggregated by check: user-facing mentions sit next to the full registered name on the same line; prose ordinals carry digits only.
- The naming baseline covers historical text only (history_globs minus live_globs), may only shrink against its first committed version, and a stale row fails; never widen it to pass.
- Stable diagnostic codes with locations and actionable next steps.
- Worktree, index and commit-tree are different views; reject unsupported views.
- Allocation only in the authoritative main worktree under its short lock.
- Lookup before referencing or allocating; keep Skill rules delegated to CLI.
- Do not claim verified historical metrics, publication or semantic-drift prevention.

## Validation
Before committing, run python -m pytest -v and require all tests green.
Sandboxed Windows runs may use a fresh --basetemp below .test-runs
and -p no:cacheprovider if the default temporary/cache directories are inaccessible.
Never commit secrets or credentials.
Use imperative commit messages: feat:, fix:, docs:.
