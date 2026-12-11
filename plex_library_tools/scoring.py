"""Choose the show a folder holds, from evidence, or say that it can't be told.

The steps: search every source for the folder's title, add details to the closest
titles, merge results that are the same show (by database ID, never by title),
remove shows the evidence rules out, score the rest, and accept the best one only
when it wins clearly and for a reason other than its title.
"""

from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .evidence.episodes import is_media_file, scan_episodes
from .evidence.media import language_code
from .evidence.folder import parse_folder_name
from .evidence.text import fold, is_latin, script_of, squash
from .models import Candidate, Decision, EpisodeEvidence, FolderName, MediaEvidence

MIN_TITLE = 0.60  # below this title similarity a show is removed
DETAILS_PER_SOURCE = 6  # shows per source that get details (the closest titles)
ACCEPT = 60.0  # the best show needs at least this score...
# Anime: AniList gives no season list, so an exact title with no rival within MARGIN may decide.
ANIME_ACCEPT = 50.0
MARGIN = 15.0  # ...and must lead the next name by this much
LLM_CANDIDATES = 5  # the LLM sees at most this many shows
EPISODE_SLACK = 2  # episodes on disk may exceed the database count by this much (orderings differ)
TITLE_ONLY = {"title", "exact title", "in both databases"}  # evidence that never decides on its own
YEAR_ONLY = {"folder year", "folder year off by 1"}
COUNTRY_TAG_RE = re.compile(r"\(([A-Z]{2,3})\)$")  # a country code that ends a folder title


@dataclass
class Options:
    original_title: bool = False  # keep the folder's own title instead of the database's
    recheck_years: bool = False  # also check folders that already have a year
    accept: float = ACCEPT  # the score the best show needs (ANIME_ACCEPT for anime)


@dataclass
class Show:
    """One show, possibly found in both TVDB and TMDB. An AniList entry always stands alone."""

    tvdb: Optional[Candidate] = None
    tmdb: Optional[Candidate] = None
    anilist: Optional[Candidate] = None
    year_note: str = ""
    score: float = 0.0
    trace: List[Tuple[str, float]] = field(default_factory=list)

    @property
    def parts(self) -> List[Candidate]:
        return [c for c in (self.tvdb, self.tmdb, self.anilist) if c is not None]

    @property
    def key(self) -> str:
        return "+".join(c.key for c in self.parts)

    @property
    def name(self) -> str:
        """TMDB's name (English, as Plex shows it), else TVDB's (its English translation), else AniList's.

        TMDB gives the native name when it has no English one, so a name in Latin
        letters from any database comes first.
        """
        names = [c.name for c in (self.tmdb, self.tvdb, self.anilist) if c is not None and c.name]
        return next((n for n in names if is_latin(n)), names[0] if names else "")

    @property
    def year(self) -> Optional[int]:
        """TMDB's year when it has one (where they differ, Plex shows TMDB's), else TVDB's, else AniList's."""
        return next((c.year for c in (self.tmdb, self.tvdb, self.anilist) if c is not None and c.year), None)

    @property
    def years(self) -> set:
        """Every year the databases give this show (they can differ by a premiere)."""
        return {c.year for c in self.parts if c.year}

    @property
    def language(self) -> Optional[str]:
        """The original language as a two-letter code, from the first database that gives one."""
        for c in self.parts:
            code = language_code(c.original_language)
            if code:
                return code
        return None

    @property
    def names(self) -> List[str]:
        names = []
        for c in self.parts:
            for n in (c.name, *c.aliases):
                if n and n not in names:
                    names.append(n)
        return names

    @property
    def season_counts(self) -> Dict[int, int]:
        """The larger count per season from each database that read its list to the end.

        One database often lags the other by a new season; the show must not be
        ruled out because of the slower one.
        """
        merged: Dict[int, int] = {}
        for c in self.parts:
            if c.detailed:
                for season, n in c.season_counts.items():
                    merged[season] = max(n, merged.get(season, 0))
        return dict(sorted(merged.items()))

    @property
    def episode_titles(self) -> Dict[Tuple[int, int], str]:
        for c in self.parts:
            if c.detailed and c.episode_titles:
                return c.episode_titles
        return {}

    def row(self, reason: str = "") -> dict:
        row = {"key": self.key, "name": self.name, "year": self.year, "score": round(self.score, 1),
               "trace": [f"{label} +{points:g}" for label, points in self.trace]}
        if self.year_note:
            row["note"] = self.year_note
        if reason:
            row["reason"] = reason
        return row


def merge(tvdb: Sequence[Candidate], tmdb: Sequence[Candidate], anilist: Sequence[Candidate] = ()) -> List[Show]:
    """Pair TVDB and TMDB results that name each other's IDs; titles are never used to pair.

    AniList has no TVDB or TMDB ID, so its entries are never paired.
    """
    shows = [Show(tvdb=c) for c in tvdb]
    by_tvdb_id = {s.tvdb.id: s for s in shows}
    for c in tmdb:
        match = by_tvdb_id.get(c.external_ids.get("tvdb", ""))
        if match is None:
            match = next((s for s in shows if s.tmdb is None and s.tvdb.external_ids.get("tmdb") == c.id), None)
        if match is not None and match.tmdb is None:
            match.tmdb = c
            if match.tvdb.year and c.year and match.tvdb.year != c.year:
                match.year_note = f"TVDB says {match.tvdb.year}"
        else:
            shows.append(Show(tmdb=c))
    shows.extend(Show(anilist=c) for c in anilist)
    return shows


def titles_of(folder: FolderName) -> Tuple[str, ...]:
    return folder.search_titles or ((folder.title,) if folder.title else ())


def title_similarity(titles, names: Sequence[str]) -> float:
    """The best match between any of the folder's titles and any of the show's names."""
    if isinstance(titles, str):
        titles = (titles,)
    return max(
        (difflib.SequenceMatcher(None, fold(t), fold(n)).ratio() for t in titles if t for n in names if n),
        default=0.0,
    )


def exact_title(titles, names: Sequence[str]) -> bool:
    return any(squash(t) == squash(n) for t in titles for n in names if t and n)


def main_release_year(episodes: EpisodeEvidence) -> Optional[int]:
    """The year most release names carry, only if more than half of them agree (a tie is no evidence)."""
    if not episodes.release_years:
        return None
    year, hits = max(episodes.release_years.items(), key=lambda kv: kv[1])
    return year if hits * 2 > sum(episodes.release_years.values()) else None


def removal_reason(show: Show, titles, episodes: EpisodeEvidence) -> Optional[str]:
    if not show.years:
        return "no year in the database"
    similarity = title_similarity(titles, show.names)
    if similarity < MIN_TITLE:
        return f"title too different ({similarity:.2f})"
    db = {s: n for s, n in show.season_counts.items() if s > 0}
    if db and episodes.max_season is not None:
        last = max(db)
        if episodes.max_season > last:
            plural = "season" if last == 1 else "seasons"
            return f"{episodes.max_season} seasons on disk, the show has {last} {plural}"
        for season, on_disk in episodes.counts.items():
            if season > 0 and season in db and on_disk > db[season] + EPISODE_SLACK:
                return f"{on_disk} episodes in season {season} on disk, the show has {db[season]}"
    return None


def score(show: Show, folder: FolderName, episodes: EpisodeEvidence, media: Optional[MediaEvidence] = None,
          titles: Sequence[str] = ()) -> None:
    trace = []
    titles = titles or titles_of(folder)
    similarity = title_similarity(titles, show.names)
    trace.append(("title", round(40 * similarity, 1)))
    if exact_title(titles, show.names):
        trace.append(("exact title", 10))
    if folder.year and show.years:
        if folder.year in show.years:
            trace.append(("folder year", 15))
        elif any(abs(folder.year - y) == 1 for y in show.years):
            trace.append(("folder year off by 1", 5))
    release = main_release_year(episodes)
    if release and release in show.years:
        trace.append(("release year", 20))
    db = {s: n for s, n in show.season_counts.items() if s > 0}
    if db and episodes.max_season is not None:
        if episodes.max_season >= 2 and episodes.max_season == max(db):
            # Season 1 alone would "match" every one-season show, so it does not count.
            trace.append(("last season", 10))
        trace.append(("season counts fit", 5))
        # A season on disk with exactly the database's episodes, 1 to n. A missing episode means no points.
        full = [s for s, numbers in episodes.numbers.items() if s > 0 and s in db and numbers == set(range(1, db[s] + 1))]
        if full:
            trace.append(("full seasons", min(10, 5 * len(full))))
    on_disk = episodes.episode_titles
    db_titles = show.episode_titles
    if on_disk and db_titles:
        hits = sum(
            1 for key, names in on_disk.items()
            if key in db_titles and any(squash(n) == squash(db_titles[key]) for n in names)
        )
        if hits:
            trace.append(("episode titles", round(15 * hits / len(on_disk), 1)))
    if media and media.audio_languages and show.language:
        top = max(media.audio_languages.values())
        leaders = [code for code, n in media.audio_languages.items() if n == top]
        if leaders == [show.language]:  # a tie between languages is no evidence
            trace.append(("audio language", 5))
    if show.anilist and show.anilist.episodes and episodes.max_season in (None, 1):
        # One AniList entry is one season: its count matches a folder that holds just that season.
        # An episode named both ways ("S01E01" and "- 01") is one episode.
        on_disk = episodes.numbers.get(1, frozenset()) | episodes.unseasoned_numbers
        if on_disk == set(range(1, show.anilist.episodes + 1)):
            trace.append(("episode count", 5))
    if show.tvdb and show.tmdb:
        trace.append(("in both databases", 5))
    show.trace = trace
    show.score = sum(points for _, points in trace)


SAFE_RE = re.compile(r'[\\*?"<>|]')


def safe_title(title: str) -> str:
    """A title that is safe in a folder name on every file system."""
    name = title.replace(":", " - ").replace("/", "-")
    name = SAFE_RE.sub("", name)
    return " ".join(name.split())  # a dot before " (Year)" is safe, so "S.T.R.I.K.E." keeps it


def review_choices(ranked: List[Tuple[str, "Show"]], folder: str) -> Optional[dict]:
    """What --review offers a folder that needs you: the best shows still in the running, by the name each gives."""
    options = [{"label": f"{name} (score {show.score:g})", "proposed": name, "moves": []}
               for name, show in ranked[:LLM_CANDIDATES] if name != folder]
    if not options:
        return None
    return {"status": "rename", "moves": [], "questions": [{"question": "Which show is this folder?", "options": options}]}


def target_name(title: str, year: int) -> str:
    """A folder name that is safe on every file system: `Title (Year)`."""
    return f"{safe_title(title)} ({year})"


def _search(sources, titles: Sequence[str], errors: List[str]) -> Dict[str, List[Candidate]]:
    found: Dict[str, List[Candidate]] = {}
    for source in sources:
        try:
            results: Dict[str, Candidate] = {}
            for title in titles:
                for c in source.search(title):
                    results.setdefault(c.id, c)
            ranked = sorted(results.values(), key=lambda c: -title_similarity(titles, (c.name, *c.aliases)))
            detailed = []
            for i, c in enumerate(ranked):
                detailed.append(source.details(c) if i < DETAILS_PER_SOURCE else c)
            found[source.name] = detailed
        except Exception as err:  # one source failing must not stop the other
            errors.append(f"{source.name}: {err}")
    return found


def resolve(path: Path, sources, options: Options, llm=None, probe=None, title: Optional[str] = None) -> Decision:
    """Decide one folder. `llm` breaks ties and suggests titles (optional); `probe` reads media evidence (optional).

    `title` is a title you set as an override: it is the only title searched, and
    the new name uses it exactly; the year still comes from the evidence.

    When the folder needs you and no show found has the folder's title (no source
    failed), the LLM may suggest other titles; the folder is then decided again
    with those titles searched too.
    """
    seen: Dict[str, Any] = {}
    decision = _decide(Path(path), sources, options, llm, probe, title, (), seen)
    if decision.status != "needs_you" or llm is None or title or seen.get("errors") or seen.get("exact") or not seen.get("titles"):
        return decision
    suggestion = llm.suggest_titles(llm_facts(Path(path), seen["folder"], seen["episodes"], None), seen["titles"])
    if not suggestion.titles:
        decision.reason += f"; {suggestion.reason}"
        return decision
    return _decide(Path(path), sources, options, llm, probe, title, suggestion.titles, {})


def _decide(path: Path, sources, options: Options, llm, probe, title: Optional[str], suggested: Sequence[str],
            seen: Dict[str, Any]) -> Decision:
    """One pass over a folder. `suggested` are titles from the LLM to search too; `seen` gets what the search found."""
    folder = parse_folder_name(path.name)
    decision = Decision(folder=path.name, path=str(path), status="needs_you", reason="")
    if folder.year and not options.recheck_years:
        if title:
            decision.decided_by, decision.reason = "override", "title from your override, year from the folder"
            decision.status, decision.proposed = "rename", target_name(title, folder.year)
            if decision.proposed == path.name:
                decision.status, decision.proposed = "ok", None
            return decision
        decision.status, decision.reason, decision.decided_by = "ok", "the folder already has a year", "folder"
        return decision
    if not (title or folder.title):
        decision.reason = "no title in the folder name"
        return decision

    query = title or folder.title  # the title that is searched: yours, or the folder's
    episodes = scan_episodes(path, f"{folder.title} {title or ''}")  # numbers in either title are not release years
    titles = (title,) if title else titles_of(folder)
    seen.update(folder=folder, episodes=episodes, titles=titles)
    if suggested:  # titles from the LLM: only searched; the evidence decides
        decision.suggested = list(suggested)
        titles = (*titles, *suggested)
    errors: List[str] = []
    found = _search(sources, titles, errors)
    shows = merge(found.get("tvdb", []), found.get("tmdb", []), found.get("anilist", []))
    seen.update(errors=errors, exact=any(exact_title(titles, s.names) for s in shows))
    via = "searched " + ", ".join(f'"{t}"' for t in decision.suggested) + " (suggested by the LLM)"

    alive = []
    for show in shows:
        reason = removal_reason(show, titles, episodes)
        if reason:
            decision.removed.append(show.row(reason))
        else:
            alive.append(show)

    def rule_out(keep, reason: str) -> List[Show]:
        kept = []
        for show in alive:
            if keep(show):
                kept.append(show)
            else:
                decision.removed.append(show.row(reason))
        return kept

    release = main_release_year(episodes)
    if release and any(release in s.years for s in alive):
        alive = rule_out(lambda s: release in s.years, f"release names say {release}")

    if script_of(query) == "cjk":
        # Ideographs only: the title must match a name exactly, and a year alone never decides.
        alive = rule_out(lambda s: exact_title(titles, s.names), "ideograph title without an exact name match")

    media = probe(path) if (probe and alive) else None
    for show in alive:
        score(show, folder, episodes, media, titles)
    alive.sort(key=lambda s: (-s.score, s.key))
    decision.candidates = [s.row() for s in alive]

    if not alive:
        decision.reason = "no show fits the evidence" + (f" (errors: {'; '.join(errors)})" if errors else "")
        if decision.suggested:
            decision.reason += f"; {via}"
        if not shows and not errors:
            decision.reason = "no show found for this title"
            if decision.suggested:
                decision.reason += "; the LLM suggested " + ", ".join(f'"{t}"' for t in decision.suggested) + ": no show found either"
        return decision

    def name_for(show: Show) -> str:
        if title:  # your title, exactly
            year = folder.year if folder.year in show.years else show.year
            return target_name(title, year)
        title_ = folder.title if (options.original_title and not folder.release_style) else show.name
        country = COUNTRY_TAG_RE.search(folder.title)
        if country and not COUNTRY_TAG_RE.search(title_):
            title_ = f"{title_} ({country.group(1)})"  # "Cubicle Fernwick (US)": the tag tells two shows apart
        # A folder year that one of the databases gives is kept ("Captain Meridian (2023)").
        year = folder.year if folder.year in show.years else show.year
        return target_name(title_, year)

    # Shows that would give the same folder name (ignoring case and punctuation) do not compete.
    best_by_name: Dict[str, Tuple[str, Show]] = {}
    for show in alive:
        best_by_name.setdefault(squash(name_for(show)), (name_for(show), show))
    ranked = list(best_by_name.values())
    best_name, best = ranked[0]
    runner = ranked[1][1] if len(ranked) > 1 else None
    margin = best.score - runner.score if runner else None
    decision.score, decision.margin = best.score, margin

    deciding = {label for label, _ in best.trace} - TITLE_ONLY
    if runner is not None:
        runner_labels = {label for label, _ in runner.trace}
        deciding -= runner_labels
        if "exact title" in {label for label, _ in best.trace} and "exact title" not in runner_labels:
            deciding.add("exact title")  # the rival has another title: it is a near match, not a remake
    clear = best.score >= options.accept and (runner is None or (margin >= MARGIN and deciding))
    # An ideograph title, or a show found only through an LLM suggestion, needs evidence beyond its name and year.
    extra_rule = "a show found only through an LLM suggestion" if decision.suggested else (
        "a title in Chinese characters only" if script_of(query) == "cjk" else None)
    lacks_extra = clear and extra_rule is not None and not ({label for label, _ in best.trace} - TITLE_ONLY - YEAR_ONLY)
    clear = clear and not lacks_extra
    decided_by, why = "evidence", ", ".join(label for label, _ in best.trace)
    if decision.suggested:
        why += f"; {via}"
    if not clear:
        decision.choices = review_choices(ranked, decision.folder)
        if lacks_extra:
            decision.reason = f"{best.name} ({best.year}) fits, but {extra_rule} needs evidence beyond its name and year"
        elif runner is not None:
            decision.reason = f"{best.name} ({best.year}) and {runner.name} ({runner.year}) both fit (scores {best.score:g} and {runner.score:g})"
        else:
            decision.reason = f"only {best.name} ({best.year}) fits, but the evidence is weak (score {best.score:g} of {options.accept:g})"
        if errors:
            decision.reason += f" (errors: {'; '.join(errors)})"
        if decision.suggested and not lacks_extra:
            decision.reason += f"; {via}"
        if runner is None or llm is None or lacks_extra:  # a clear lead with thin evidence: no tie to break
            return decision
        if best.score < options.accept:  # the LLM only chooses between shows the evidence already accepts
            return decision
        # A tie: the LLM may pick one of the shows within the margin of the best, and only one of those.
        listed = [show for _, show in ranked if best.score - show.score < MARGIN][:LLM_CANDIDATES]
        verdict = llm.tie_break(llm_facts(path, folder, episodes, media), [llm_candidate(s) for s in listed])
        chosen = next((s for s in listed if s.key == verdict.key), None)
        if chosen is None:
            decision.reason += f"; {verdict.reason}"
            return decision
        if extra_rule and not ({label for label, _ in chosen.trace} - TITLE_ONLY - YEAR_ONLY):
            decision.reason += f"; the LLM picked one, but {extra_rule} needs evidence beyond its name and year"
            return decision
        best, best_name = chosen, name_for(chosen)
        decision.choices = None
        decided_by, why = "llm", f"LLM: {verdict.reason}" + (f"; {via}" if decision.suggested else "")

    decision.chosen, decision.decided_by = best.key, decided_by
    if title:
        why = f"title from your override; {why}"
        same_name = best_name == path.name  # your title is used exactly: a case or accent change still renames
    else:
        same_name = fold(best_name) == fold(path.name)  # only case or accents differ: nothing to do
    if same_name:
        decision.status, decision.reason = "ok", f"matches {best.name} ({best.year})"
    else:
        decision.status, decision.proposed = "rename", best_name
        decision.reason = f"{best.name} ({best.year}): {why}"
        if best.year_note:
            decision.reason += f" ({best.year_note})"
    return decision


def llm_facts(path: Path, folder: FolderName, episodes: EpisodeEvidence, media: Optional[MediaEvidence]) -> dict:
    """What the folder holds, for the LLM: names, numbers and languages, no paths above the folder."""
    files: List[str] = []
    for dirpath, dirnames, filenames in os.walk(path):  # stops after 20 files, however large the folder
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if not name.startswith(".") and is_media_file(Path(name)):
                files.append(str((Path(dirpath) / name).relative_to(path)))
        if len(files) >= 20:
            break
    files = files[:20]
    facts = {
        "folder": path.name,
        "titles": list(titles_of(folder)),
        "folder_year": folder.year,
        "files": files,
        "seasons_on_disk": {str(s): n for s, n in episodes.counts.items()},
        "release_years": {str(y): n for y, n in episodes.release_years.items()},
        "episode_titles": [f"S{s:02d}E{e:02d}: {' / '.join(t)}" for (s, e), t in list(episodes.episode_titles.items())[:10]],
    }
    if media and media.audio_languages:
        facts["audio_languages"] = media.audio_languages
    return facts


def llm_candidate(show: Show) -> dict:
    other_years = sorted(show.years - {show.year})
    return {
        "key": show.key,
        "name": show.name,
        "year": show.year,
        **({"other_years": other_years} if other_years else {}),
        "other_names": show.names[1:6],
        "original_language": show.language,
        "seasons": {str(s): n for s, n in show.season_counts.items()},
        "overview": next((c.overview for c in show.parts if c.overview), "")[:300],
        "evidence": [f"{label} +{points:g}" for label, points in show.trace],
    }
