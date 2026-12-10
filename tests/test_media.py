import json
import shutil
import subprocess

import pytest

from plex_library_tools.evidence import media
from plex_library_tools.evidence.media import MediaFile, language_code, probe_file, probe_folder


@pytest.mark.parametrize(
    "raw,code",
    [("eng", "en"), ("jpn", "ja"), ("fre", "fr"), ("fra", "fr"), ("ger", "de"), ("deu", "de"), ("chi", "zh"),
     ("zho", "zh"), ("kor", "ko"), ("en", "en"), ("EN", "en"), ("und", None), ("", None), (None, None), ("tlh", "tlh")],
)
def test_language_codes_are_two_letters_where_known(raw, code):
    assert language_code(raw) == code


def reply(*languages):
    streams = [{"codec_type": "video"}] + [{"codec_type": "audio", "tags": {"language": lang}} for lang in languages]
    return json.dumps({"streams": streams})


def test_the_first_audio_track_of_each_sampled_file_counts(make_show):
    show = make_show("Show", ["Season 1/S01E01.mkv", "Season 1/S01E02.mkv", "Season 1/S01E03.mkv", "Season 1/S01E04.mkv", "x.srt"])
    seen = []

    def runner(path):
        seen.append(path.name)
        return reply("jpn", "eng")  # dual audio: Japanese first

    media = probe_folder(show, runner=runner, sample=3)
    assert media.audio_languages == {"ja": 3}
    assert len(seen) == 3 and all(n.endswith(".mkv") for n in seen)


def test_files_that_fail_to_probe_are_skipped(make_show):
    show = make_show("Show", ["S01E01.mkv", "S01E02.mkv"])
    answers = iter([None, "not json", reply("und")])

    def runner(path):
        return next(answers)

    assert probe_folder(show, runner=runner).audio_languages == {}


def test_no_ffprobe_means_no_media_evidence(make_show, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert probe_folder(make_show("Show", ["S01E01.mkv"])) is None


@pytest.mark.skipif(not (shutil.which("ffprobe") and shutil.which("ffmpeg")), reason="needs ffmpeg and ffprobe")
def test_real_ffprobe_reads_the_audio_language(tmp_path):
    show = tmp_path / "Show"
    show.mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "0.2",
         "-metadata:s:a:0", "language=jpn", str(show / "S01E01.mkv")],
        check=True,
    )
    assert probe_folder(show).audio_languages == {"ja": 1}


FULL = json.dumps({
    "streams": [
        {"codec_type": "video", "codec_name": "hevc", "height": 1080, "color_transfer": "smpte2084"},
        {"codec_type": "audio", "tags": {"language": "jpn"}},
        {"codec_type": "audio", "tags": {"language": "und"}},
        {"codec_type": "subtitle", "tags": {"language": "eng"}},
        {"codec_type": "video", "codec_name": "mjpeg", "height": 300, "disposition": {"attached_pic": 1}},
    ],
    "format": {"duration": "1420.5"},
})


def test_probe_file_reads_what_ranking_needs(tmp_path):
    video = tmp_path / "a.mkv"
    video.write_bytes(b"x" * 10)
    info = probe_file(video, runner=lambda p: FULL)
    assert info == MediaFile(height=1080, duration=1420.5, codec="hevc", hdr=True, audio=("ja", None), subtitles=("en",), size=10)


@pytest.mark.parametrize("output", [None, "not json", json.dumps({"streams": [{"codec_type": "audio"}]}), json.dumps({"streams": [{"codec_type": "video", "height": 720}]})])
def test_probe_file_gives_none_when_it_cannot_read_a_video(tmp_path, output):
    video = tmp_path / "a.mkv"
    video.touch()
    assert probe_file(video, runner=lambda p: output) is None


def test_probe_file_without_ffprobe_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    assert probe_file(tmp_path / "a.mkv") is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="needs ffmpeg and ffprobe")
def test_probe_file_reads_a_real_file(tmp_path):
    video = tmp_path / "real.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:duration=2", "-f", "lavfi", "-i", "sine=duration=2",
                    "-c:v", "libx264", "-c:a", "aac", "-metadata:s:a:0", "language=fre", "-shortest", str(video)], check=True)
    info = probe_file(video)
    assert info.height == 240 and info.codec == "h264" and info.audio == ("fr",) and 1.5 < info.duration < 2.5 and not info.hdr
