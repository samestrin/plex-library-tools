<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/plex-library-tools-logo-white.png">
  <img src="docs/images/plex-library-tools-logo-black.png" alt="plex-library-tools logo" width="480">
</picture>

---

Command-line tools for large Plex libraries: fix folder names by looking each show up in TVDB, TMDB and AniList (with an optional LLM to choose between close matches), sort episodes into season folders, set aside duplicate copies, and leave a folder alone when the answer is not clear.

[![CI](https://github.com/samestrin/plex-library-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/samestrin/plex-library-tools/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

How the folder naming works: [Evidence-Based Folder Naming for Plex: TVDB, TMDB, AniList and LLM Tie-Breaks](https://dev.to/samestrin/evidence-based-folder-naming-for-plex-tvdb-tmdb-anilist-and-llm-tie-breaks-42he) (DEV).

## Why

- **A large library is too big to fix inside Plex.** Plex fixes a wrong match one show at a time, by hand, and never renames or moves your files. These tools work on the folders themselves: a whole library, one show, or one season, in one command.
- **Plex matches by folder name, so a wrong name means a wrong show.** A remake and its original share a name, so a folder with no year can match either one. Each tool reads the folder's own evidence (season and episode numbers, episode titles, years in release names) and checks it against TVDB, TMDB and AniList: a folder holding 39 episodes of season 1 cannot be a remake whose season 1 has 21. A folder is renamed only when one show clearly fits; otherwise it is listed as "needs you", with the reason, and left as it is.
- **Nothing changes until you say so, and nothing is lost.** Every run is a dry run until you add `--execute`. `--report` saves each folder's evidence and the shows that were ruled out, `--set-override` sets a folder's name by hand for every later run, and no tool writes over or deletes a file: extra copies go to a trash folder.
- **Built for pipelines, not clicks.** Most Plex media managers are GUI apps that you click through. These are quick commands: every tool takes the same flags, `-y` skips the question, and the exit code tells a script what happened (3 means some folders need you), so you can chain them into a pipeline and run it from cron. Only the Python 3.9 standard library is used, so one file per tool in `/usr/local/bin` is enough for a cron job on a NAS.
- **An LLM can help, but never decides alone.** An optional LLM (any OpenAI-compatible server, local or not) may choose between close matches, asked twice with the list reversed, or suggest other titles to search when no show has the folder's title. It can only pick a show the databases returned; the evidence still decides.

## Install

From a release (one file per tool, Python 3.9 or newer). The assets are one `.pyz` per command (the ten in [Usage](#usage)) and `checksums.txt`:

```sh
gh release download --repo samestrin/plex-library-tools --pattern '*.pyz' --pattern checksums.txt
sha256sum -c checksums.txt        # on macOS: shasum -a 256 -c checksums.txt
for f in *.pyz; do sudo install -m 755 "$f" "/usr/local/bin/${f%.pyz}"; done
```

With [uv](https://docs.astral.sh/uv/), all tools in their own environment:

```sh
uv tool install git+https://github.com/samestrin/plex-library-tools.git
```

Or run a tool once, with nothing installed:

```sh
uvx --from git+https://github.com/samestrin/plex-library-tools.git plex-correct-anime-dirs --help
```

From source:

```sh
git clone https://github.com/samestrin/plex-library-tools.git
cd plex-library-tools
uv sync
uv run plex-correct-tv-dirs --help
```

For an agent, there are two ways; you need only one. The tools answer agents with [AXI output](#output-and-exit-codes) either way.

- A session hook (Claude Code, Codex, OpenCode): run `setup` in your library or project folder. Each session there then starts with the home view in the agent's context: what the folder looks like and which tool to run. It writes only inside that folder (`.claude/settings.json` and the skill, `.codex/hooks.json` and `.codex/config.toml`, `.opencode/plugins/plex-library-tools.js`), keeps your other settings, and a second run changes nothing.

  ```sh
  plex-library-tools setup                                 # Claude Code
  plex-library-tools setup --target claude,codex,opencode
  ```

- An Agent Skill, loaded only when a task needs it (any agent that reads Agent Skills):

  ```sh
  npx skills add samestrin/plex-library-tools --skill plex-library-tools
  ```

### Upgrade

Download the new release files over the old ones, or run `uv tool upgrade plex-library-tools`.

### Uninstall

Remove the files from `/usr/local/bin`, or run `uv tool uninstall plex-library-tools`. The cache is in `~/.cache/plex-library-tools/`; your settings and overrides are in `~/.config/plex-library-tools/`.

## Quick start

Set one database key (see [Configuration](#configuration)), do a dry run on your TV library, read the list, then rename. The output below is a real run on the [sample library](#development):

```sh
export TMDB_READ_ACCESS_TOKEN=...
plex-correct-tv-dirs /mnt/media/TV
plex-correct-tv-dirs /mnt/media/TV --execute
```

```text
[WOULD RENAME] Bonanza -> Bonanza (1959)  (score 70)
[WOULD RENAME] Flash Gordon -> Flash Gordon (1954)  (score 65)
[NEEDS YOU] Flash.Gordon.S01.1080p.WEB: Flash Gordon (1954) and Flash Gordon (1996) both fit (scores 60 and 60)
[WOULD RENAME] Petticoat Junction -> Petticoat Junction (1963)  (score 70)
[NEEDS YOU] Qwzx Imaginary Show: no show found for this title
[WOULD RENAME] Rocky.Jones.Space.Ranger.S01.1080p -> Rocky Jones, Space Ranger (1954)  (score 64.2)
[WOULD RENAME] The Andy Griffith Show -> The Andy Griffith Show (1960)  (score 65)
[WOULD RENAME] The Beverly Hillbillies -> The Beverly Hillbillies (1962)  (score 70)
[OK] The Cisco Kid (1950): the folder already has a year
[WOULD RENAME] The Lucy Show -> The Lucy Show (1962)  (score 70)
10 folders: 7 would rename, 1 ok, 2 needs you (dry run: nothing was changed; add --execute to rename)
```

## Usage

| Command | What it does |
|---|---|
| `plex-library-tools` | The home view: what the current folder looks like (a TV or movie library, downloads, one show or movie) and which tool to run; `setup` adds it to agent sessions. |
| `plex-correct-tv-dirs PATH` | Rename TV show folders to `Title (Year)` from the evidence in each folder, TVDB and TMDB. `PATH` is a library (each subfolder is a show) or one show folder. |
| `plex-correct-anime-dirs PATH` | The same for anime, with AniList as well. |
| `plex-correct-dirs PATH` | Clean the release names in a folder (`Movie.Name.2020.1080p.BluRay.x264-GRP` becomes `Movie Name (2020) [1080p]`), and give each loose video a folder of its own. |
| `plex-make-shows PATH` | Gather loose episode releases (`Show.S05E06.mkv`, `Show.S02.1080p-GRP/`) into one folder per show. |
| `plex-make-seasons PATH` | Move each episode of one show folder, with its subtitles, into its season folder. |
| `plex-make-all-seasons PATH` | The same for each show folder in a library. |
| `plex-make-movie-years PATH` | Move each movie folder into a folder named after its year (`2010/Movie (2010)`). |
| `plex-make-movie-extras PATH` | Move each movie's extras (trailers, featurettes, deleted scenes) into the folders Plex reads for them. |
| `plex-reduce-duplicates PATH` | Keep the best copy of each episode or movie, and move the other copies to a trash folder. |

Every tool is a dry run until you add `--execute`. With `--execute` it asks once before it changes anything; `-y` skips the question (needed in cron).

A typical order for new downloads: `plex-correct-dirs`, then `plex-make-shows`, then `plex-make-all-seasons`, then `plex-correct-tv-dirs` or `plex-correct-anime-dirs`. For movies: `plex-correct-dirs`, then `plex-make-movie-years`, then `plex-make-movie-extras`. Run `plex-reduce-duplicates` on a library at any time.

### TV shows

Use `--verbose` to see why a folder got its name: each candidate with its score, and each show that was ruled out.

```sh
plex-correct-tv-dirs "/mnt/media/TV/Flash Gordon" --verbose
```

```text
[WOULD RENAME] Flash Gordon -> Flash Gordon (1954)  (score 65)
    Flash Gordon (1954): title, exact title, season counts fit, full seasons, in both databases
    candidate Flash Gordon (1954) score 65.0: title +40, exact title +10, season counts fit +5, full seasons +5, in both databases +5
    ruled out Flash Gordon (2007): 39 episodes in season 1 on disk, the show has 21
    ruled out Flash Gordon (1979): 39 episodes in season 1 on disk, the show has 16
    ruled out Flash Gordon (1996): 39 episodes in season 1 on disk, the show has 26
    ...
```

A renamed folder gets the database's title in English, as Plex shows it (a show known by its original title gets its English one), and a country tag such as `(US)` in the folder name is kept, so two shows of the same name stay apart.

### Anime

`plex-correct-anime-dirs` takes the same flags as `plex-correct-tv-dirs`, and one more. It searches AniList for English, romaji and Japanese titles (no key needed), and TMDB and TVDB too when their keys are set. A folder named in romaji gets the English title, and a fansub release name (`[Group] Title - 01 (1080p) [ABCD1234]`) is read the same way as a clean folder name.

```sh
plex-correct-anime-dirs /mnt/media/Anime
```

How it differs from the TV tool:

- One AniList entry is one season, so it has no season list. Its episode count is evidence (+5) when the folder holds exactly that many episodes; it never rules a show out.
- An exact title with no other name within 15 points can decide (50 points instead of 60). Remakes with the same title still tie and need you.
- A title in Chinese characters only (`銀風`) can be Japanese or Chinese, so it needs evidence beyond its name and year.
- `--import-overrides [PATH]` copies the overrides of the old media-library-tools anime script (default `~/.cache/media-library-tools/cache.db`). The old file is only read, overrides you already set are kept, and a second import changes nothing. The old `--set`, `--get`, `--delete`, `--key` and `--value` are now the override flags below.

### Release names

`plex-correct-dirs` works on one folder, such as a downloads folder. It uses no database and no LLM, and takes the flags every tool has (`--execute`, `-y`, `--report`, `--no-color`, `--verbose`, `--debug`, `--version`) and one more, `--no-resolution`.

```sh
plex-correct-dirs /mnt/downloads
```

```text
[WOULD RENAME] Ashfall.S05.1080p.WEB-DL -> Ashfall S05 [1080p]
[WOULD MOVE] Metropolis 1927 2160p 10bit HDR BluRay 8CH x265 HEVC-QRT.mkv -> Metropolis (1927) [2160p]/Metropolis 1927 2160p 10bit HDR BluRay 8CH x265 HEVC-QRT.mkv
[WOULD RENAME] Movie.Name.2020.1080p.BluRay.x264-GRP -> Movie Name (2020) [1080p]
[OK] Show Name (2019): the name is clean
[NEEDS YOU] Show.Name.2019: Show Name (2019) already exists
5 items: 2 would rename, 1 would move, 1 ok, 1 needs you (dry run: nothing was changed; add --execute to make the changes)
```

- Dots and underscores become spaces; an acronym keeps its dots (`S.T.R.I.K.E.`).
- The release tags go (`BluRay`, `x264-GRP`, `[YTS.MX]`, a fansub checksum), and so does everything after the first of them, except the resolution, which is kept as `[1080p]` (`4K` becomes `[2160p]`). Plex ignores text in square brackets when it matches. `--no-resolution` (or `PLT_DIRS_RESOLUTION=no`) leaves it out, and also takes a bracketed resolution off a name that is otherwise clean: `Movie Name (2020) [1080p]` becomes `Movie Name (2020)`; `--resolution` turns it back on for one run. A word that can also be part of a title (`Italian`, `Extended`, `WEB`) counts as a tag only when more tags, or the end of the name, follow it: `The.Italian.Teapot.1969.1080p.BluRay` becomes `The Italian Teapot (1969) [1080p]`.
- The last year before the tags goes in parentheses. A year that starts the title is part of it (`1915.2019.1080p` becomes `1915 (2019) [1080p]`), and a plain name with spaces and no tags is already clean (`Neon Courier 2049` stays as it is).
- A season tag stays (`Ashfall S05 [1080p]`), so the show tools can still read it.
- A loose video (a video file directly in the folder) gets a folder with its clean name. Other files are left alone.
- If the new name already exists, or two entries would get the same new name, the entry needs you and nothing moves.
- The old script's `--dry-run` is now the default, and `--force` is gone: one run at a time is enforced by a lock that a crashed run never leaves held.

### Shows from releases

`plex-make-shows` works on one folder, such as a downloads folder that also holds show folders. It takes only the shared flags.

```sh
plex-make-shows /mnt/downloads --verbose
```

```text
[WOULD MOVE] Ashfall -> Ashfall (2014)
    2 releases
    Ashfall.S05E06.1080p.mkv -> Ashfall (2014)/Ashfall.S05E06.1080p.mkv
    Ashfall.S05E07.1080p.mkv -> Ashfall (2014)/Ashfall.S05E07.1080p.mkv
[NEEDS YOU] Captain Meridian: more than one folder fits: Captain Meridian (1963), Captain Meridian (2005)
[WOULD MOVE] Show -> Show
    2 releases
    Show.S01E01.mkv -> Show/Show.S01E01.mkv
    Show.S02.1080p.WEB-DL-GRP -> Show/Show.S02.1080p.WEB-DL-GRP
3 shows: 2 would move, 1 needs you (dry run: nothing was changed; add --execute to make the changes)
```

- A release is a folder, video or subtitle whose name has a season or episode tag: `S01`, `S01E02`, `1x02`, `Season 1`, or an anime ` - 05`. Other entries never move.
- Releases with the same title go into one folder. A show folder that is already there is used (`Ashfall (2014)`); otherwise a new folder gets the clean title, and the year when the releases give one.
- A release year picks between two show folders (`Captain Meridian (1963)` and `Captain Meridian (2005)`). With no year, or when the releases of one title give different years, the show needs you.
- If the target already holds an entry with the same name, the show needs you and nothing in it moves.

### Season folders

`plex-make-seasons` works on one show folder; `plex-make-all-seasons` works on each show folder in a library. Besides the shared flags, both take `--preserve-best`, `--library` and `--review` (below).

```sh
plex-make-seasons "/mnt/media/TV/Ashfall (2014)" --verbose
```

```text
[WOULD MOVE] Ashfall (2014): 4 files into Season 1-5 (1 subtitle)
    Ashfall.S01E01.mkv -> Season 1/Ashfall.S01E01.mkv
    Ashfall.S05E06.mkv -> Season 5/Ashfall.S05E06.mkv
    Ashfall.S05E07.mkv -> Season 5/Ashfall.S05E07.mkv
    Subs/Ashfall.S05E06/2_English.srt -> Season 5/Ashfall.S05E06.2_English.srt
```

- The season comes from the file name (`S05E06`, `5x06`); a video in a release folder (`Ashfall.S05.1080p/`) moves out of it too. A video with no season number stays, and `--verbose` lists it. A new folder is `Season 5`; a `Season 05` or `Specials` folder the show already has is used.
- Subtitles go with their episode: a subtitle named after it, one in a folder named after it (renamed so Plex finds it, as above), or one with its own season number.
- Samples stay where they are. A show folder with archives (`.rar`, `.r00`, `.zip`, `.7z`) and no video is `[ARCHIVES ONLY]`: extract them first.
- When two files would get the same name (two downloads of one episode, or a file already in the season folder):
  - A copy that is byte for byte the same as the other moves to `.plex_trash`, with its folders; the shortest path stays (`Show.S01E01.mkv`, not the `.1` re-download).
  - With `--preserve-best`, the copies are ranked by the `plex-reduce-duplicates` rules (and its settings for `--library`, `tv` by default); the best stays, and the others move to `.plex_trash`. It needs `ffprobe`.
  - Any other clash leaves the whole show folder as it is (needs you); nothing is written over. `--review` then asks whether to keep every copy (the others get `_1`, `_2`, like the old scripts) or the larger one.
- With `--execute`, a release folder the moves leave empty (`Ashfall.S05.1080p/`, with its empty `Subs/`) is removed. A folder with anything left in it, such as an `.nfo` or a sample, stays.

### Movie years

`plex-make-movie-years` sorts a movie library into year folders. It takes only the shared flags. Run `plex-correct-dirs` first, so each movie folder has its year.

```sh
plex-make-movie-years /mnt/media/Movies
```

```text
[OK] His Girl Friday: no year in the name; it stays
[WOULD MOVE] Metropolis (1927) Restored (2010) -> 2010/Metropolis (1927) Restored (2010)
[WOULD MOVE] Sintel (2010) -> 2010/Sintel (2010)
3 movies: 2 would move, 1 ok (dry run: nothing was changed; add --execute to make the changes)
```

- The year is the last `(YYYY)` or `[YYYY]` in the name. A folder with no year stays.
- Year folders that are already there are used and never listed. A run inside a year folder never makes `2010/2010/`.
- If `YYYY/<name>` already exists, or `YYYY` is a file or a movie folder, the movie needs you.

### Movie extras

`plex-make-movie-extras` puts each movie's extras where Plex looks for them, so Plex shows them as extras and not as another version of the movie. It takes only the shared flags, and uses `ffprobe` (part of FFmpeg) to compare lengths when it is installed.

```sh
plex-make-movie-extras /mnt/media/Movies --verbose
```

```text
[WOULD MOVE] Metropolis (1927): 3 extras -> Deleted Scenes, Featurettes, Trailers
    Metropolis (1927)/Special Features/Original Trailer.mkv -> Metropolis (1927)/Trailers/Original Trailer.mkv
    Metropolis (1927)/Special Features/Original Trailer.en.srt -> Metropolis (1927)/Trailers/Original Trailer.en.srt
    Metropolis (1927)/Special Features/Restoration Featurette.mkv -> Metropolis (1927)/Featurettes/Restoration Featurette.mkv
    Metropolis (1927)/Metropolis.1927.Deleted.Scene.mkv -> Metropolis (1927)/Deleted Scenes/Metropolis.1927.Deleted.Scene.mkv
[NEEDS YOU] Sintel (2010): Extras/Sintel Long Cut.mkv is 83% as long as the movie; it may be the movie or another cut
2 movies: 1 would move, 1 needs you (dry run: nothing was changed; add --execute to make the changes)
```

- It moves the videos in `Extras`, `Bonus`, `Special Features` and similar folders (and in a Plex folder spelled another way, such as `BehindTheScenes`), and loose videos whose names say trailer, teaser, deleted scene, behind the scenes, interview, featurette or short.
- The keywords after the movie's title pick the folder: `Trailers`, `Deleted Scenes`, `Behind The Scenes`, `Interviews`, `Featurettes`, `Shorts`, `Scenes`, or `Other` for a video from an extras folder with no keyword. A keyword in the movie's own title does not count.
- Each extra keeps its name (Plex shows it as the title) and takes its subtitles along. An extras folder left empty is removed.
- The movie (the longest video in the folder), its parts (`cd1`, `part2`) and editions, samples and other loose videos never move.
- The movie needs you, and nothing in it moves, when a candidate is at least half as long as the movie (it may be the movie itself or another cut), when its length can't be read, when the folder has no movie file, or when a target already exists.

### Duplicates

`plex-reduce-duplicates` finds copies of the same episode (the same season and episode in one show folder) or the same movie (the same edition in one movie folder). It keeps the best copy and moves the others, with their subtitles, to a trash folder. Nothing is deleted: look in the trash, then delete it yourself. It needs `ffprobe` (part of FFmpeg).

```sh
plex-reduce-duplicates /mnt/media/TV --verbose
```

```text
[WOULD MOVE] Copper Creek (2008): 2 duplicates -> .plex_trash
    Copper Creek (2008)/Season 1/Copper.Creek.S01E01.720p.WEB.mkv -> .plex_trash/Copper Creek (2008)/Season 1/Copper.Creek.S01E01.720p.WEB.mkv
    Copper Creek (2008)/Season 1/Copper.Creek.S01E02.1080p.mkv -> .plex_trash/Copper Creek (2008)/Season 1/Copper.Creek.S01E02.1080p.mkv
    left Copper Creek (2008)/Season 1/Copper.Creek.S01E01.1080p.BluRay.mkv: kept S01E01 1080p original; trash 720p original
    left Copper Creek (2008)/Season 1/Copper.Creek.S01E02.720p.mkv: kept S01E02 720p original; trash 1080p original
[WOULD MOVE] Gloam (2017): 1 duplicate -> .plex_trash
    Gloam (2017)/Season 1/Gloam.S01E01.1080p.German.mkv -> .plex_trash/Gloam (2017)/Season 1/Gloam.S01E01.1080p.German.mkv
    Gloam (2017)/Season 1/Gloam.S01E01.1080p.German.en.srt -> .plex_trash/Gloam (2017)/Season 1/Gloam.S01E01.1080p.German.en.srt
    left Gloam (2017)/Season 1/Gloam.S01E01.720p.English.mkv: kept S01E01 720p dub; trash 1080p original+subs
2 folders: 2 would move (dry run: nothing was changed; add --execute to make the changes)
```

The 1080p copy of S01E02 is lost because it is only 1 second long. The best copy:

1. Plays to the end: a copy shorter than 90% of the longest copy loses (`--min-length`, `0` turns this off).
2. Wins on the ranking steps, in the order `--rank-by` gives (default `language,resolution,censor,source`):
   - `language`: the best kind for your language order (below).
   - `resolution`: the highest resolution. `--rank-by resolution` puts it first: then Gloam keeps the 1080p German copy.
   - `censor`: only with `--censor ORDER`, such as `uncensored,untagged,censored` (from `UNCENSORED`, `Unc` or `Censored` in the name).
   - `source`: only with `--sources ORDER`, such as `bluray,web-dl,webrip,hdtv`; a source left out, or a name with no source, ranks after the listed ones.
3. Then has HDR, then HEVC or AV1, then is the bigger file. Copies that are still equal are the same to you: the shortest path stays (`Show.S01E01.mkv`, not `Show.S01E01.1.mkv`).

When the rules cannot tell (no `ffprobe`, a copy it cannot read, or an untagged audio language while another copy has a language that is not yours), the folder needs you. `--review` then asks which copy stays.

The censorship and source tags are read from the release tags after the title (from the episode, season, year or resolution tag on), so a show named "Web" or "Unc" is never read as a tag. With both orders set and censorship first:

```sh
plex-reduce-duplicates /mnt/media/Anime --library anime --censor uncensored,untagged,censored --sources bluray,web-dl,webrip,hdtv --rank-by censor --verbose
```

```text
[WOULD MOVE] Qwzx Show: 2 duplicates -> .plex_trash
    Qwzx Show/Season 1/Qwzx.Show.S01E01.1080p.WEB-DL.Censored.mkv -> .plex_trash/Qwzx Show/Season 1/Qwzx.Show.S01E01.1080p.WEB-DL.Censored.mkv
    Qwzx Show/Season 1/Qwzx.Show.S01E02.1080p.HDTV.mkv -> .plex_trash/Qwzx Show/Season 1/Qwzx.Show.S01E02.1080p.HDTV.mkv
    left Qwzx Show/Season 1/Qwzx.Show.S01E01.720p.BluRay.Uncensored.mkv: kept S01E01 720p original uncensored bluray; trash 1080p original censored web-dl
    left Qwzx Show/Season 1/Qwzx.Show.S01E02.1080p.BluRay.mkv: kept S01E02 1080p original untagged bluray; trash 1080p original untagged hdtv
1 folders: 1 would move (dry run: nothing was changed; add --execute to make the changes)
```

The kinds of copy, for your language (`--language`, default `en`):

| Kind | Meaning |
|---|---|
| `dub` | An audio track in your language. |
| `original+subs` | Another audio language, and a subtitle in your language (a track, or a sidecar file such as `.en.srt`). |
| `original+burned` | Another audio language, and the name says the subtitles are in the picture (`HardSub`, `HC`). |
| `original` | Any other copy. When no copy has audio in another language, every copy is `original` and the resolution decides. |

The default language order is `dub,original+subs,original` for `--library tv` and `movies`, and `original+subs,original+burned,dub` for `--library anime`. Set your own in the [Configuration](#configuration) file, or with `--prefer` for one run.

| Flag | Meaning |
|---|---|
| `--library tv\|anime\|movies` | The kind of library (default `tv`). It picks the language order, and how copies are found: by episode for `tv` and `anime`, by movie folder for `movies` (year folders are walked into). |
| `--prefer ORDER` | The language order for this run, best first, such as `original+subs,dub`. |
| `--rank-by ORDER` | The order of the ranking steps, from `language`, `resolution`, `censor`, `source`; steps left out follow in that order. A step whose order is off is an error. |
| `--censor ORDER` | Rank by the censorship tag, best first (default off). |
| `--sources ORDER` | Rank by the source, best first (default off). |
| `--min-length SHARE` | A copy shorter than this share of the longest copy loses first (default `0.9`; `0` turns it off). |
| `--language CODE` | Your language, such as `en` or `de`. |
| `--trash DIR` | Where the other copies go, with their folders (default `PATH/.plex_trash`). |
| `--only TEXT` | Only folders whose name holds TEXT (case and accents do not count). |
| `--workers N` | Files `ffprobe` reads at once, 1 to 64 (default 8). |
| `--no-cache` | Do not read or write the probe cache. |

These are never copies: samples, files in extras folders (`Extras`, `Featurettes`, `Trailers` and the like), parts of one movie (`cd1`, `part2`), and different editions (`{edition-...}`, `Extended`, `Director's Cut`). The folder needs you, and nothing in it moves, when `ffprobe` is not installed, when a copy can't be read, or when an audio language that must decide is not known.

### Flags

The first group is shared by every tool, with the same meaning. The rest belong to `plex-correct-tv-dirs` and `plex-correct-anime-dirs`.

| Flag | Meaning |
|---|---|
| `--execute` | Make the changes. Without it nothing is changed. |
| `-y`, `--yes` | With `--execute`: make the changes without asking. |
| `--report PATH` | Write every decision and its reasons as JSON. |
| `--no-color` | Plain output. Labels are colored only on a terminal, and never when `NO_COLOR` is set. |
| `--verbose` | Explain each decision. |
| `--debug` | Also log every request; keys are never shown. |
| `-v`, `-V`, `--version` | Print the version, such as `0.7.0`. |
| `--review` | With `--execute` at a terminal: for each folder that needs you and has choices, ask what to do (a number), or `s` to skip it. Your choice is made like any other change; for a show tool it is also saved as an override. Ctrl-D stops the questions. In `plex-correct-tv-dirs`, `plex-correct-anime-dirs`, `plex-make-seasons`, `plex-make-all-seasons` and `plex-reduce-duplicates`. |
| `--axi`, `--json`, `--min`, `--full`, `--fields LIST` | AXI output for agents: TOON, the same as JSON, only the changed paths, every row and full reasons, more row fields (see [Output and exit codes](#output-and-exit-codes)). |
| `--original-title` | Keep the folder's own title (`Tokaren (2024)`) instead of the database's (`Tōkaren (2024)`). This is the folder's title, not the show's title in its original language. |
| `--recheck-years` | Also check folders that already have a year; such a folder is renamed only on a clear result, and then also gets the database's title unless `--original-title` is given. |
| `--no-llm` | Never ask the LLM, even if one is set up. |
| `--no-cache` | Do not read or write the local cache. |
| `--clear-cache` | Empty the local cache before the run. |
| `--tvdb-key`, `--tvdb-pin`, `--tmdb-token` | Keys on the command line; the environment is better (shell history). |
| `--llm-url`, `--llm-model`, `--llm-key` | The LLM's server, model and key (optional). |
| `--set-override FOLDER NAME` | Always rename `FOLDER` to `NAME`, whatever the databases say. |
| `--get-override FOLDER`, `--delete-override FOLDER`, `--list-overrides` | Show, remove or list overrides. |

### Overrides

When the evidence can't decide a folder, or decides it wrongly, set its name by hand. An override wins over every database result, makes no network call, and also applies to a folder that already has a year. The override commands run alone; they need no path and no key. Folder names are matched without case.

`NAME` is a full folder name (`Captain Meridian (1963)`) or a title alone (`Star Hat Workshop`). A title alone is the only title searched, the new name uses it exactly, and the year comes from the evidence as usual; when the evidence can't give the year, the folder needs you. Either way, `NAME` must be a safe folder name (no `/ \ : * ? " < > |`).

```sh
plex-correct-tv-dirs --set-override "Captain Meridian" "Captain Meridian (1963)"
plex-correct-anime-dirs --set-override "Hoshi Boushi no Kobo" "Star Hat Workshop"
plex-correct-tv-dirs --list-overrides
plex-correct-tv-dirs --delete-override "Captain Meridian"
```

## Configuration

Settings are read from the command line, then the environment, then `./.env`, `~/.config/plex-library-tools/.env` and `~/.media-library-tools/.env`, in that order. One of the two show databases is enough; both give more evidence. A bad value for a `plex-reduce-duplicates` setting stops the run with exit code 2 and names the setting.

| Name | Default | Meaning |
|---|---|---|
| `TMDB_READ_ACCESS_TOKEN` | none | TMDB API read access token (sent as a Bearer header, never in a URL). |
| `TVDB_API_KEY` | none | TheTVDB API key. |
| `TVDB_PIN` | none | TheTVDB subscriber PIN, if your key needs one. |
| `PLT_LLM_URL` | none | OpenAI-compatible server for the LLM, for example `http://localhost:11434` (Ollama) or a LiteLLM proxy. |
| `PLT_LLM_MODEL` | none | Model name. The LLM is used only when both the URL and the model are set. |
| `PLT_LLM_API_KEY` | none | Key for the LLM server, if it needs one. |
| `PLT_LANGUAGE` | `en` | Your language, for `plex-reduce-duplicates`. |
| `PLT_REDUCE_TV` | `dub,original+subs,original` | The language order for `plex-reduce-duplicates --library tv`, best first. |
| `PLT_REDUCE_ANIME` | `original+subs,original+burned,dub` | The same for `--library anime`. |
| `PLT_REDUCE_MOVIES` | `dub,original+subs,original` | The same for `--library movies`. |
| `PLT_REDUCE_RANK_BY` | `language,resolution,censor,source` | The order of the ranking steps for `plex-reduce-duplicates`. |
| `PLT_REDUCE_CENSOR` | off | The censorship order, such as `uncensored,untagged,censored`. |
| `PLT_REDUCE_SOURCES` | off | The source order, such as `bluray,web-dl,webrip,hdtv`. |
| `PLT_REDUCE_MIN_LENGTH` | `0.9` | The share of the longest copy a copy must reach to play to the end; `0` turns the rule off. |
| `PLT_DIRS_RESOLUTION` | `yes` | `yes` keeps the resolution in the names `plex-correct-dirs` makes (`Movie Name (2020) [1080p]`); `no` leaves it out. |
| `PLT_WORKERS` | `8` | Files `ffprobe` reads at once in `plex-reduce-duplicates`. |
| `PLT_OUTPUT` | `auto` | `auto` (AXI output when stdout is not a terminal), `human` or `axi`. Set `human` for cron jobs and scripts that read the human lines. |
| `NO_COLOR` | unset | Any value turns colored labels off. |

The four ranking settings can also be set for one library: `PLT_REDUCE_ANIME_CENSOR` wins over `PLT_REDUCE_CENSOR` for `--library anime` (and `PLT_REDUCE_TV_...`, `PLT_REDUCE_MOVIES_...` the same way); the flag wins over both.

The cache is `~/.cache/plex-library-tools/cache.db`: searches are kept for 7 days, empty searches for 1 day, show details for 30 days, LLM title suggestions like searches, and what `ffprobe` read from a file for 90 days, as long as the file keeps its size and modification time.

Overrides are in `~/.config/plex-library-tools/overrides.json`, one section per tool. `--clear-cache` does not touch them. A file that can't be read stops the run with exit code 1 and is never written over.

## Output and exit codes

At a terminal, output is one line per folder (or per item for `plex-correct-dirs`, per show for `plex-make-shows`, per movie for `plex-make-movie-years` and `plex-make-movie-extras`), then a summary line. The labels are `[WOULD RENAME]` (or `[RENAMED]` with `--execute`), `[WOULD MOVE]` (or `[MOVED]`), `[OK]`, `[NEEDS YOU]` with the reason, `[ARCHIVES ONLY]`, and `[ERROR]`. `--report PATH` also writes every decision as JSON (`tool`, `version`, `path`, `dry_run`, and one entry per folder with its status, reason, candidates, ruled-out shows and moves). Every tool uses the same labels and the same report form.

For agents and pipes, every tool prints one [AXI](https://axi.md) result instead: compact [TOON](https://toonformat.dev) with `counts`, one row per folder (`folder`, `status`, `to`, `reason`; changes first, at most 50 unless `--full`) and `help` with the next commands to run. It is the default when stdout is not a terminal, and `--axi` turns it on at a terminal; `PLT_OUTPUT=human` keeps the human lines in a pipe or a cron job. `--json` gives the same result as JSON, and `--min` only the path of each folder that changes. Errors are results on stdout with a code, a message and a hint. AXI output never asks a question, so `--execute` needs `-y`. The schema is in [docs/axi.md](docs/axi.md).

```text
tool: plex-make-movie-years
version: 0.7.3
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
help[1]: Run `plex-make-movie-years /mnt/media/Movies --execute -y` to make 2 changes
```

| Code | Meaning |
|---|---|
| 0 | Done; nothing needs you. |
| 1 | An error: no key, a change that could not be made, an unreadable folder, or another run holds the lock. |
| 2 | Usage error: a bad path or flag, a bad setting, or `--execute` without `-y` when there is no terminal to ask (or in AXI output). |
| 3 | Done, but some folders need you (or hold only archives), on a run that names a folder or with `--execute`. A run with no folder named exits 0 and counts them. |

## Performance

TOON output is smaller than the same result as JSON. Measured with plex-library-tools 0.7.3 on a made-up library (no network, a stand-in `ffprobe` that answers from the file name) by [`benchmarks/axi_size.py`](benchmarks/axi_size.py); the full table, the date, the machine and the method are in [benchmarks/RESULTS.md](benchmarks/RESULTS.md). The byte counts are the same on every machine, and a test checks the committed ones against a fresh run.

- TOON (`--axi`) against JSON (`--json`), every row: 38.1% fewer bytes over all eight measured commands, from 15.4% (the home view) to 46.5% (`plex-make-shows`).
- One run on that library, Python start-up included, took under 0.1 seconds for each command on the machine in the table, except `plex-make-movie-extras`, which reads all 200 videos with `ffprobe` (about 1.4 seconds with the stand-in; a real `ffprobe` on a network share is slower).
- `--version` from a `.pyz` answers before the tool's code loads.

The show tools (`plex-correct-tv-dirs`, `plex-correct-anime-dirs`) are not in the benchmark: their time and output are the database lookups, which need the network (and are cached for 7 days).

## How it works

This is how `plex-correct-tv-dirs` and `plex-correct-anime-dirs` decide a folder.

1. The folder name gives a title, a year if it has one, and tags (`6 Streets (2017) [QxSubs]` gives `6 Streets`, 2017). A title in brackets is searched as a second title (`New Rustlers (Laço Novo)`).
2. The files give season and episode numbers, episode counts per season, years in release names (`Tokaren.2024.S01E01`) and episode titles.
3. TVDB and TMDB are searched (and AniList by the anime tool); the closest titles get details. Results are paired only by the IDs the databases give each other, never by title.
4. Shows the evidence rules out are removed, each with its reason: no year, a title too different, more seasons on disk than the show has, too many episodes in a season, or a different year in the release names.
5. The rest are scored: title, exact title, release year, last season (from season 2 on), season counts, full seasons (a season on disk that holds every episode the database lists, +5 each, at most +10), episode titles, audio language (read with `ffprobe` when it is installed), and being in both databases. The folder's own year counts only with `--recheck-years`.
6. A show is accepted only with at least 60 points (50 for anime) and, if another name fits too, a lead of 15 with evidence beyond the title.
7. On a tie where the best show has at least the passing score, if an LLM is set up, the shows within 15 points of the best (up to 5) and the folder's facts go to the LLM. It is asked twice, with the list reversed; its pick counts only if both answers name the same listed show with high confidence. Otherwise the folder needs you.
8. If the folder would still need you, no show found has the folder's title, and no database failed, the LLM may suggest up to three other titles (an English title, a romanization, a spelling fix). The folder is then decided again with those titles searched too, and a show found that way also needs evidence beyond its name and year.

When TVDB and TMDB give different years, TMDB's is used, as Plex shows it; the other year is in the reason. After a network failure the LLM is not asked again in that run.

## Limits

- Files and folders are moved, but episode files are never renamed (only a subtitle taken out of a `Subs/<episode>/` folder gets the episode's name). Nothing is deleted or written over.
- `plex-reduce-duplicates` guesses a show's original language from its copies: when no copy has audio in another language (untagged audio included), it can't tell a dub from the original, so the resolution decides.
- `plex-reduce-duplicates` shows only the first problem of a folder that needs you, and one undecided episode keeps the whole show folder as it is.
- `plex-make-shows` groups by the title in the name: `Kougeki no Kyoshin` and `Siege of Colossi` (one show's romaji and English titles) stay two shows.
- AniList entries are never paired with TMDB or TVDB (AniList has no IDs for them); the same name and year from both count as one name.
- A folder with no media files can only match on its title, which is rarely enough.
- Episode counts can differ between aired and DVD order; up to 2 extra episodes per season are allowed.
- Daily shows with year seasons (`S2017E01`) are not read yet.
- `plex-correct-dirs` leaves packed scene names (`grp-qwzxshow-0102-1080-web`) and broken brackets as they are.
- An LLM tie-break adds about 30 to 70 seconds per tied folder with a local thinking model (two questions).
- `plex-make-movie-extras` knows English keywords only (trailer, interview, deleted scene...); other extras in an extras folder go to `Other`, and loose ones stay.
- How AXI output meets each of the ten AXI principles is in [docs/axi-audit.md](docs/axi-audit.md).

## Documentation

- [AXI output](docs/axi.md): the result schema, statuses, errors and exit codes for agents.
- [AXI audit](docs/axi-audit.md): how the tools meet each of the ten AXI principles.

## Development

```sh
uv sync                                 # the tools and the dev tools (pytest, pytest-cov, ruff) in .venv
uv run ruff check .
uv run pytest --cov
uv run python scripts/build_zipapp.py   # writes one .pyz per tool into dist/
```

Tests never use the network; the show databases are faked with made-up shows that copy real-world cases (remakes, renamed shows, native-script titles). CI runs the same commands with `uv sync --locked`.

To try the show tools on real databases without your own library, build the sample library: TV shows from the 1950s and 1960s and their remakes, made-up shows, empty files, and the right answer for each folder (`samples/library.txt`).

```sh
uv run python scripts/sample_library.py build /tmp/plt-sample
plex-correct-tv-dirs /tmp/plt-sample/TV --report tv.json
uv run python scripts/sample_library.py check tv.json     # lists each folder that differs
```

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
