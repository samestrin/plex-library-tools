import pytest

from plex_library_tools.evidence.folder import parse_folder_name


@pytest.mark.parametrize(
    "name,title,year",
    [
        # Acceptance criterion 1: a leading group tag never empties the title.
        ("[SubsPlease] Lirien - 01 (1080p)", "Lirien", None),
        ("[SubsPlease] [Erai-raws] Lirien", "Lirien", None),
        # Acceptance criterion 2: tags only match whole words.
        ("Snatchway", "Snatchway", None),
        ("Inlaid", "Inlaid", None),
        ("Ezrin (2024)", "Ezrin", 2024),
        # Acceptance criterion 3: a number title keeps its number.
        ("1931 (2022)", "1931", 2022),
        ("1931", "1931", None),
        # Years only count in brackets or after a dot in a release-style name.
        ("Starhold Keldar (2004)", "Starhold Keldar", 2004),
        ("Starhold Keldar [1978]", "Starhold Keldar", 1978),
        ("Tokaren.2024.S01.1080p.WEB-DL.x265", "Tokaren", 2024),
        ("Neon Courier 2049", "Neon Courier 2049", None),
        ("Tokaren", "Tokaren", None),
        # Other bracketed words are part of the title.
        ("Cubicle Fernwick (US) (2005)", "Cubicle Fernwick (US)", 2005),
        # Release-style names with underscores.
        ("Captain_Meridian_S01_720p", "Captain Meridian", None),
        # A season tag glued to the title with a dash, and a release group with no brackets (real anime releases).
        ("[Ironclad].Fable.strange.Mirror-S01.[WEB.1080p.AV1]", "Fable strange Mirror", None),
        ("[Ironclad].Ashita.ni.Futatsu.dake.Yakusoku-S01.[1080p.AV1]", "Ashita ni Futatsu dake Yakusoku", None),
        ("[Ironclad].Kaishain.ga.Mori.ni.Ittara.Kenja.ni.Natta.Hanashi-S01.[BD.1080p.AV1]",
         "Kaishain ga Mori ni Ittara Kenja ni Natta Hanashi", None),
        ("[Ironclad]_Mobile_Armor_Valkus_ZQuuuuuuX_-_S01_(BD_1080p_AV1)_Kidou_Soukou_Valkus_ZQuuuuuuX_(Multi-Audio__Multi-Subs)",
         "Mobile Armor Valkus ZQuuuuuuX", None),
        ("ToonsHub_Magic_Pawnbroker__Dumped_by_My_Party__I'll_Cash_In_with_a_Tiny_Healer_Sprite_to_Become_the_Strongest!_S01E07_1080p_CR_WEB-DL_AAC2.0_H.264_Multi-Subs",
         "Magic Pawnbroker Dumped by My Party I'll Cash In with a Tiny Healer Sprite to Become the Strongest!", None),
        ("Wasp-Girl", "Wasp-Girl", None),  # a dash in a title stays
        ("Toonshub Is Not A Group In A Plain Name", "Toonshub Is Not A Group In A Plain Name", None),
        # A name that is only a bracket keeps its content.
        ("[Tsumiki no Ko]", "Tsumiki no Ko", None),
        # A year far in the future is not a year.
        ("Show.2999.S01", "Show 2999", None),
        ("Show - Season 2", "Show", None),
        # Adversarial review: trailing dots of acronyms stay.
        ("S.T.R.I.K.E. (2017)", "S.T.R.I.K.E.", 2017),
        ("Nova's Agents of R.A.V.E.N.", "Nova's Agents of R.A.V.E.N.", None),
        # A release tag at the very start never empties the title.
        ("BD.Show.S01", "Show", None),
        # Season packs: a tag followed by a hyphen is still a tag.
        ("Ashfall (2014) Season 1-5 S01-S05 (1080p BluRay x265)", "Ashfall", 2014),
        # atcr review: a bracketed title with a year keeps its title.
        ("[Tsumiki no Ko] (2023)", "Tsumiki no Ko", 2023),
        # atcr review: a dotted acronym on its own is not a release-style name.
        ("S.T.R.I.K.E.", "S.T.R.I.K.E.", None),
        # Real library names: tags after the year (country, subtitle notes).
        ("6 Streets (2017) [QxSubs]", "6 Streets", 2017),
        ("Imperia (2021) [United Kingdom Italy]", "Imperia", 2021),
        ("Spiteful [United Kingdom]", "Spiteful", None),
        ("The Bureau of Hours (La oficina de las horas) (2015) [QxSubs]", "The Bureau of Hours (La oficina de las horas)", 2015),
    ],
)
def test_parse_folder_name(name, title, year):
    parsed = parse_folder_name(name)
    assert (parsed.title, parsed.year) == (title, year)


def test_tags_are_kept_as_evidence():
    parsed = parse_folder_name("[SubsPlease] Lirien - 01 (1080p)")
    assert "SubsPlease" in parsed.tags
    assert "1080p" in parsed.tags


def test_empty_name_gives_empty_title():
    assert parse_folder_name("   ").title == ""


def test_release_style_names_are_marked():
    assert parse_folder_name("Clinic.M.D.S01.720p").release_style is True
    assert parse_folder_name("Clinic M.D. (2004)").release_style is False


@pytest.mark.parametrize(
    "name,search",
    [
        ("New Rustlers (Laço Novo)", ("New Rustlers", "Laço Novo")),
        ("The Iron Oath (Brek)", ("The Iron Oath", "Brek")),
        ("Cubicle Fernwick (US) (2005)", ("Cubicle Fernwick (US)",)),  # a country code is part of the title
        ("Kougeki no Kyoshin (Siege of Colossi)", ("Kougeki no Kyoshin", "Siege of Colossi")),
        ("Copper Creek", ("Copper Creek",)),
    ],
)
def test_search_titles_include_alternate_titles(name, search):
    assert parse_folder_name(name).search_titles == search


def test_trailing_tags_are_kept_as_evidence():
    assert "QxSubs" in parse_folder_name("6 Streets (2017) [QxSubs]").tags
