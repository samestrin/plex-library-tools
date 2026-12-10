import pytest

from plex_library_tools.dirs import clean_name, plan_entry


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("Movie.Name.2020.1080p.BluRay.x264-GRP", "Movie Name (2020) [1080p]"),
        ("Show_Name_2019", "Show Name (2019)"),
        ("The.Lattice.1999.[4K].[BluRay]", "The Lattice (1999) [2160p]"),
        ("Ashfall.S05.1080p.WEB-DL", "Ashfall S05 [1080p]"),
        ("S.T.R.I.K.E.2017.S01.720p", "S.T.R.I.K.E. (2017) S01 [720p]"),  # an acronym keeps its dots
        ("Novas.Agents.of.R.A.V.E.N.S01.720p", "Novas Agents of R.A.V.E.N. S01 [720p]"),
        ("1915.2019.1080p.WEB", "1915 (2019) [1080p]"),  # a year that starts the title is part of it
        ("Neon.Courier.2049.2017.2160p.UHD", "Neon Courier 2049 (2017) [2160p]"),
        ("Odalie.2001.FRENCH.1080p.BluRay.DTS.x264-GRP", "Odalie (2001) [1080p]"),
        ("Movie Name (2020) [1080p] [YTS.MX]", "Movie Name (2020) [1080p]"),
        ("Saltmere (2021)", "Saltmere (2021)"),
        ("Some Show", "Some Show"),
        ("Cubicle.Fernwick.US.S09.720p.HDTV", "Cubicle Fernwick US S09 [720p]"),
        ("Cubicle.Fernwick.US.2005.S01.720p", "Cubicle Fernwick US (2005) S01 [720p]"),
        ("[Tsumiki no Ko]", "[Tsumiki no Ko]"),  # brackets that are not a tag stay
        ("[SubsPlease] Hakuchou no Lirien - 05 (1080p) [ABCD1234]", "[SubsPlease] Hakuchou no Lirien - 05 [1080p]"),
        ("Show.Name.S01E02.720p.WEB.h264-GRP", "Show Name S01E02 [720p]"),
        ("Dr.Granite.S03.1080p", "Dr Granite S03 [1080p]"),
        ("Mr_Circuit_S01_1080p_WEBRip", "Mr Circuit S01 [1080p]"),
        ("1080p", "1080p"),  # nothing but a tag: left alone
        # Real names: brackets that hold the resolution with other tags go as a whole.
        ("[Yameii] The Spirits of Oak - S01E10 [English Dub] [CR WEB-DL 720p H264 AAC]", "[Yameii] The Spirits of Oak - S01E10 [English Dub] [720p]"),
        ("[Unfixed] Little Stage Tulip Carnival - S01E13 (1080p CR WEB-DL DUAL)", "[Unfixed] Little Stage Tulip Carnival - S01E13 [1080p]"),
        ("[Kandoo] QiLan S01E07 [2160p HEVC + DDP2.0, AAC2.0]", "[Kandoo] QiLan S01E07 [2160p]"),
        ("[Kandoo] QiLan E01 [4K HEVC SDR 10Bits EAC3 2.0 + AAC 2.0]", "[Kandoo] QiLan E01 [2160p]"),
        ("[LemurSubs][4k]Wayward Ascendant - Ni Tian Lu - 162", "[LemurSubs] Wayward Ascendant - Ni Tian Lu - 162 [2160p]"),
        ("[Doomfax] - To Be Champion - 7 [1080p IQ WEB-DL]", "[Doomfax] - To Be Champion - 7 [1080p]"),
        ("Gridline 1982 2160p 10bit HDR DV BluRay 8CH x265 HEVC-QRT", "Gridline (1982) [2160p]"),
        ("[YunPing] Throne of Lotus - The Closing Duel [4K.HEVC.EAC3.AAC]", "[YunPing] Throne of Lotus - The Closing Duel [2160p]"),
        ("[Newt] Unseat the Heavens [2024, WETV.WEB-DL 1920x888]", "[Newt] Unseat the Heavens (2024)"),
        ("[Erai-raws] Kitsune Senki II - 08 [1080p CR WEB-DL AVC AAC][MultiSub][7045D152]", "[Erai-raws] Kitsune Senki II - 08 [1080p]"),
        ("www.ExampleSite.org    -    The Great Glassblowing Showdown S03E02 1080p HMAX WEB-DL", "The Great Glassblowing Showdown S03E02 [1080p]"),
        ("Some.Show.S01E01[EZTVx.to]", "Some Show S01E01"),
        # Title words that are also tag words stay when tags don't follow them.
        ("The.Italian.Teapot.1969.1080p.BluRay", "The Italian Teapot (1969) [1080p]"),
        ("The.French.Lighthouse.2021.2160p.WEB-DL", "The French Lighthouse (2021) [2160p]"),
        ("Extended.Orchard.S01E02.720p.WEB.h264-GRP", "Extended Orchard S01E02 [720p]"),
        ("Top.Throttle.S01E01.PROPER", "Top Throttle S01E01"),
        ("Show.S01E01.WEB.h264-GRP", "Show S01E01"),
        ("Some.Show.S01E01.EZTVx.to", "Some Show S01E01"),
        ("Show.S01E01.MULTISUB.1080p", "Show S01E01 [1080p]"),
        # Words after the year are kept until the tags: an episode or a volume is part of the name.
        ("Show.2020.E01.1080p", "Show (2020) E01 [1080p]"),
        ("Ashfall.2014.S05E03.720p.HDTV", "Ashfall (2014) S05E03 [720p]"),
        # A plain name with spaces and no tags is already clean: a year-shaped word in it is part of the title.
        ("Neon Courier 2049", "Neon Courier 2049"),
        ("Summer of 1969", "Summer of 1969"),
        ("[Erai-raws] Show - 01 [1080p][7045d152]", "[Erai-raws] Show - 01 [1080p]"),  # a lowercase checksum
        ("BluRay.x264", "BluRay.x264"),  # nothing but tags: left alone
        ("[Ironclad].Fable.strange.Mirror-S01.[WEB.1080p.AV1]", "[Ironclad] Fable strange Mirror S01 [1080p]"),
        ("[Ironclad].Ashita.ni.Futatsu.dake.Yakusoku-S01.[1080p.AV1]", "[Ironclad] Ashita ni Futatsu dake Yakusoku S01 [1080p]"),
        ("ToonsHub_Magic_Pawnbroker__Dumped_by_My_Party__I'll_Cash_In_with_a_Tiny_Healer_Sprite_to_Become_the_Strongest!_S01E07_1080p_CR_WEB-DL_AAC2.0_H.264_Multi-Subs",
         "Magic Pawnbroker Dumped by My Party I'll Cash In with a Tiny Healer Sprite to Become the Strongest! S01E07 [1080p]"),
        ("Island.of.Dorwin.S01-S02+Specials.WEB.H.264-SHAVINGS", "Island of Dorwin S01-S02+Specials"),  # H.264 is one tag
    ],
)
def test_names_are_cleaned(raw, clean):
    assert clean_name(raw) == clean


@pytest.mark.parametrize("name", ["Movie Name (2020) [1080p]", "Ashfall S05 [1080p]", "S.T.R.I.K.E. (2017) S01 [720p]", "1915 (2019) [1080p]"])
def test_a_clean_name_stays_the_same(name):
    assert clean_name(name) == name


def test_a_folder_gets_its_clean_name(tmp_path):
    folder = tmp_path / "Movie.Name.2020.1080p.BluRay.x264-GRP"
    folder.mkdir()
    decision = plan_entry(folder)
    assert (decision.status, decision.proposed) == ("rename", "Movie Name (2020) [1080p]")


def test_a_clean_folder_is_ok(tmp_path):
    (tmp_path / "Saltmere (2021)").mkdir()
    assert plan_entry(tmp_path / "Saltmere (2021)").status == "ok"


def test_a_video_file_moves_into_a_folder_with_its_clean_name(tmp_path):
    video = tmp_path / "Movie.Name.2020.1080p.BluRay.x264-GRP.mkv"
    video.touch()
    decision = plan_entry(video)
    assert (decision.status, decision.proposed) == ("move", "Movie Name (2020) [1080p]")
    assert decision.moves == [{"from": video.name, "to": f"Movie Name (2020) [1080p]/{video.name}"}]


def test_a_target_that_exists_needs_you(tmp_path):
    (tmp_path / "Movie.Name.2020.1080p").mkdir()
    (tmp_path / "Movie Name (2020) [1080p]").mkdir()
    (tmp_path / "Other.2021.720p.mkv").touch()
    (tmp_path / "Other (2021) [720p]").mkdir()
    for name in ("Movie.Name.2020.1080p", "Other.2021.720p.mkv"):
        decision = plan_entry(tmp_path / name)
        assert decision.status == "needs_you" and "already exists" in decision.reason


@pytest.mark.parametrize("name", ["notes.txt", "Movie.2020.srt", ".hidden.mkv"])
def test_other_files_are_skipped(tmp_path, name):
    (tmp_path / name).touch()
    assert plan_entry(tmp_path / name) is None


def test_a_failed_move_leaves_no_empty_folder(tmp_path, monkeypatch):
    import os

    from plex_library_tools.dirs import move_into_folder

    video = tmp_path / "Movie.2020.1080p.mkv"
    video.touch()
    decision = plan_entry(video)

    def broken(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "rename", broken)
    with pytest.raises(OSError):
        move_into_folder(decision)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Movie.2020.1080p.mkv"]


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("Movie.Name.2020.1080p.BluRay.x264-GRP", "Movie Name (2020)"),
        ("The.Lattice.1999.[4K].[BluRay]", "The Lattice (1999)"),
        ("Ashfall.S05.1080p.WEB-DL", "Ashfall S05"),
        ("Movie Name (2020) [1080p] [YTS.MX]", "Movie Name (2020)"),
        ("Movie Name (2020) [1080p]", "Movie Name (2020)"),
        ("Saltmere (2021)", "Saltmere (2021)"),
    ],
)
def test_names_without_the_resolution(raw, clean):
    assert clean_name(raw, resolution=False) == clean
