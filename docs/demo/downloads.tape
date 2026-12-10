# A demo of the downloads tools on a made-up folder: clean the release names,
# gather the episodes into show folders, then sort them into season folders.
# Every name here is made up. The tools must be on PATH (uv tool install, or the .venv).
#
# Record it from the repo root:  vhs docs/demo/downloads.tape

Output docs/demo/downloads.gif

Set Shell "bash"
Set FontSize 15
Set Width 1200
Set Height 440
Set Padding 20
Set TypingSpeed 35ms
Set Theme "Catppuccin Mocha"

Hide
Type "export PATH=$PWD/.venv/bin:$PATH PLT_OUTPUT=human PS1='$ ' && cd $(mktemp -d) && mkdir -p downloads && cd downloads"
Enter
Type "mkdir -p 'Ashfall (2014)/Season 1' Captain.Meridian.S01.1080p.WEB-DL-GRP && touch 'Ashfall (2014)/Season 1/Ashfall.S01E01.mkv' Ashfall.S05E06.1080p.mkv Ashfall.S05E07.1080p.mkv"
Enter
Type "touch Captain.Meridian.S01.1080p.WEB-DL-GRP/Captain.Meridian.S01E0{1,2,3}.1080p.WEB-DL-GRP.mkv && cd .. && clear"
Enter
Show

Type "ls downloads"
Sleep 300ms
Enter
Sleep 1.5s

Type "plex_correct_dirs downloads"
Sleep 300ms
Enter
Sleep 3s

Type "plex_correct_dirs downloads --execute -y && plex_make_shows downloads --execute -y"
Sleep 300ms
Enter
Sleep 3.5s

Type "clear && plex_make_all_seasons downloads --execute -y"
Sleep 300ms
Enter
Sleep 3s

Type "find downloads -name '*.mkv' | sort"
Sleep 300ms
Enter
Sleep 5s
