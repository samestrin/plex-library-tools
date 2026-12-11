# AXI output

Every tool has a second output mode for agents, following the [AXI](https://axi.md) design principles. It prints one compact result in [TOON](https://toonformat.dev) on stdout: counts, one row per folder, and next steps. Errors are structured too. People at a terminal see the same output as before.

## Turning it on

| How | Result |
|---|---|
| `--axi` | AXI output, even at a terminal. |
| `--json` | The same result as JSON. |
| `--min` | Only the path of each folder that changes (or would change), one per line. |
| `--full` | Every row and every reason in full, not the first 50 rows and 200 characters. |
| `--fields LIST` | More row fields, from `path`, `decided_by`, `score`, `margin`, `chosen`, `moves`, `skipped` (`moves` and `skipped` are counts). |
| `PLT_OUTPUT=axi` | AXI output always. |
| `PLT_OUTPUT=human` | The human output always, also in a pipe or a cron job. |
| `PLT_OUTPUT=auto` (default) | AXI output when stdout is not a terminal (a pipe, a file, an agent's shell), the human output at a terminal. |

`PLT_OUTPUT` is read from the environment or the config files, like every setting. Each of `--axi`, `--json`, `--min`, `--full` and `--fields` turns AXI output on.

AXI output never asks a question: `--execute` needs `-y`. `--verbose` and `--no-color` only change the human output, so in AXI mode they are usage errors. `--json` gives every field of the result, and `--report PATH` still writes every decision in full.

`-v`, `-V` and `--version` print only the version (`0.7.0`), before any other module loads.

## The result

```text
tool: plex_make_movie_years
version: 0.7.2
path: /mnt/media/Movies
dry_run: true
counts:
  total: 3
  move: 2
  ok: 1
folders[3]{folder,status,to,reason}:
  Metropolis (1927) Restored (2010),move,"2010",the year is 2010
  Sintel (2010),move,"2010",the year is 2010
  His Girl Friday,ok,null,no year in the name; it stays
help[1]: Run `plex_make_movie_years /mnt/media/Movies --execute -y` to make 2 changes
```

A run with no folder named (the current folder) is the home view: the result starts with `bin` (the tool's path, with your home folder as `~`) and `description` (what the tool does), then the rows.

| Field | Meaning |
|---|---|
| `tool`, `version` | The tool and its version. |
| `path` | The folder the tool ran on. |
| `dry_run` | `true` until `--execute` is given. |
| `counts` | `total`, then the number of folders with each status (only the statuses that occur). |
| `bin`, `description` | Only in the home view (no folder named). |
| `folders` | One row per folder: `folder` (its name), `status`, `to` (the new name or year folder, or `null`), `reason` (a longer reason is cut at 200 characters and ends `... (truncated, N chars total)`; `--full` shows it whole), then the `--fields` columns. Rows that change come first, then the ones that need you, then errors, then `ok`. |
| `shown` | Present only when rows were cut: `50 of 120`. `--full` shows them all. |
| `report_error` | Present only when `--report` could not be written (the exit code is then 1). |
| `help` | Next steps, as commands to run: make the changes, name a folder that needs you, see every row or every reason. Left out when there is nothing to do. |

Statuses: `rename`, `move` (in a dry run), `renamed`, `moved` (with `--execute`), `needs_you`, `archives`, `error`, `ok`.

A show tool with no database key, run with no folder named, lists the show folders it would check (`folders` rows of `folder` and `with_year`, and `database: none`) with the steps to add a key, and exits 0; on a named folder, no key is an error (exit 1).

An empty run says so: `counts` is `total: 0`, `folders: []`, and `help` names the folder to give instead. With `--min`, no line means no folder changes; an error (such as a report that could not be written) follows the paths as an `error` result.

The override commands of `plex_correct_tv_dirs` and `plex_correct_anime_dirs` answer with an `override` object (`folder`, `name`, `action`), or with `count`, `file` and an `overrides` table for `--list-overrides`. They are idempotent: setting the same name again gives `action: unchanged`, removing an override that is not there gives `action: none` (a no-op), and asking for one that is not set gives `name: null` with a `help` line; all three exit 0. `--import-overrides` answers with `imported` (`added`, `skipped`, `already`, `file`) and a `skipped` table.

## The home command

`plex-library-tools` with no arguments is the home view of the current folder. It reads at most 50 folders one level down and never the network:

```text
bin: ~/.local/bin/plex-library-tools
description: "Command-line tools for large Plex libraries: ..."
version: 0.7.2
folder: /mnt/media/TV
looks_like: tv library
counts:
  folders: 10
  videos: 0
  shows: 10
  movies: 0
  with_year: 1
tools[9]{tool,does}:
  plex_correct_tv_dirs,Rename TV show folders to Title (Year) with TVDB and TMDB
  ...
help[3]: Run `plex_correct_tv_dirs /mnt/media/TV` to see which show folders need a year or a better name,...
```

`looks_like` is `tv library`, `movie library`, `downloads`, `one show`, `one movie`, `not a media folder` or `empty folder`; `sampled: 50 of N folders` appears when there are more folders than it reads. `help` names the tools to run for that kind of folder.

`plex-library-tools setup` registers the home view as a session hook, so an agent session in that folder starts with it:

| Target | Files (inside the project folder only) |
|---|---|
| `claude` (default) | a `SessionStart` hook in `.claude/settings.json`, and the skill in `.claude/skills/plex-library-tools/SKILL.md` |
| `codex` | a `SessionStart` hook in `.codex/hooks.json`, and `[features] hooks = true` in `.codex/config.toml` |
| `opencode` | a plugin, `.opencode/plugins/plex-library-tools.js`, that adds the home view to the system context |

The hook runs the bare `plex-library-tools` when your `PATH` finds this same file, otherwise its absolute path (through Python for a `.pyz` that is not executable). Other settings and hooks are kept; a hook it wrote earlier that names a moved file is repaired; a second run changes no bytes; `--dry-run` writes nothing. It refuses the home folder, a settings file that is not valid JSON, a symlink that leads out of the folder, and a plugin file it did not write. The result lists each file with `wrote`, `would_write` or `unchanged`.

## Errors and exit codes

An error is a result of its own on stdout, with a code, a message and, where one exists, a hint that names the command to run:

```text
error:
  code: usage
  message: "unrecognized arguments: --stat"
  hint: "Run `plex_make_movie_years --help`; valid flags: --help, --execute, --yes, ..."
```

| Exit code | `code` | Meaning |
|---|---|---|
| 0 | | Done; nothing needs you. A second run of a finished job is also 0, and so is the home view (a dry run with no folder named), which counts the folders that need you instead. |
| 1 | `error` | An error: no database key, an unreadable folder, another run holds the lock, a report that could not be written. |
| 2 | `usage` | A usage error: a bad path or flag, a flag that does not apply to AXI output, `--execute` without `-y`, a bad setting. |
| 3 | | Done, but some folders need you (see the rows with `needs_you`). Only on a run that names a folder, or with `--execute`, so a script or cron job can branch on it. |

Diagnostics (a missing ffprobe, `--debug` logging) go to stderr and are never part of the result.
