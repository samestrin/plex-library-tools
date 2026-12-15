# Changelog

All notable changes to plex-library-tools are documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The tool commands now use dashes, the same as `plex-library-tools`: `plex-correct-tv-dirs`, `plex-correct-anime-dirs`, `plex-correct-dirs`, `plex-make-shows`, `plex-make-seasons`, `plex-make-all-seasons`, `plex-make-movie-years`, `plex-make-movie-extras` and `plex-reduce-duplicates`. The release `.pyz` files have the new names too. The old underscore names are gone. Older entries below keep the names the tools had then.

## [0.7.3] - 2026-12-11

### Added

- `--review` in `plex_correct_tv_dirs`, `plex_correct_anime_dirs`, `plex_make_seasons`, `plex_make_all_seasons` and `plex_reduce_duplicates`: with `--execute` at a terminal, each folder that needs you and has choices gets a question (the candidate shows, keep every copy or the larger one, which copy stays). A skipped folder still needs you; a show you pick is saved as an override. It is refused with AXI output, without `--execute`, and with no terminal.
- `plex_make_seasons --preserve-best` (and `plex_make_all_seasons`): when copies would get the same name, the best by the `plex_reduce_duplicates` rules stays (`--library tv` or `anime` picks the settings) and the others move to `.plex_trash`. It needs `ffprobe`.

### Changed

- `plex_make_seasons` and `plex_make_all_seasons`: a file that is byte for byte the same as the other file with its target name moves to `.plex_trash`; the shortest path stays. Two downloads of one release no longer stop the show.
- `plex_reduce_duplicates`: copies that tie on every rule no longer need you; the shortest path stays. An untagged audio language counts as the original when no copy has another language, so the resolution decides.

## [0.7.2] - 2026-12-10

### Added

- `plex_correct_dirs --no-resolution` (or `PLT_DIRS_RESOLUTION=no`): leave the resolution out of the clean name (`Movie Name (2020)`), and take a bracketed one off a name that is otherwise clean. `--resolution` turns it back on for one run. The default is unchanged (`Movie Name (2020) [1080p]`). A bad value is a usage error (exit 2).

### Changed

- README: the "Built for scripts" Why bullet is now "Built for pipelines, not clicks": most Plex media managers are GUI apps, and these tools are quick commands to chain into a pipeline.
- README: the plex-library-tools logo at the top, in black and white versions for light and dark themes, like the other tools in the series.
- `docs/demo/downloads.gif` (recorded from `docs/demo/downloads.tape` with VHS), `docs/images/flash-gordon-evidence.png`, `docs/images/cover.jpg` and `docs/images/cover-devto.jpg`: images for a blog post about the tools. `cover.jpg` (1280x640) is also the GitHub social preview. Every name in them is made up or from the sample library.

### Fixed

- `plex_make_seasons` and `plex_make_all_seasons` remove the release folders their moves leave empty (`Show.S01.1080p/` and its empty `Subs/`). They were left behind as empty folders inside the show. A folder with anything left in it stays, and the show folder is never removed. `plex_make_movie_extras` uses the same code to remove its emptied extras folders.

## [0.7.1] - 2026-12-10

### Changed

- The home view of each tool (a dry run with no folder named) always ends with next steps, exits 0 when folders need you (they are still counted; a run on a named folder keeps exit 3), and for a show tool with no database key lists the show folders it would check and how to add a key, exit 0 (a named folder with no key is still exit 1). Found with the `axi-axi` validator, which now passes every check it runs on all ten commands (it skips three that do not apply).

## [0.7.0] - 2026-12-10

### Added

- `benchmarks/axi_size.py` and [benchmarks/RESULTS.md](benchmarks/RESULTS.md): the size of each tool's TOON result against the same result as JSON on a made-up library, in a clean environment (no settings, no network, a stand-in `ffprobe` so the duplicates and extras tools make real decisions), with the JSON parsed and the TOON decoded by the TOON project's decoder; TOON is 15.4% to 46.5% smaller per command, 38.1% over all. The byte counts are the same on every machine, and a test checks the committed ones.
- Installed commands answer `-v`, `-V` and `--version` before any tool module loads (`plex_library_tools/fastpath.py`), like the `.pyz` files.
- `docs/axi-audit.md` names the evidence for each principle (file, line and test) and the two remaining justified exceptions.
- `toon-format` (the TOON project's Python decoder) as a dev dependency on Python 3.10+: tests decode every tool's TOON result and compare it with the JSON result.
- `plex-library-tools`: the home view of the current folder (AXI principles 7, 8 and 10): the tool's path and description, what the folder looks like (a TV or movie library, downloads, one show or movie), its counts from at most 50 folders, the nine tools, and the tools to run next. `plex-library-tools setup [--target claude,codex,opencode] [--dry-run] [--path DIR]` registers it as a session hook for Claude Code (with the skill), Codex (with `[features] hooks = true`) and OpenCode (a plugin), writing only inside the project folder, keeping other settings, repairing a moved file, and changing nothing on a second run. The skill file is generated from the same source, and a test keeps the committed copy equal to it. A tenth `.pyz`, `plex-library-tools.pyz`.
- AXI: `--fields LIST` adds row fields (`path`, `decided_by`, `score`, `margin`, `chosen`, `moves`, `skipped`). A reason over 200 characters ends `... (truncated, N chars total)`, and `--full` now also shows every reason whole. A run with no folder named starts with `bin` and `description` (the home view). Every `--help` ends with examples.

### Changed

- `-v`, `-V` and `--version` print only the version (`0.7.0`); in the `.pyz` files they answer before the tool's code loads. `--verbose` no longer has a short form.
- The override commands are idempotent: `--get-override` of a name with none and `--delete-override` of a missing one exit 0 (they exited 1), and setting the same name again says `unchanged`.

## [0.6.0] - 2026-12-09

### Added

- AXI output for agents, in every tool ([docs/axi.md](docs/axi.md)): one compact TOON result on stdout with `counts`, one row per folder (`folder`, `status`, `to`, `reason`; changes first, at most 50 unless `--full`) and `help` next steps; `--json` gives the same result as JSON and `--min` only the changed paths. Errors are results on stdout with a code, a message and a hint, with the same exit codes. It never asks a question (`--execute` needs `-y`), and `-v` and `--no-color` are usage errors in this mode. A standard-library TOON encoder (`cli/toon.py`), an agent skill (`skills/plex-library-tools/SKILL.md`) and an audit against the ten AXI principles ([docs/axi-audit.md](docs/axi-audit.md)) come with it.
- `plex_make_movie_extras PATH`: moves each movie's extras into the folders Plex reads for them (`Trailers`, `Featurettes`, `Deleted Scenes`, `Behind The Scenes`, `Interviews`, `Scenes`, `Shorts`, `Other`), so Plex shows them as extras and not as another version of the movie. It takes videos from `Extras`, `Bonus`, `Special Features` and similar folders (and from a Plex folder spelled another way, such as `BehindTheScenes`), and loose videos whose names say trailer, interview and the like. The kind comes from keywords after the movie's title, so a keyword in the title itself does not count; a video from an extras folder with no keyword goes to `Other`. Each extra keeps its name, takes its subtitles along, and an extras folder left empty is removed. The movie, its parts and editions, samples and other loose videos never move. A candidate at least half as long as the movie (by ffprobe, or by file size without it), a folder with no movie file, or a target that exists needs you, and nothing in that folder moves. This reverses the 0.5.0 note that the old extras tools would not be ported: extras in non-Plex folders turned out to be common.
- `plex_reduce_duplicates` ranking settings, each a flag, an environment variable or a config-file line, and each settable for every library (`PLT_REDUCE_CENSOR`) or for one (`PLT_REDUCE_ANIME_CENSOR`, which wins; the flag beats both):
  - `--censor ORDER` / `PLT_REDUCE_CENSOR`: rank by the censorship tag in the name (`uncensored,untagged,censored`). Off by default.
  - `--sources ORDER` / `PLT_REDUCE_SOURCES`: rank by the source in the name (`bluray,web-dl,webrip,hdtv`); a source left out, or a name with no source, ranks after the listed ones. Off by default.
  - `--min-length SHARE` / `PLT_REDUCE_MIN_LENGTH`: a copy shorter than this share of the longest copy loses first (default 0.9, as before; 0 turns it off). `-v` now marks such a copy `(short)`.
  - `--rank-by ORDER` / `PLT_REDUCE_RANK_BY` takes a list of `language`, `resolution`, `censor` and `source`; steps left out follow in that order, so the old values `language` and `resolution` work as before.
  Tags are read from the names below the show or movie folder, and only from the first episode, season, year or resolution tag on, so a title such as "Web" or "Unc" is never read as a tag. A `--rank-by` step whose order is off (`censor` without `--censor`) is a usage error. With the defaults, every result is the same as before.
- `plex_reduce_duplicates --only TEXT`: only folders whose name holds TEXT (case and accents do not count). An empty `--only` is a usage error.
- `plex_reduce_duplicates` reads files with up to 8 ffprobe runs at once (`--workers N` / `PLT_WORKERS`, 1 to 64), after finding the copies of every folder, and keeps what it read in the cache (`~/.cache/plex-library-tools/cache.db`) for 90 days, as long as a file keeps its size and modification time. `--no-cache` skips the cache. A file that can't be read, or that changes while it is read, is not cached.

### Changed

- CI and the release workflow run on GitHub-hosted runners (`ubuntu-latest`, uv from `astral-sh/setup-uv`).
- **Output in a pipe:** when stdout is not a terminal (a pipe, a file, a cron job), every tool now prints the AXI result instead of the human lines. Set `PLT_OUTPUT=human` (in the environment or `~/.config/plex-library-tools/.env`) to keep the old output in cron jobs and scripts that read it; `PLT_OUTPUT=axi` gives AXI output at a terminal too. At a terminal the output is unchanged.
- Shortened flags are no longer accepted (`--exec` for `--execute` is now an unknown flag), so a typo can't select another flag.
- Examples, help text, code comments and test data use made-up show and movie names and made-up database IDs instead of real ones, and real release-group names in test data are replaced, except the groups the parser must know (`BARE_GROUPS`). Behavior does not change: every test checks the same case as before (accents, colons, acronym dots, a number as the title, country tags, native-script titles, brackets, near-miss spellings).
- README: a new first sentence and a new Why section (a large library is too big to fix inside Plex; Plex matches by folder name; nothing changes until you say so; built for scripts; the LLM never decides alone). Every example uses made-up names or the names of old, widely known works (TV shows from the 1950s and 1960s, silent and early films, open-movie projects), and every output block is a real run: the show tools on the sample library, the other tools on folders made for the example. The anime section describes the AniList search instead of showing output.
- `samples/library.txt` now holds only TV shows from the 1950s and 1960s (and the remakes they must be told apart from, such as the 1954 Flash Gordon against the 1979, 1996 and 2007 shows), a 1917 anime short film, and made-up names: 12 folders, 134 files, every answer checked against TVDB, TMDB and AniList.
- `tests/test_repo_hygiene.py` has a private title check: titles listed in a file outside the repo (`PLT_PRIVATE_TITLES`, default `~/.config/plex-library-tools/private-titles.txt`) must not appear in any tracked file. A title of two or more significant words matches anywhere; a one-word title matches only in a folder or release shape (`Title (2020)`, `Title.2020.`, `Title.S01`, `Title - 05`) and only where a name starts, so it is not found inside a longer title. The test is skipped when the list is absent, as in CI.

## [0.5.0] - 2026-12-05

Releases before 0.6.0 were made in a private repository and are not published; their notes are kept here.

### Added

- `plex_reduce_duplicates LIBRARY`: finds copies of the same episode (same season and episode in one show folder) or movie (same edition in one movie folder) and keeps the best one. The others move to a trash folder (`--trash`, default `LIBRARY/.plex_trash`, keeping their folders) with their subtitles; nothing is deleted. The best copy plays to the end (a copy under 90% of the longest one's length loses), then wins on your language order and the resolution, then HDR, HEVC/AV1 and size. The language order is a setting: `PLT_REDUCE_TV` (default `dub,original+subs,original`), `PLT_REDUCE_ANIME` (default `original+subs,original+burned,dub`) and `PLT_REDUCE_MOVIES`, or `--prefer` for one run; `PLT_LANGUAGE` or `--language` is your language (default `en`). `PLT_REDUCE_RANK_BY` or `--rank-by resolution` puts the resolution before the language. Settings come from the flag, the environment, then `~/.config/plex-library-tools/.env`. Samples, extras folders, parts (`cd1`, `cd2`) and different editions are never copies. Without ffprobe, when a copy can't be read, when an unknown language must decide, or when the copies are equal, the folder needs you and nothing moves.
- `plex_make_movie_years LIBRARY`: moves each movie folder into a folder named after its year (`Saltmere (2021)` goes to `2021/Saltmere (2021)`). The year is the last `(YYYY)` in the name, so `Movie (2001) Remastered (2020)` goes to `2020/` (the old tool took the first). A target that exists needs you (the old `mv -n` skipped it without a word), and a run inside a year folder never makes `2021/2021/`. Ported from `plex_make_years` in media-library-tools. The old `plex_make_dirs` (now `plex_correct_dirs`) and the two extras tools (Plex reads `Trailers/` and `Featurettes/` on its own) are not ported.
- `plex_make_shows FOLDER`: gathers loose episode releases (`Show.S01`, `Show.S01E02.mkv`, `Show - 1x02`, `[Group] Show - 05`) into one folder per show. A show folder that is already there is used (`Ashfall.S05E06.mkv` goes into `Ashfall (2014)`), and a release year picks between `Captain Meridian (1963)` and `Captain Meridian (2005)`. Otherwise a new folder gets the clean title. Two folders that fit, releases with different years, or a target that exists leave that show as it is (needs you). It replaces the manual merge step: run it, then `plex_make_all_seasons`, then `plex_correct_tv_dirs` or `plex_correct_anime_dirs`. Nothing is written over or deleted.
- `plex_make_seasons SHOW` and `plex_make_all_seasons LIBRARY`: move each episode into its season folder (`Season 1`, or the `Season 01` or `Specials` folder the show already has), with its subtitles: a subtitle named after its episode, in a folder named after it (`Subs/Show.S01E01/2_English.srt` becomes `Show.S01E01.2_English.srt`), or with its own season number. Samples stay, a folder with archives (`.rar`, `.r00`, `.zip`, `.7z`) and no video is flagged `[ARCHIVES ONLY]` (exit 3), and a clash leaves the whole folder as it is (needs you) instead of the old `_1` copies. Nothing is deleted. Ported from media-library-tools; the base flags and labels are the same as every other tool's.

### Changed

- The README has a section for each new tool, their settings, and a typical order to run the tools in. The install step installs every `.pyz` in the release.

### Fixed

- Release names: a season tag glued to the title with a dash (`Fable.strange.Mirror-S01`) is split off, and a release group named first without brackets (`ToonsHub_Show_S01E07`) is dropped, in both the show tools and `plex_correct_dirs`. A season range (`S01-S02`) keeps its dash.

## [0.4.0] - 2026-12-04

### Added

- `plex_correct_dirs`: cleans release names in a folder (`Movie.Name.2020.1080p.BluRay.x264-GRP` becomes `Movie Name (2020) [1080p]`) and gives each loose video a folder of its own. Ported from media-library-tools, with fixes: underscores become spaces, acronyms keep their dots, leftover tags after the resolution are dropped, a year that starts the title is kept as part of it, and a clash needs you instead of being skipped. It takes the base flags every tool shares; `--dry-run` is now the default, and `--force` is gone.
- Search titles from the LLM: when a folder would need you and no show found has its title (and no database failed), the LLM may suggest up to three other titles, such as the English title or a spelling fix. They are only searched; the evidence still decides, and a show found this way needs evidence beyond its name and year. The reason and `--report` name the suggestions. Suggestions are cached, so a later run does not ask again. `--no-llm` turns this off.

### Changed

- The README follows the README standard: five Why bullets, a checksum step and Uninstall in Install, a table of the three commands, and real output from the sample library. The `--help` LLM group is now called "LLM" and says it also suggests search titles.
- Every tool shares one set of base flags (`--execute`, `-y`, `--report`, `--no-color`, `-v`, `--debug`, `--version`) with the same help text, and the same labels; `[WOULD MOVE]` and `[MOVED]` are new. The help of `--execute`, `-y` and `--report` now speaks of changes, not only renames.
- The LLM breaks a tie only when the best show has the passing score (60 for TV, 50 for anime). Before, it could pick between shows the evidence barely supported.

## [0.3.0] - 2026-12-04

### Added

- `plex_correct_anime_dirs`: the anime tool, with the same flags as the TV tool. It searches AniList (no key needed), and TMDB and TVDB when their keys are set. One AniList entry is one season: its episode count is evidence, never a reason to rule a show out. An exact title with no rival within 15 points can decide (50 points). `--import-overrides [PATH]` copies the old script's overrides once, never replacing one you set; a `:` or `?` in an old name is made safe the way database titles are. The old `--set/--get/--delete/--key/--value` are now the shared override flags.
- Episodes in files with no season (`Lirien - 01.mkv`) are counted, for the AniList episode count.
- Overrides: `--set-override FOLDER NAME`, `--get-override FOLDER`, `--delete-override FOLDER`, `--list-overrides`. An override wins over every database result and makes no network call. They are kept in `~/.config/plex-library-tools/overrides.json`, one section per tool, so `--clear-cache` never removes them. A `NAME` without a year sets only the title: it is the only title searched, and the year comes from the evidence, so the old script's title-only overrides import too.
- Full seasons are evidence: a season on disk that holds every episode the database lists (1 to n) adds 5 points, at most 10. A missing episode means no points.

### Changed

- A renamed folder now gets the database's title by default, as the anime tool always did: TMDB's name (English, as Plex shows it), else TVDB's English translation, else TVDB's name. A country tag in the folder title, such as `(US)`, is kept. `--original-title` keeps the folder's own title.

### Removed

- `--db-title`: the database title is now the default.

## [0.2.0] - 2026-12-03

### Changed

- The project is described as what it is becoming: a growing collection of CLIs for Plex library folder maintenance, starting with TV and anime show folders.

### Added

- LLM tie-breaker (optional, any OpenAI-compatible server: `--llm-url`, `--llm-model`, `--llm-key`, or `PLT_LLM_URL`, `PLT_LLM_MODEL`, `PLT_LLM_API_KEY`). It is asked only when two or more shows still fit, sees only those shows, and is asked twice with the list in reverse order; its pick counts only when both answers name the same listed show with high confidence. Otherwise the folder still needs you, and the reason says why. `--no-llm` turns it off. Thinking models get room to answer (`max_tokens` 8192).
- CI can also be started by hand ("Run workflow" on the Actions page).
- Audio language: when `ffprobe` is installed, the first audio track of up to 3 files is read, and a match with the show's original language counts as evidence (+5).

## [0.1.0] - 2026-12-03

### Added

- `plex_correct_tv_dirs`: renames TV show folders to `Title (Year)`. It searches TVDB and TMDB, pairs their results by ID, removes shows the folder's evidence rules out (each with its reason), scores the rest, and renames only when one show wins clearly and for a reason beyond its title; otherwise the folder is listed as "needs you". Dry run by default; `--execute` (with `-y` for cron), `--report PATH` (JSON), `--db-title`, `--recheck-years`, `--no-cache`, `--clear-cache`, `--no-color`, `-v`, `--debug`. Exit codes 0, 1, 2 and 3 (done, some folders need you).
- Folders that already have a year are left alone unless `--recheck-years` is given. Tags after the year (`(2017) [QxSubs]`) and alternate titles in brackets (`New Rustlers (Laço Novo)`, searched as a second title) are understood.
- When TVDB and TMDB give different years, TMDB's is used, as Plex shows it, and the other year is named in the reason.
- Renames never replace an existing folder; one run at a time (a lock in the cache folder).
- A single-file build of each tool (`scripts/build_zipapp.py`, attached to releases), runnable with only Python 3.9 or newer.
- Labels are colored on a terminal only (`--no-color` and `NO_COLOR` turn it off).
- Repository setup: MIT license, vision, CI on Python 3.9 and 3.12, and hygiene tests that fail on a missing license, vision or changelog, and on private host names or LAN addresses in the repo.
- Folder name evidence: the show title, a trailing year (`(YYYY)`, `[YYYY]` or `.YYYY`) and release tags, matched as whole words, so a leading `[Group]` tag never empties the title and titles such as "Snatchway" or "1931" stay whole.
- Episode file evidence: season and episode numbers (`S01E02`, `1x02`, `Season N` folders), the highest season, the episode count per season, years in release names (air dates are not years), and episode titles from file names.
- Script detection for titles: Japanese (kana), Korean (Hangul), and ideographs only (left undecided, since they can be Japanese or Chinese).
- Show databases: TVDB v4 (API key, optional subscriber PIN, Bearer token with one automatic login again when it expires) and TMDB v3 (read access token in the Authorization header). A search returns every result (up to 100 from TMDB), none picked; details add aliases, other databases' IDs, episode counts per season and, from TVDB, episode titles.
- A JSON HTTP client that retries 429 and 5xx replies (honouring `Retry-After`) and network errors, and never puts a key, PIN or token in an error or log line.
- A local SQLite cache (`~/.cache/plex-library-tools/cache.db`): searches for 7 days, empty searches for 1 day, details for 30 days; expired entries are removed, and an episode list that could not be read to the end is never cached or trusted.
- Keys are read from the command line, the environment, `./.env`, `~/.config/plex-library-tools/.env`, then `~/.media-library-tools/.env` (the old tools' file). Quoted values and ` # comments` after a value are understood.

[Unreleased]: https://github.com/samestrin/plex-library-tools/compare/v0.7.3...HEAD
[0.7.3]: https://github.com/samestrin/plex-library-tools/compare/v0.7.2...v0.7.3
[0.7.2]: https://github.com/samestrin/plex-library-tools/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/samestrin/plex-library-tools/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/samestrin/plex-library-tools/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/samestrin/plex-library-tools/releases/tag/v0.6.0
