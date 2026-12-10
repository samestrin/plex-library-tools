# AXI audit

How plex-library-tools meets each of the ten [AXI](https://axi.md) principles, as of the release that added AXI output. A gap is listed with its reason.

| # | Principle | Status | Notes |
|---|---|---|---|
| 1 | Token-efficient output | Met | TOON on stdout, from a standard-library encoder (`plex_library_tools/cli/toon.py`). `--json` gives the same data as JSON. |
| 2 | Minimal default schemas | Met, with a gap | Rows have four fields (`folder`, `status`, `to`, `reason`). Gap: no `--fields` flag; `--report PATH` writes every field of every decision instead. |
| 3 | Content truncation | Met | Rows are cut at 50 with `shown: 50 of N` and a `--full` hint; a reason is cut at 200 characters. Gap: a cut reason does not state its full length; `--report` has it. |
| 4 | Pre-computed aggregates | Met | `counts` gives the total and the number per status. |
| 5 | Definitive empty states | Met | `counts.total: 0`, `folders: []` and a hint. |
| 6 | Structured errors and exit codes | Met, with gaps | Errors are results on stdout with a code, a message and a hint; exit codes 0, 1, 2, plus 3 for "done, but some folders need you". Unknown flags fail with the list of valid flags; `--execute` never prompts in AXI mode. A second run of a finished job is a no-op with exit 0. Shortened flags (`--exec`) are refused as unknown. Gap: `--get-override` and `--delete-override` of a missing override exit 1, as they always have. |
| 7 | Ambient context | Partly met | An installable skill ships in `skills/plex-library-tools/` (`npx skills add samestrin/plex-library-tools --skill plex-library-tools`). Gap: no session hook and no setup command; the tools act on folders the agent names, so there is little state to show at session start. |
| 8 | Content first | Met | A tool run with no arguments does a dry run of the current folder and prints the result. |
| 9 | Contextual disclosure | Met | `help` lists next steps: make the changes (the same command with `--execute -y`), name a folder that needs you, see every row. |
| 10 | Consistent way to get help | Met, with gaps | Every tool has a concise `--help`. Gaps: `-v` means `--verbose` (kept from earlier releases, so scripts do not break) and `--version` prints `tool version`, not a bare version; the result names the tool and version but not the executable's path. |
