@docs/domain/glossary.md

## 1. GENERAL BEHAVIOR
- Always answer in the language I prompt you in
- If something is ambiguous, ask your questions before coding. Do not assume.
- No dirty fix: look at the problem as a whole, or ask for more details
- Before considering a task done, run the tests, lint and typecheck of every
  part of the project you modified (front and/or back)
- End each task with a summary of the changes (3 bullet points max)

## 2. ABSOLUTE RULES

### Always
- Type strictly (TypeScript strict, Pydantic models)
- Write tests at the same time as the code
- Comment complex business logic functions

### Never
- Modify an existing test to make it pass without asking first
- Change a business rule without asking for confirmation first
- Commit or push without being asked

## 3. CODE

### Language
- Code is in English: names, comments, docstrings, messages in code
- The user interface (frontend) is internationalized: English (default) and French.
  Every user-visible string (labels, messages, errors, placeholders, aria/alt texts)
  goes through the typed i18n dictionaries and exists in both languages; never hardcode
  UI text. Only the forum labels Monkarr parses (French forum text) stay as they appear
  on the forum, as data
- Documentation is in English, always: every file in `docs/` (file names included).

### Structure
- Separate responsibilities across modules; avoid large centralized files

### Testing
- Cover business behaviors, nominal cases, edge cases, expected errors
- Distinguish unit / integration tests where relevant
- One test per invariant: a failing test must identify a single rule

### When I ask for a fix
- Identify the root cause
- Fix without breaking existing tests
- Add a regression test

## 4. DOCUMENTATION
- Read `docs/domain/rules.md` before any change to business logic
- When behavior changes, update `docs/` — **never the README.md**, which only
  covers the pitch, the prerequisites, the installation and the launch:
  - technical structure, data flow, sync, security, interface → `docs/architecture.md`
  - a business rule or an invariant → `docs/domain/rules.md`
  - a process or a lifecycle → `docs/domain/workflows.md`
  - a domain word or its name in the code → `docs/domain/glossary.md`
- Add a file in `docs/decisions/` for any important decision, in the existing
  format: Context / Decision / Consequence, numbered after the last one
- Every new business rule must be covered by a test, referenced in the coverage
  table of `docs/domain/rules.md` as `path/file::test_name` (never a file alone)

## 5. RELEASES
- At every tag, complete `CHANGELOG.md` at the repository root, in the same commit
  as the tagged changes: one section per version, newest first, headed
  `## <tag> - YYYY-MM-DD`, in plain and concise Markdown (in English, like the docs)
- Describe what changes for the user, not the code; one short bullet per change
- Make breaking changes stand out: a `### ⚠️ Breaking changes` subsection first in
  the section, each bullet saying what breaks and what to do (config, env var,
  setting, API, data migration...)

## 6. NZB-MONKEY-GO UPGRADES
- Before any change of the pinned nzb-monkey-go version, run the read-only
  malicious-code audit of `docs/domain/workflows.md` ("Upgrading nzb-monkey-go",
  ADR 0021): run nothing, change nothing, report in the conversation, then stop and
  wait for my decision
- Phase 2 (the upgrade itself) only once I approved the report
