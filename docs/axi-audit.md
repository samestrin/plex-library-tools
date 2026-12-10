# AXI audit

How plex-library-tools meets each of the ten [AXI](https://axi.md) principles, as of the release that added AXI output. A gap is listed with its reason.

| # | Principle | Status | Notes |
|---|---|---|---|
| 1 | Token-efficient output | Met | TOON on stdout, from a standard-library encoder (`plex_library_tools/cli/toon.py`), tested against the TOON specification's examples. `--json` gives the same data as JSON. |
| 2 | Minimal default schemas | Met | Rows have four fields (`folder`, `status`, `to`, `reason`); `--fields` adds `path`, `decided_by`, `score`, `margin`, `chosen`, `moves`, `skipped`; `--report PATH` writes every field of every decision. |
| 3 | Content truncation | Met | Rows are cut at 50 with `shown: 50 of N`; a reason over 200 characters is cut and ends `... (truncated, N chars total)`. The `--full` hint appears only when something was cut, and `--full` shows every row and every reason. |
| 4 | Pre-computed aggregates | Met | `counts` gives the total and the number per status. |
| 5 | Definitive empty states | Met | `counts.total: 0`, `folders: []` and a hint; `--get-override` of a name with none answers `name: null`. |
| 6 | Structured errors and exit codes | Met | Errors are results on stdout with a code, a message and a hint; exit codes 0, 1, 2, plus 3 for "done, but some folders need you". Unknown and shortened flags fail with the list of valid flags; `--execute` never prompts in AXI mode. Mutations are idempotent: a second run of a finished job has nothing to do (exit 0), setting an override again is `unchanged`, removing a missing one is a no-op. |
| 7 | Ambient context | Met | `plex-library-tools setup [--target claude,codex,opencode]` registers the home view as a session hook (Claude Code and Codex `SessionStart` hooks, an OpenCode plugin), only on request and only inside the project folder; the hook uses the bare name when `PATH` finds the same file, else the absolute path; a moved file is repaired; a second run is a no-op. The installable skill (`npx skills add samestrin/plex-library-tools --skill plex-library-tools`) is generated from the same source as the one setup writes, and a test fails if the committed copy differs. Not done: no session-end capture hook, because the tools keep no session state to capture. |
| 8 | Content first | Met | `plex-library-tools` with no arguments shows the current folder: what it looks like, its counts, the tools, and the tool to run next. Each tool run with no arguments does a dry run of the current folder. |
| 9 | Contextual disclosure | Met | `help` lists next steps: make the changes (the same command with `--execute -y`), name a folder that needs you, see every row or every reason. |
| 10 | Consistent way to get help | Met | The home view, and a tool run with no folder named, start with `bin` (the path of the running file, `~` for home) and `description`. Every tool has a concise `--help` with examples. `-v`, `-V` and `--version` print the bare version; in the `.pyz` files they answer before any tool module loads (a test checks that only the leaf `plex_library_tools/__init__.py` is imported). |
