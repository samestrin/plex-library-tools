---
name: plex-library-tools
description: Fix Plex library folders from the shell - rename TV and anime show folders to Title (Year) with TVDB/TMDB/AniList evidence, clean release names, sort episodes into season folders, put movies in year folders, move movie extras into Plex's extras folders, and set aside duplicate copies. Use when a Plex library has wrong or messy folder names, loose episodes, duplicates or misplaced extras.
---

# plex-library-tools

Nine command-line tools for Plex library folders. Each one is a dry run until you add `--execute -y`, never writes over or deletes a file, and prints a compact TOON result when its output goes to a pipe (or with `--axi`; `--json` for JSON).

Run `plex-library-tools` in a library folder first: it says what the folder looks like and which tool to run.

Not installed? Run a tool without installing anything:

```sh
uvx --from git+https://github.com/samestrin/plex-library-tools.git <tool> <folder>
```

| Tool | What it does |
|---|---|
| `plex_correct_tv_dirs PATH` | Rename TV show folders to Title (Year) with TVDB and TMDB. |
| `plex_correct_anime_dirs PATH` | Rename anime folders the same way with AniList too. |
| `plex_correct_dirs PATH` | Clean release names and give each loose video a folder. |
| `plex_make_shows PATH` | Gather loose episode releases into one folder per show. |
| `plex_make_seasons PATH` | Move one show's episodes into season folders. |
| `plex_make_all_seasons PATH` | Move every show's episodes into season folders. |
| `plex_make_movie_years PATH` | Move each movie folder into its year folder. |
| `plex_make_movie_extras PATH` | Move movie extras into Plex's extras folders. |
| `plex_reduce_duplicates PATH` | Keep the best copy of each episode or movie and trash the rest. |

How to use them:

1. Run the tool on the folder; read `counts` and the `folders` rows.
2. Rows with `needs_you` are folders the tool left alone, with the reason. For the show tools, `--set-override "<folder>" "<name>"` names one by hand.
3. Run the `help` command the result suggests (the same command with `--execute -y`) to make the changes.

Exit codes: 0 done, 1 error, 2 usage error (retrying it unchanged will not help), 3 done but some folders need you. Errors are TOON results on stdout with a `hint`. A cut result says so (`shown: 50 of N`, `... (truncated, N chars total)`); `--full` shows everything.
