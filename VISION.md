# Vision

## Purpose

`plex-library-tools` is a growing collection of command-line tools that make Plex library folder maintenance simple. It starts with TV and anime show folders, named the way Plex matches best: `Title (Year)`. Plex picks the wrong show when two shows share a name (a remake, a reboot, an anime with several English titles), and the year in the folder name is what tells them apart. More tools follow, one at a time, each to the same standard.

The tools never guess. They gather every piece of evidence a folder holds (its name, the season and episode numbers of its files, years in release names, episode titles, audio language) and compare it with real candidates from show databases (TVDB, TMDB, AniList). A folder is renamed only when the evidence picks one show clearly. An optional LLM can break a tie between real candidates, and it must name one of them; if it can't, the folder is listed for you and left as it is. A wrong year is worse than no change.

The tools are free software under the MIT license (see [LICENSE](LICENSE)). They are never for sale.

## Audience

- People who run Plex (or Emby or Jellyfin, which use the same folder names) with a large TV or anime library.
- People who want a dry-run report they can read before anything is renamed.
- People who run the tools from cron on a NAS or a small server, with nothing but Python installed.

## Out of scope

- **Changes without a dry run.** Every tool shows what it would change first and changes nothing without `--execute`.
- **Talking to Plex.** The tools work on the file system; Plex picks up the new names on its next scan.
- **Guessing.** No rename from a single weak signal, popularity or a model's opinion alone.
