from pathlib import Path

import pytest

from meloreel.cinema.subtitles import SubtitleCue, active_subtitle_text, parse_srt


def test_parse_srt_and_find_active_cue(tmp_path: Path) -> None:
    path = tmp_path / "movie.en.srt"
    path.write_text(
        "1\n00:00:01,000 --> 00:00:03,500\nHello there!\n\n"
        "2\n00:00:04,000 --> 00:00:06,000\n<i>Goodbye.</i>\n",
        encoding="utf-8",
    )
    cues = parse_srt(path)
    assert len(cues) == 2
    assert active_subtitle_text(cues, 2000) == "Hello there!"
    assert active_subtitle_text(cues, 4500) == "<i>Goodbye.</i>"
    assert active_subtitle_text(cues, 7000) == ""


def test_parse_srt_handles_dot_milliseconds_and_cp1252(tmp_path: Path) -> None:
    path = tmp_path / "movie.srt"
    path.write_bytes("1\n00:00:00.250 --> 00:00:01.500\nCafé\n".encode("cp1252"))
    cues = parse_srt(path)
    assert cues[0].start_ms == 250
    assert cues[0].end_ms == 1500
    assert "Café" in cues[0].text


def test_parse_srt_enforces_size_limit(tmp_path: Path) -> None:
    path = tmp_path / "large.srt"
    path.write_bytes(b"0" * (10 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="10 MB"):
        parse_srt(path)


def test_srt_untrusted_html_attributes_are_not_preserved(tmp_path: Path) -> None:
    path = tmp_path / "unsafe.srt"
    path.write_text(
        '1\n00:00:00,000 --> 00:00:02,000\n'
        '<span style="background-image:url(https://example.invalid/x)">Hello</span> <b>there</b>\n',
        encoding="utf-8",
    )
    cues = parse_srt(path)
    assert cues[0].text == "Hello <b>there</b>"



def test_active_subtitle_text_applies_positive_delay_and_negative_advance() -> None:
    cues = (SubtitleCue(start_ms=1000, end_ms=2000, text="Hello"),)

    assert active_subtitle_text(cues, 1000, offset_ms=250) == ""
    assert active_subtitle_text(cues, 1250, offset_ms=250) == "Hello"
    assert active_subtitle_text(cues, 750, offset_ms=-250) == "Hello"
    assert active_subtitle_text(cues, 2250, offset_ms=250) == ""


def test_active_subtitle_text_clamps_negative_effective_position() -> None:
    cues = (SubtitleCue(start_ms=0, end_ms=500, text="Opening"),)

    assert active_subtitle_text(cues, 0, offset_ms=1000) == ""
    assert active_subtitle_text(cues, 0, offset_ms=-250) == "Opening"
