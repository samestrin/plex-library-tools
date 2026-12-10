import pytest

from plex_library_tools.models import Candidate
from plex_library_tools.scoring import ANIME_ACCEPT, Options, merge, resolve, target_name
from tests.shows import TMDB_SHOWS, TVDB_SHOWS, FakeSource, sources


def run(make_show, name, files=(), **options):
    return resolve(make_show(name, files), sources(), Options(**options))


# Acceptance criteria 1 to 4, as a table of real shows that share a name.
@pytest.mark.parametrize(
    "folder,files,options,status,proposed",
    [
        ("Starhold Keldar", ["Season 4/Starhold Keldar - S04E01.mkv"], {}, "rename", "Starhold Keldar (2004)"),
        ("Starhold Keldar", ["Season 1/Starhold Keldar - S01E01.mkv"], {}, "needs_you", None),
        ("Starhold Keldar (1978)", ["Season 1/S01E01.mkv"], {}, "ok", None),
        ("Tokaren", ["Tokaren.2024.S01E01.1080p.mkv", "Tokaren.2024.S01E02.1080p.mkv"], {}, "rename", "Tōkaren (2024)"),
        ("Tokaren", ["Tokaren.2024.S01E01.1080p.mkv"], {"original_title": True}, "rename", "Tokaren (2024)"),
        ("Tokaren (2024)", ["Tokaren.2024.S01E01.1080p.mkv"], {}, "ok", None),  # a folder with a year keeps its title
        ("Captain Meridian", ["Season 26/Captain Meridian - S26E01.mkv"], {}, "rename", "Captain Meridian (1963)"),
        ("Captain Meridian", ["Season 13/Captain Meridian - S13E01.mkv"], {}, "needs_you", None),
        ("1931 (2022)", ["Season 1/1931 - S01E01.mkv"], {}, "ok", None),
        ("1931 (2022)", ["Season 1/1931 - S01E01.mkv"], {"recheck_years": True}, "ok", None),
        ("Copper Creek", ["Season 5/Copper Creek - S05E16.mkv"], {}, "rename", "Copper Creek (2008)"),
    ],
)
def test_real_world_cases(make_show, folder, files, options, status, proposed):
    decision = run(make_show, folder, files, **options)
    assert (decision.status, decision.proposed) == (status, proposed), decision.reason


def test_a_folder_with_a_year_is_not_looked_up(make_show):
    srcs = sources()
    decision = resolve(make_show("Starhold Keldar (1978)", ["S01E01.mkv"]), srcs, Options())
    assert decision.status == "ok" and decision.decided_by == "folder"
    assert all(s.searches == [] for s in srcs)


def test_recheck_years_fixes_a_wrong_year_on_clear_evidence(make_show):
    decision = run(make_show, "Starhold Keldar (1978)", ["Season 4/S04E01.mkv"], recheck_years=True)
    assert (decision.status, decision.proposed) == ("rename", "Starhold Keldar (2004)")


def test_removed_candidates_have_reasons(make_show):
    # Acceptance criterion 5 (the report is written from these).
    decision = run(make_show, "Starhold Keldar", ["Season 4/S04E01.mkv"])
    removed = {r["key"]: r["reason"] for r in decision.removed}
    assert "4 seasons on disk" in removed["tvdb:90002+tmdb:9002"]
    assert "no year" in removed["tvdb:999001"]
    assert "1 season" in removed["tmdb:8888"]  # "Blood & Chrome" is close in title but has 1 season
    kept = decision.candidates[0]
    assert kept["key"] == "tvdb:90001+tmdb:9001" and kept["trace"]


def test_shows_are_merged_by_id_never_by_title():
    shows = merge(TVDB_SHOWS[:2], TMDB_SHOWS[:2] + [TMDB_SHOWS[3]])
    keys = sorted(s.key for s in shows)
    assert keys == ["tmdb:8888", "tvdb:90001+tmdb:9001", "tvdb:90002+tmdb:9002"]


def test_tmdb_year_wins_when_the_databases_disagree():
    # Plex follows TMDB where the two differ: a show that TVDB dates 2023 and TMDB dates 2024 shows as 2024.
    tvdb_off = TVDB_SHOWS[0].__class__(**{**TVDB_SHOWS[0].__dict__, "year": 2005})
    show = [s for s in merge([tvdb_off], [TMDB_SHOWS[0]]) if s.tvdb][0]
    assert show.year == 2004 and show.year_note == "TVDB says 2005"


def test_tvdb_year_is_used_when_tmdb_has_none():
    show = merge([TVDB_SHOWS[0]], [])[0]
    assert show.year == 2004


def test_no_candidates_means_needs_you(make_show):
    decision = run(make_show, "A Show Nobody Has Heard Of", ["S01E01.mkv"])
    assert decision.status == "needs_you" and "no show" in decision.reason


def test_a_unique_title_with_no_files_is_not_enough(make_show):
    decision = run(make_show, "Copper Creek")
    assert decision.status == "needs_you"  # one match, but nothing in the folder backs it up


def test_case_or_punctuation_only_changes_are_skipped(make_show):
    decision = run(make_show, "copper creek (2008)", ["S05E01.mkv"], recheck_years=True)
    assert decision.status == "ok"


def test_release_style_names_use_the_database_title(make_show):
    decision = run(make_show, "Starhold.Keldar.S04.1080p", ["Starhold.Keldar.S04E01.mkv"])
    assert decision.proposed == "Starhold Keldar (2004)"


def test_an_empty_title_needs_you(make_show):
    assert run(make_show, "[Group]", ["x.mkv"]).status == "needs_you"


def test_a_source_error_is_reported_not_raised(make_show):
    class Broken(FakeSource):
        def search(self, query):
            raise RuntimeError("server down")

    decision = resolve(make_show("Copper Creek", ["S05E16.mkv"]), [Broken("tvdb", []), FakeSource("tmdb", TMDB_SHOWS)], Options())
    assert decision.status == "needs_you" and "server down" in decision.reason


@pytest.mark.parametrize(
    "title,year,expected",
    [("Show", 2004, "Show (2004)"), ("Re:Lumen", 2016, "Re - Lumen (2016)"), ("XR/YT: Live", 1990, "XR-YT - Live (1990)"),
     ('What? "Why"', 2001, "What Why (2001)"), ("S.T.R.I.K.E.", 2017, "S.T.R.I.K.E. (2017)")],
)
def test_target_names_are_safe_folder_names(title, year, expected):
    assert target_name(title, year) == expected


def test_a_distant_title_is_removed_for_its_title(make_show):
    other = TVDB_SHOWS[0].__class__("tvdb", "5", "Keldar: The Unrelated Spinoff Saga Collection", 2010, (), "eng", detailed=True)

    class Loose(FakeSource):
        def search(self, query):
            return list(self.shows.values())

    decision = resolve(make_show("Starhold Keldar", ["S04E01.mkv"]), [Loose("tvdb", [other])], Options())
    assert "title" in decision.removed[0]["reason"]


def test_episode_titles_decide_between_two_shows(make_show):
    # Same title, same season count, no years: only the episode titles tell them apart.
    a = TVDB_SHOWS[0].__class__("tvdb", "1", "Cubicle Fernwick", 2001, (), "eng", season_counts={1: 6},
                                episode_titles={(1, 1): "Rightsize", (1, 2): "Job Shadow"}, detailed=True)
    b = TVDB_SHOWS[0].__class__("tvdb", "2", "Cubicle Fernwick", 2005, (), "eng", season_counts={1: 6},
                                episode_titles={(1, 1): "Pilot", (1, 2): "Inclusion Day"}, detailed=True)
    folder = make_show("Cubicle Fernwick", ["Season 1/Cubicle Fernwick - S01E01 - Pilot.mkv", "Season 1/Cubicle Fernwick - S01E02 - Inclusion Day.mkv"])
    decision = resolve(folder, [FakeSource("tvdb", [a, b])], Options())
    assert decision.proposed == "Cubicle Fernwick (2005)", decision.reason
    assert any("episode titles +15" in t for t in decision.candidates[0]["trace"])


def test_an_ideograph_title_needs_an_exact_name_and_more_than_a_year(make_show):
    exact = TVDB_SHOWS[0].__class__("tvdb", "1", "Ginkaze", 2006, ("銀風",), "jpn", season_counts={1: 49, 2: 50}, detailed=True)
    near = TVDB_SHOWS[0].__class__("tvdb", "2", "Ginkaze 2", 2010, ("銀風 2",), "jpn", season_counts={1: 51, 2: 10}, detailed=True)

    class Loose(FakeSource):
        def search(self, query):
            return list(self.shows.values())

    folder = make_show("銀風", ["Season 2/S02E10.mkv"])
    decision = resolve(folder, [Loose("tvdb", [exact, near])], Options())
    assert any("ideograph" in r["reason"] for r in decision.removed)
    assert decision.proposed == "Ginkaze (2006)"  # the database title by default
    kept = resolve(folder, [Loose("tvdb", [exact, near])], Options(original_title=True))
    assert kept.proposed == "銀風 (2006)"
    year_only = resolve(make_show("銀風 (2006)"), [Loose("tvdb", [exact])], Options(recheck_years=True))
    assert year_only.status == "needs_you"  # a year match alone never decides


def test_mixed_release_years_are_not_evidence(make_show):
    folder = make_show("Tokaren", ["Tokaren.2024.S01E01.mkv", "Tokaren.1980.S01E02.mkv", "Tokaren.1999.S01E03.mkv"])
    decision = resolve(folder, sources(), Options())
    assert decision.status == "needs_you"  # no year has a majority, and nothing else tells 1980 from 2024


def test_a_folder_year_off_by_one_still_counts_a_little(make_show):
    decision = resolve(make_show("Starhold Keldar (2003)", ["Season 4/S04E01.mkv"]), sources(), Options(recheck_years=True))
    assert decision.proposed == "Starhold Keldar (2004)"
    assert any("folder year off by 1" in t for t in decision.candidates[0]["trace"])


def test_an_alternate_title_is_searched_too(make_show):
    brek = TVDB_SHOWS[0].__class__("tvdb", "7", "Brek", 2017, (), "fre", season_counts={1: 6, 2: 6}, detailed=True)
    src = FakeSource("tvdb", [brek])
    folder = make_show("The Iron Oath (Brek)", ["Season 2/S02E01.mkv"])
    decision = resolve(folder, [src], Options())
    assert "Brek" in src.searches
    assert decision.proposed == "Brek (2017)", decision.reason  # the database title by default
    kept = resolve(folder, [FakeSource("tvdb", [brek])], Options(original_title=True))
    assert kept.proposed == "The Iron Oath (Brek) (2017)", kept.reason


def test_an_exact_title_beats_shows_with_other_titles(make_show):
    # As in the real library: found in both databases, with a near title as the runner-up.
    exact = TVDB_SHOWS[0].__class__("tvdb", "1", "Ostrander", 2018, (), "fre", season_counts={1: 6, 2: 8},
                                    external_ids={"tmdb": "10"}, detailed=True)
    exact_tmdb = TVDB_SHOWS[0].__class__("tmdb", "10", "Ostrander", 2018, (), "fr", season_counts={1: 6, 2: 8}, detailed=True)
    other = TVDB_SHOWS[0].__class__("tvdb", "2", "La Ley de Ostrander", 2022, (), "spa", season_counts={1: 20}, detailed=True)

    class Loose(FakeSource):
        def search(self, query):
            return list(self.shows.values())

    sources_ = [Loose("tvdb", [exact, other]), Loose("tmdb", [exact_tmdb])]
    decision = resolve(make_show("Ostrander", ["Season 1/Ostrander S01E01.mkv"]), sources_, Options())
    assert decision.proposed == "Ostrander (2018)", decision.reason


def test_last_season_needs_more_than_season_one(make_show):
    decision = run(make_show, "Starhold Keldar", ["Season 1/S01E01.mkv"])
    traces = [c["trace"] for c in decision.candidates]
    assert not any("last season +10" in t for trace in traces for t in trace)


def test_a_year_disagreement_is_shown_in_the_reason(make_show):
    tvdb_off = TVDB_SHOWS[0].__class__(**{**TVDB_SHOWS[0].__dict__, "year": 2005})
    srcs = [FakeSource("tvdb", [tvdb_off]), FakeSource("tmdb", [TMDB_SHOWS[0]])]
    decision = resolve(make_show("Starhold Keldar", ["Season 4/S04E01.mkv"]), srcs, Options())
    assert decision.proposed == "Starhold Keldar (2004)" and "TVDB says 2005" in decision.reason


def test_a_bare_year_in_the_name_is_not_the_same_as_a_bracketed_one(make_show):
    show = TVDB_SHOWS[0].__class__("tvdb", "1", "Copper Creek", 2008, ("Copper Creek 2008",), "eng",
                                   season_counts={1: 7, 5: 16}, detailed=True)

    class Loose(FakeSource):
        def search(self, query):
            return list(self.shows.values())

    decision = resolve(make_show("Copper Creek 2008", ["Season 5/S05E16.mkv"]), [Loose("tvdb", [show])], Options())
    assert (decision.status, decision.proposed) == ("rename", "Copper Creek (2008)"), decision.reason


def test_release_year_matches_either_database_year(make_show):
    tvdb_off = TVDB_SHOWS[0].__class__(**{**TVDB_SHOWS[0].__dict__, "year": 2005})
    srcs = [FakeSource("tvdb", [tvdb_off, TVDB_SHOWS[1]]), FakeSource("tmdb", TMDB_SHOWS[:2])]
    decision = resolve(make_show("Starhold Keldar", ["Starhold.Keldar.2005.S01E01.mkv"]), srcs, Options())
    assert decision.proposed == "Starhold Keldar (2004)", decision.reason  # 2005 is TVDB's year for it
    assert any("1978" in str(r["year"]) and "release names" in r["reason"] for r in decision.removed)


def test_a_folder_year_that_one_database_gives_is_kept(make_show):
    tvdb_2023 = TVDB_SHOWS[0].__class__("tvdb", "1", "Captain Meridian", 2023, (), "eng", season_counts={1: 8},
                                        external_ids={"tmdb": "2"}, detailed=True)
    tmdb_2024 = TVDB_SHOWS[0].__class__("tmdb", "2", "Captain Meridian", 2024, (), "en", season_counts={1: 8},
                                        external_ids={"tvdb": "1"}, detailed=True)
    srcs = [FakeSource("tvdb", [tvdb_2023]), FakeSource("tmdb", [tmdb_2024])]
    decision = resolve(make_show("Captain Meridian (2023)", ["Season 1/S01E01.mkv"]), srcs, Options(recheck_years=True))
    assert decision.status == "ok", decision.reason


def test_tied_release_years_are_not_evidence(make_show):
    folder = make_show("Tokaren", ["Tokaren.2024.S01E01.mkv", "Tokaren.1980.S01E02.mkv"])
    from plex_library_tools.scoring import main_release_year
    from plex_library_tools.evidence.episodes import scan_episodes

    assert main_release_year(scan_episodes(folder, "Tokaren")) is None
    assert resolve(folder, sources(), Options()).status == "needs_you"


def test_partial_episode_lists_do_not_score_episode_titles(make_show):
    partial = TVDB_SHOWS[0].__class__("tvdb", "2", "Cubicle Fernwick", 2005, (), "eng", season_counts={1: 6},
                                      episode_titles={(1, 1): "Pilot"}, detailed=False)
    from plex_library_tools.scoring import Show, score
    from plex_library_tools.evidence.episodes import scan_episodes
    from plex_library_tools.evidence.folder import parse_folder_name

    folder = make_show("Cubicle Fernwick", ["Season 1/Cubicle Fernwick - S01E01 - Pilot.mkv"])
    show = Show(tvdb=partial)
    score(show, parse_folder_name("Cubicle Fernwick"), scan_episodes(folder, "Cubicle Fernwick"))
    assert not any(label == "episode titles" for label, _ in show.trace)


def test_a_season_one_database_lacks_is_not_held_against_the_show(make_show):
    tvdb_lags = TVDB_SHOWS[0].__class__(**{**TVDB_SHOWS[0].__dict__, "season_counts": {1: 13, 2: 20, 3: 20}})
    tmdb_full = TVDB_SHOWS[0].__class__(**{**TMDB_SHOWS[0].__dict__})
    srcs = [FakeSource("tvdb", [tvdb_lags, TVDB_SHOWS[1]]), FakeSource("tmdb", [tmdb_full, TMDB_SHOWS[1]])]
    decision = resolve(make_show("Starhold Keldar", ["Season 4/S04E01.mkv"]), srcs, Options())
    assert decision.proposed == "Starhold Keldar (2004)", decision.reason


class FakeLLM:
    def __init__(self, key=None, reason="the 1963 show's season 13 aired in 1975"):
        self.key, self.reason, self.calls = key, reason, []

    def tie_break(self, facts, candidates):
        from plex_library_tools.llm import Verdict

        self.calls.append((facts, candidates))
        return Verdict(self.key, self.reason if self.key else "LLM: not sure")

    def suggest_titles(self, facts, searched):
        from plex_library_tools.llm import Suggestion

        return Suggestion([], "the LLM suggested no other title")


def test_the_llm_breaks_a_tie_between_listed_shows(make_show):
    llm = FakeLLM(key="tvdb:90011")
    decision = resolve(make_show("Captain Meridian", ["Season 13/Captain Meridian - S13E01.mkv"]), sources(), Options(), llm=llm)
    assert (decision.status, decision.proposed, decision.decided_by) == ("rename", "Captain Meridian (1963)", "llm")
    facts, candidates = llm.calls[0]
    assert {c["key"] for c in candidates} == {"tvdb:90011", "tvdb:90012"}
    assert facts["folder"] == "Captain Meridian" and facts["seasons_on_disk"] == {"13": 1}
    assert "1975" in decision.reason


def test_an_unsure_llm_leaves_the_folder_to_you(make_show):
    decision = resolve(make_show("Captain Meridian", ["Season 13/S13E01.mkv"]), sources(), Options(), llm=FakeLLM())
    assert decision.status == "needs_you" and "not sure" in decision.reason


def test_the_llm_is_not_asked_without_a_tie(make_show):
    # Criterion 4: a clear winner, no candidates, or a single weak show never reach the LLM.
    llm = FakeLLM(key="tvdb:90002")
    for name, files in (("Starhold Keldar", ["Season 4/S04E01.mkv"]), ("Nothing Like It", ["S01E01.mkv"]), ("Copper Creek", [])):
        resolve(make_show(name, files), sources(), Options(), llm=llm)
    assert llm.calls == []


def test_audio_language_counts_as_evidence(make_show):
    from plex_library_tools.models import MediaEvidence

    folder = make_show("Starhold Keldar", ["Season 4/S04E01.mkv"])
    decision = resolve(folder, sources(), Options(), probe=lambda path: MediaEvidence(audio_languages={"en": 2}))
    assert any("audio language +5" in t for t in decision.candidates[0]["trace"])


def test_only_shows_within_the_margin_reach_the_llm(make_show):
    llm = FakeLLM(key=None)
    near = TVDB_SHOWS[0].__class__("tvdb", "9", "Captain Meridian Confidential", 2006, (), "eng", season_counts={s: 13 for s in range(1, 14)}, detailed=True)
    srcs = [FakeSource("tvdb", TVDB_SHOWS + [near])]
    resolve(make_show("Captain Meridian", ["Season 13/S13E01.mkv"]), srcs, Options(), llm=llm)
    listed = {c["key"] for c in llm.calls[0][1]}
    assert listed == {"tvdb:90011", "tvdb:90012"}  # the far-behind "Confidential" is not in the tie


def test_an_llm_pick_for_an_ideograph_title_still_needs_more_than_a_year(make_show):
    a = TVDB_SHOWS[0].__class__("tvdb", "1", "Ginkaze", 2006, ("銀風",), "jpn", detailed=True)
    b = TVDB_SHOWS[0].__class__("tvdb", "2", "Ginkaze", 2017, ("銀風",), "jpn", detailed=True)

    class Loose(FakeSource):
        def search(self, query):
            return list(self.shows.values())

    decision = resolve(make_show("銀風 (2006)"), [Loose("tvdb", [a, b])], Options(recheck_years=True), llm=FakeLLM(key="tvdb:1"))
    assert decision.status == "needs_you"


def test_a_tied_audio_language_is_not_evidence(make_show):
    from plex_library_tools.models import MediaEvidence

    folder = make_show("Starhold Keldar", ["Season 4/S04E01.mkv"])
    decision = resolve(folder, sources(), Options(), probe=lambda path: MediaEvidence(audio_languages={"en": 1, "ja": 1}))
    assert not any("audio language" in t for t in decision.candidates[0]["trace"])


def test_llm_facts_stop_after_20_files(make_show, monkeypatch):
    from plex_library_tools import scoring

    folder = make_show("Captain Meridian", [f"Season 13/Captain Meridian - S13E{n:02d}.mkv" for n in range(1, 31)])
    seen = []
    real_walk = scoring.os.walk

    def walk(top):
        for entry in real_walk(top):
            seen.append(entry[0])
            yield entry

    monkeypatch.setattr(scoring.os, "walk", walk)
    from plex_library_tools.evidence.episodes import scan_episodes
    from plex_library_tools.evidence.folder import parse_folder_name

    facts = scoring.llm_facts(folder, parse_folder_name("Captain Meridian"), scan_episodes(folder, "Captain Meridian"), None)
    assert len(facts["files"]) == 20 and facts["files"][0] == "Season 13/Captain Meridian - S13E01.mkv"


def test_the_english_name_wins_over_a_foreign_one(make_show):
    # The database title is the default, so it must not swap an English name for another language.
    tvdb_show = TVDB_SHOWS[0].__class__("tvdb", "90031", "La caja de carton", 2017, ("Gilded Vault",), "spa",
                                        season_counts={1: 9, 2: 6}, external_ids={"tmdb": "9031"}, detailed=True)
    tmdb_show = TVDB_SHOWS[0].__class__("tmdb", "9031", "Gilded Vault", 2017, ("La caja de carton",), "es",
                                        season_counts={1: 9, 2: 6}, external_ids={"tvdb": "90031"}, detailed=True)
    srcs = [FakeSource("tvdb", [tvdb_show]), FakeSource("tmdb", [tmdb_show])]
    decision = resolve(make_show("Gilded Vault", ["Season 2/Gilded Vault - S02E01.mkv"]), srcs, Options())
    assert (decision.status, decision.proposed) == ("rename", "Gilded Vault (2017)"), decision.reason


@pytest.mark.parametrize("options,proposed", [({}, "Cubicle Fernwick (US) (2005)"), ({"original_title": True}, "Cubicle Fernwick (US) (2005)")])
def test_a_country_tag_in_the_folder_title_is_kept(make_show, options, proposed):
    us = TVDB_SHOWS[0].__class__("tmdb", "2316", "Cubicle Fernwick", 2005, ("Cubicle Fernwick (US)",), "en",
                                 season_counts={s: 20 for s in range(1, 10)}, detailed=True)
    uk = TVDB_SHOWS[0].__class__("tmdb", "2996", "Cubicle Fernwick", 2001, ("Cubicle Fernwick (UK)",), "en",
                                 season_counts={1: 6, 2: 6}, detailed=True)
    decision = resolve(make_show("Cubicle Fernwick (US)", ["Season 9/Cubicle Fernwick - S09E01.mkv"]), [FakeSource("tmdb", [us, uk])], Options(**options))
    assert (decision.status, decision.proposed) == ("rename", proposed), decision.reason


def test_a_country_tag_the_database_name_has_is_not_doubled(make_show):
    us = TVDB_SHOWS[0].__class__("tvdb", "73244", "Cubicle Fernwick (US)", 2005, (), "eng", season_counts={s: 20 for s in range(1, 10)}, detailed=True)
    decision = resolve(make_show("Cubicle Fernwick (US)", ["Season 9/S09E01.mkv"]), [FakeSource("tvdb", [us])], Options())
    assert decision.proposed == "Cubicle Fernwick (US) (2005)", decision.reason


def test_a_database_name_with_its_own_country_tag_gets_no_second_one(make_show):
    uk = TVDB_SHOWS[0].__class__("tvdb", "78107", "Cubicle Fernwick (UK)", 2001, ("Cubicle Fernwick (US)",), "eng",
                                 season_counts={1: 6, 2: 6}, detailed=True)
    decision = resolve(make_show("Cubicle Fernwick (US)", ["Season 2/S02E01.mkv"]), [FakeSource("tvdb", [uk])], Options())
    assert decision.proposed in (None, "Cubicle Fernwick (UK) (2001)"), decision.proposed


def test_a_latin_name_wins_when_tmdb_only_has_the_native_one(make_show):
    # TMDB falls back to the native name when it has no English one; TVDB's English name is used then.
    tvdb_show = TVDB_SHOWS[0].__class__("tvdb", "1", "Realm of Glimmerwick", 2019, ("灯の王国",), "jpn",
                                        season_counts={1: 12, 2: 12}, external_ids={"tmdb": "2"}, detailed=True)
    tmdb_show = TVDB_SHOWS[0].__class__("tmdb", "2", "灯の王国", 2019, ("Realm of Glimmerwick",), "ja",
                                        season_counts={1: 12, 2: 12}, external_ids={"tvdb": "1"}, detailed=True)
    srcs = [FakeSource("tvdb", [tvdb_show]), FakeSource("tmdb", [tmdb_show])]
    decision = resolve(make_show("Realm of Glimmerwick", ["Season 2/S02E01.mkv"]), srcs, Options())
    assert decision.proposed == "Realm of Glimmerwick (2019)", decision.reason


def test_original_title_is_not_used_for_a_release_style_folder_name(make_show):
    # "Tokaren.S01.1080p.WEB-DL" is a release name, not a title: the database title is used even with --original-title.
    decision = run(make_show, "Tokaren.S01.1080p.WEB-DL", ["Tokaren.2024.S01E01.1080p.mkv"], original_title=True)
    assert (decision.status, decision.proposed) == ("rename", "Tōkaren (2024)"), decision.reason



# The anime profile: AniList entries are one season each, and an exact title with no close rival decides.
def anilist(id, name, year, aliases=(), episodes=None, lang="JP"):
    return Candidate("anilist", id, name, year, tuple(aliases), {"JP": "ja", "CN": "zh"}[lang], episodes=episodes, detailed=True)


class Everything(FakeSource):
    """A search that returns every show, as AniList's fuzzy search does."""

    def search(self, query):
        self.searches.append(query)
        return list(self.shows.values())


LIRIEN = anilist("80001", "Lirien: Beyond the Long Road’s End", 2023, ("Hakuchou no Lirien", "白鳥のリリエン"), episodes=28)
LIRIEN_2 = anilist("80002", "Hakuchou no Lirien 2nd Season", 2026, ("白鳥のリリエン 第2期",), episodes=10)
ANIME = Options(accept=ANIME_ACCEPT)


def lirien_folder(make_show):
    name = "[SubsPlease] Hakuchou no Lirien - 01 (1080p)"
    return make_show(name, [f"[SubsPlease] Hakuchou no Lirien - {n:02d} (1080p) [ABCD1234].mkv" for n in range(1, 29)])


def test_lirien_resolves_through_anilist(make_show):
    decision = resolve(lirien_folder(make_show), [Everything("anilist", [LIRIEN, LIRIEN_2])], ANIME)
    assert (decision.status, decision.proposed) == ("rename", "Lirien - Beyond the Long Road’s End (2023)"), decision.reason
    assert "episode count" in decision.reason


def test_lirien_keeps_the_folder_title_with_original_title(make_show):
    options = Options(accept=ANIME_ACCEPT, original_title=True)
    decision = resolve(lirien_folder(make_show), [Everything("anilist", [LIRIEN, LIRIEN_2])], options)
    assert decision.proposed == "Hakuchou no Lirien (2023)", decision.reason


def test_the_tv_profile_does_not_accept_a_title_alone(make_show):
    decision = resolve(lirien_folder(make_show), [Everything("anilist", [LIRIEN, LIRIEN_2])], Options())
    assert decision.status == "needs_you"


def test_later_seasons_on_anilist_do_not_win(make_show):
    shows = [
        anilist("80011", "Siege of Colossi", 2013, ("Kougeki no Kyoshin", "攻撃の巨神"), episodes=25),
        anilist("80012", "Siege of Colossi Season 2", 2017, ("Kougeki no Kyoshin Season 2",), episodes=12),
        anilist("80013", "Siege of Colossi Season 3", 2018, ("Kougeki no Kyoshin Season 3",), episodes=12),
    ]
    tmdb = Candidate("tmdb", "9021", "Siege of Colossi", 2013, ("Kougeki no Kyoshin",), "ja",
                     season_counts={1: 25, 2: 12, 3: 22, 4: 30}, detailed=True)
    files = [f"Season {s}/Kougeki no Kyoshin - S{s:02d}E01.mkv" for s in range(1, 5)]
    decision = resolve(make_show("Kougeki no Kyoshin", files), [Everything("anilist", shows), Everything("tmdb", [tmdb])], ANIME)
    assert (decision.status, decision.proposed) == ("rename", "Siege of Colossi (2013)"), decision.reason


def test_the_same_name_from_two_databases_is_not_a_tie(make_show):
    tmdb = Candidate("tmdb", "9061", "Lirien: Beyond the Long Road's End", 2023, ("Hakuchou no Lirien",), "ja",
                     season_counts={1: 28}, detailed=True)
    srcs = [Everything("anilist", [LIRIEN]), Everything("tmdb", [tmdb])]
    decision = resolve(lirien_folder(make_show), srcs, ANIME)
    assert decision.status == "rename", decision.reason


def test_an_ideograph_anime_title_with_only_a_year_needs_you(make_show):
    ginkaze = anilist("80031", "Ginkaze", 2006, ("銀風",), episodes=201)
    decision = resolve(make_show("銀風 (2006)", ["S01E01.mkv"]), [Everything("anilist", [ginkaze])],
                       Options(accept=ANIME_ACCEPT, recheck_years=True))
    assert decision.status == "needs_you", decision.reason
    bare = resolve(make_show("銀風", ["銀風 - 01.mkv"]), [Everything("anilist", [ginkaze])], ANIME)
    assert bare.status == "needs_you", bare.reason
    assert "beyond its name and year" in bare.reason and "weak" not in bare.reason


def remakes(*counts_by_year):
    """Shows with the same title, one per (year, season counts)."""
    return [Candidate("tmdb", str(year), "Seeker x Seeker", year, (), "ja", season_counts=seasons, detailed=True)
            for year, seasons in counts_by_year]


def test_a_full_season_on_disk_counts_as_evidence(make_show):
    shows = remakes((1999, {1: 62}), (2011, {1: 148}))
    files = [f"Season 1/Seeker x Seeker - S01E{e:02d}.mkv" for e in range(1, 63)]
    decision = resolve(make_show("Seeker x Seeker", files), [FakeSource("tmdb", shows)], Options())
    best = decision.candidates[0]
    assert best["key"] == "tmdb:1999" and "full seasons +5" in best["trace"]
    assert not any("full seasons" in t for t in decision.candidates[1]["trace"])


def test_full_season_points_stop_at_ten(make_show):
    shows = remakes((2001, {1: 3, 2: 3, 3: 3}))
    files = [f"Season {s}/Seeker x Seeker - S{s:02d}E{e:02d}.mkv" for s in (1, 2, 3) for e in (1, 2, 3)]
    decision = resolve(make_show("Seeker x Seeker", files), [FakeSource("tmdb", shows)], Options())
    assert "full seasons +10" in decision.candidates[0]["trace"]


def test_a_season_with_missing_episodes_is_not_full(make_show):
    shows = remakes((1999, {1: 62}))
    files = [f"Season 1/Seeker x Seeker - S01E{e:02d}.mkv" for e in range(1, 62)]  # 61 of 62
    decision = resolve(make_show("Seeker x Seeker", files), [FakeSource("tmdb", shows)], Options())
    assert not any("full seasons" in t for t in decision.candidates[0]["trace"])


def test_a_title_override_is_searched_and_kept_exactly(make_show):
    srcs = sources()
    folder = make_show("Keldar Remake", ["Season 4/Keldar Remake - S04E01.mkv"])
    decision = resolve(folder, srcs, Options(), title="Starhold Keldar")
    assert decision.proposed == "Starhold Keldar (2004)", decision.reason
    assert all(s.searches == ["Starhold Keldar"] for s in srcs)


def test_an_extra_episode_does_not_hide_a_missing_one(make_show):
    shows = remakes((1999, {1: 3}))
    files = [f"Season 1/Seeker x Seeker - S01E{e:02d}.mkv" for e in (1, 2, 4)]  # E03 is missing; E04 is extra
    decision = resolve(make_show("Seeker x Seeker", files), [FakeSource("tmdb", shows)], Options())
    assert not any("full seasons" in t for t in decision.candidates[0]["trace"])


def test_one_episode_named_two_ways_counts_once_for_anilist(make_show):
    two = anilist("1", "Lirien: Beyond the Long Road’s End", 2023, ("Hakuchou no Lirien",), episodes=2)
    folder = make_show("Hakuchou no Lirien", ["Season 1/Hakuchou no Lirien - S01E01.mkv", "Hakuchou no Lirien - 01.mkv"])
    decision = resolve(folder, [Everything("anilist", [two])], ANIME)
    assert not any("episode count" in t for t in decision.candidates[0]["trace"])


def test_the_same_folder_name_from_two_databases_is_one_show(make_show):
    # "Re:Lumen" and "Re Lumen" give folder names that differ only in punctuation: one show, not a tie.
    shows = [Everything("tmdb", [Candidate("tmdb", "9071", "Re:Lumen", 2016, (), "ja", detailed=True)]),
             Everything("anilist", [anilist("80021", "Re Lumen", 2016)])]
    decision = resolve(make_show("Re Lumen"), shows, ANIME)
    assert decision.status == "rename" and decision.margin is None, decision.reason


def test_numbers_in_an_override_title_are_not_release_years(make_show):
    show = Candidate("tmdb", "1", "Show 2004", 2004, (), "en", season_counts={1: 2}, detailed=True)
    folder = make_show("Remake", [f"Season 1/Show 2004 - S01E0{e}.mkv" for e in (1, 2)])
    decision = resolve(folder, [FakeSource("tmdb", [show])], Options(), title="Show 2004")
    assert not any("release year" in t for t in decision.candidates[0]["trace"])


class SuggestingLLM(FakeLLM):
    """An LLM that suggests the given titles when a folder's title finds nothing."""

    def __init__(self, *titles, **kwargs):
        super().__init__(**kwargs)
        self.titles, self.asked = list(titles), []

    def suggest_titles(self, facts, searched):
        from plex_library_tools.llm import Suggestion

        self.asked.append((facts, list(searched)))
        return Suggestion(list(self.titles), "" if self.titles else "the LLM suggested no other title")


def ririen(make_show, episodes=28):
    """A misspelled folder: no database has "Hakuchu no Ririen"."""
    return make_show("Hakuchu no Ririen", [f"Hakuchu no Ririen - {e:02d}.mkv" for e in range(1, episodes + 1)])


def anilist_only():
    return [FakeSource("anilist", [LIRIEN, LIRIEN_2])]


def test_an_llm_suggestion_finds_the_show_and_the_evidence_decides(make_show):
    llm = SuggestingLLM("Hakuchou no Lirien")
    decision = resolve(ririen(make_show), anilist_only(), ANIME, llm=llm)
    assert (decision.status, decision.proposed) == ("rename", "Lirien - Beyond the Long Road’s End (2023)"), decision.reason
    assert 'searched "Hakuchou no Lirien" (suggested by the LLM)' in decision.reason
    assert decision.suggested == ["Hakuchou no Lirien"] and decision.decided_by == "evidence"
    facts, searched = llm.asked[0]
    assert searched == ["Hakuchu no Ririen"] and facts["folder"] == "Hakuchu no Ririen"


def test_a_show_found_only_through_a_suggestion_needs_more_than_its_name(make_show):
    decision = resolve(ririen(make_show, episodes=1), anilist_only(), ANIME, llm=SuggestingLLM("Hakuchou no Lirien"))
    assert decision.status == "needs_you"
    assert "found only through an LLM suggestion" in decision.reason, decision.reason


def test_titles_are_not_asked_for_when_a_search_finds_a_show(make_show):
    llm = SuggestingLLM("Anything")
    resolve(make_show("Copper Creek", ["Season 5/Copper Creek - S05E16.mkv"]), sources(), Options(), llm=llm)
    assert llm.asked == []


def test_titles_are_not_asked_for_when_a_source_failed(make_show):
    class Broken(FakeSource):
        def search(self, query):
            raise RuntimeError("server down")

    llm = SuggestingLLM("Hakuchou no Lirien")
    decision = resolve(ririen(make_show), [Broken("tmdb", []), *anilist_only()], ANIME, llm=llm)
    assert llm.asked == [] and decision.status == "needs_you" and "server down" in decision.reason


def test_titles_are_not_asked_for_with_a_title_override(make_show):
    llm = SuggestingLLM("Hakuchou no Lirien")
    resolve(ririen(make_show), anilist_only(), ANIME, llm=llm, title="Qwzx Nothing")
    assert llm.asked == []


def test_no_other_title_from_the_llm_is_said(make_show):
    decision = resolve(ririen(make_show), anilist_only(), ANIME, llm=SuggestingLLM())
    assert decision.status == "needs_you"
    assert decision.reason == "no show found for this title; the LLM suggested no other title"


def test_suggestions_that_find_nothing_are_said(make_show):
    decision = resolve(ririen(make_show), anilist_only(), ANIME, llm=SuggestingLLM("Qwzx One", "Qwzx Two"))
    assert decision.reason == 'no show found for this title; the LLM suggested "Qwzx One", "Qwzx Two": no show found either'


def test_titles_are_asked_for_when_only_weak_matches_are_found(make_show):
    # AniList's fuzzy search returns shows for the misspelling, but none has the folder's title.
    llm = SuggestingLLM("Hakuchou no Lirien")
    decision = resolve(ririen(make_show), [Everything("anilist", [LIRIEN, LIRIEN_2])], ANIME, llm=llm)
    assert len(llm.asked) == 1
    assert (decision.status, decision.proposed) == ("rename", "Lirien - Beyond the Long Road’s End (2023)"), decision.reason
    assert "suggested by the LLM" in decision.reason


def test_titles_are_not_asked_for_when_a_show_has_the_folder_title(make_show):
    # A remake tie: both shows have the exact title, so other titles would not help.
    llm = SuggestingLLM("Anything")
    decision = resolve(make_show("Starhold Keldar", ["Season 1/Starhold Keldar - S01E01.mkv"]), sources(), Options(), llm=llm)
    assert decision.status == "needs_you" and llm.asked == []


def test_a_weak_match_with_no_other_title_says_so(make_show):
    decision = resolve(ririen(make_show), [Everything("anilist", [LIRIEN, LIRIEN_2])], ANIME, llm=SuggestingLLM())
    assert decision.status == "needs_you" and decision.reason.endswith("; the LLM suggested no other title")


def test_a_clear_but_thin_suggested_show_does_not_ask_the_llm_to_break_a_tie(make_show):
    llm = SuggestingLLM("Hakuchou no Lirien")  # Lirien leads its own 2nd season by more than the margin
    decision = resolve(ririen(make_show, episodes=1), anilist_only(), ANIME, llm=llm)
    assert decision.status == "needs_you" and llm.calls == []


def qwzx_remakes(episodes=None):
    return [FakeSource("anilist", [anilist("1", "Qwzx", 2001, episodes=episodes), anilist("2", "Qwzx", 2011, episodes=12)])]


def test_an_llm_pick_of_a_suggested_show_still_needs_more_than_its_name(make_show):
    llm = SuggestingLLM("Qwzx", key="anilist:1")
    decision = resolve(make_show("Qwzxx", ["Qwzxx - 01.mkv"]), qwzx_remakes(), ANIME, llm=llm)
    assert decision.status == "needs_you" and len(llm.calls) == 1
    assert "the LLM picked one, but a show found only through an LLM suggestion needs evidence" in decision.reason


def test_an_llm_pick_of_a_suggested_show_with_evidence_is_used(make_show):
    llm = SuggestingLLM("Qwzx", key="anilist:2")  # the 2011 show: its 12 episodes match the folder
    files = [f"Qwzxx - {e:02d}.mkv" for e in range(1, 13)]
    decision = resolve(make_show("Qwzxx", files), qwzx_remakes(episodes=13), ANIME, llm=llm)
    assert (decision.status, decision.proposed, decision.decided_by) == ("rename", "Qwzx (2011)", "llm"), decision.reason
    assert 'searched "Qwzx" (suggested by the LLM)' in decision.reason


def test_the_llm_is_not_asked_when_even_the_best_show_is_below_the_bar(make_show):
    # Both Starhold Keldars have only their name: 55 each, under 60. A tie of weak shows is no question for the LLM.
    llm = FakeLLM(key="tvdb:90001")
    decision = resolve(make_show("Starhold Keldar"), sources(), Options(), llm=llm)
    assert decision.status == "needs_you" and llm.calls == [], decision.reason
