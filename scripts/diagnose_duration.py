"""Diagnose a MeloReel track's duration without modifying the media file.

Run from the MeloReel project root:
    python scripts/diagnose_duration.py "C:\\Users\\...\\song.mp3"

The script compares TinyTag, MeloReel's MPEG frame counter, optional ffprobe,
and the duration currently stored in MeloReel's local SQLite database.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path


def fmt(value: object) -> str:
    if value is None:
        return "unavailable"
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return str(value)
    if seconds < 0:
        return f"{seconds:.3f} seconds (invalid)"
    whole = int(seconds)
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    clock = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
    return f"{seconds:.3f} seconds ({clock})"


def default_db_path() -> Path:
    override = os.environ.get("MELOREEL_DATA_DIR")
    if override:
        return Path(override).expanduser() / "meloreel.db"
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "MeloReel" / "meloreel.db"
    return Path.home() / "AppData" / "Local" / "MeloReel" / "meloreel.db"


def read_db_record(db_path: Path, media_path: Path) -> dict[str, object] | None:
    if not db_path.is_file():
        return None
    try:
        with sqlite3.connect(str(db_path)) as connection:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(tracks)").fetchall()
            }
            wanted = ["path", "title", "duration_seconds"]
            if "metadata_version" in columns:
                wanted.append("metadata_version")
            sql = f"SELECT {', '.join(wanted)} FROM tracks WHERE path = ?"
            row = connection.execute(sql, (str(media_path.resolve()),)).fetchone()
            if row is None:
                # Windows paths are case-insensitive; compare case-folded paths as fallback.
                all_rows = connection.execute(
                    f"SELECT {', '.join(wanted)} FROM tracks"
                ).fetchall()
                target = str(media_path.resolve()).casefold()
                row = next((item for item in all_rows if str(item[0]).casefold() == target), None)
            if row is None:
                return None
            return dict(zip(wanted, row, strict=True))
    except (sqlite3.Error, OSError) as exc:
        return {"database_error": str(exc)}


def probe_with_ffprobe(path: Path) -> tuple[object | None, str | None]:
    executable = shutil.which("ffprobe")
    if not executable:
        return None, "ffprobe not installed or not on PATH"
    command = [
        executable,
        "-v", "error",
        "-show_entries", "format=duration:stream=codec_name,duration,sample_rate,bit_rate",
        "-of", "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
        if result.returncode != 0:
            return None, result.stderr.strip() or f"ffprobe exited {result.returncode}"
        data = json.loads(result.stdout or "{}")
        format_duration = (data.get("format") or {}).get("duration")
        if format_duration is not None:
            return float(format_duration), None
        streams = data.get("streams") or []
        for stream in streams:
            if stream.get("duration") is not None:
                return float(stream["duration"]), None
        return None, "ffprobe returned no duration field"
    except (OSError, subprocess.TimeoutExpired, ValueError, json.JSONDecodeError) as exc:
        return None, str(exc)


def main() -> int:
    if len(sys.argv) != 2:
        print('Usage: python scripts/diagnose_duration.py "FULL_PATH_TO_SONG"')
        return 2

    path = Path(sys.argv[1]).expanduser()
    if not path.is_file():
        print(f"ERROR: file not found: {path}")
        return 2

    path = path.resolve()
    stat = path.stat()
    print("MELOREEL DURATION DIAGNOSTIC")
    print("=" * 64)
    print(f"File:       {path}")
    print(f"Extension:  {path.suffix or '(none)'}")
    print(f"Size:       {stat.st_size:,} bytes ({stat.st_size / 1_000_000:.2f} MB)")
    print(f"Modified:   {stat.st_mtime_ns}")

    try:
        from tinytag import TinyTag
        tag = TinyTag.get(str(path), image=False)
        tiny_duration = getattr(tag, "duration", None)
        print("\nTinyTag")
        print(f"  duration:   {fmt(tiny_duration)}")
        print(f"  bitrate:    {getattr(tag, 'bitrate', None)} kbps")
        print(f"  sample rate:{getattr(tag, 'samplerate', None)} Hz")
        print(f"  codec:      {getattr(tag, 'codecs', None)}")
        print(f"  title:      {getattr(tag, 'title', None)}")
        print(f"  artist:     {getattr(tag, 'artist', None)}")
    except Exception as exc:
        tiny_duration = None
        print(f"\nTinyTag ERROR: {type(exc).__name__}: {exc}")

    try:
        from meloreel.music.metadata import _estimate_mpeg_duration
        frame_duration = _estimate_mpeg_duration(path)
        print("\nMeloReel MPEG frame counter")
        print(f"  duration:   {fmt(frame_duration)}")
    except Exception as exc:
        frame_duration = None
        print(f"\nMPEG frame counter ERROR: {type(exc).__name__}: {exc}")

    ffprobe_duration, ffprobe_error = probe_with_ffprobe(path)
    print("\nFFprobe (independent decoder/probe)")
    print(f"  duration:   {fmt(ffprobe_duration)}")
    if ffprobe_error:
        print(f"  note:       {ffprobe_error}")

    db_path = default_db_path()
    db_record = read_db_record(db_path, path)
    print("\nMeloReel database")
    print(f"  database:   {db_path}")
    if db_record is None:
        print("  record:     no matching track row found")
    else:
        for key, value in db_record.items():
            if key == "duration_seconds":
                value = fmt(value)
            print(f"  {key}: {value}")

    print("\nInterpretation")
    candidates = {
        "TinyTag": float(tiny_duration) if tiny_duration is not None else None,
        "MeloReel frame counter": float(frame_duration) if frame_duration is not None else None,
        "FFprobe": float(ffprobe_duration) if ffprobe_duration is not None else None,
    }
    valid = {name: value for name, value in candidates.items() if value and value > 10}
    if len(valid) >= 2:
        values = list(valid.values())
        if max(values) - min(values) <= max(2.0, max(values) * 0.02):
            print("  Independent duration sources agree on a full-length result.")
        else:
            print("  Duration sources disagree. The values above identify the faulty source.")
    elif valid:
        print(f"  {next(iter(valid))} reports a full-length duration; compare the other sources.")
    else:
        print("  No duration source reported a value above 10 seconds. More probing is needed.")
    print("\nPlease paste this entire output back into the MeloReel chat.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
