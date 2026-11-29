"""
fake_ytrag.py - an offline stand-in for `ytrag` used by Simulation mode and the tests.

  py fake_ytrag.py all <url> [same options as `ytrag all`]

If the real ytrag package can be imported, this runs the REAL ytrag pipeline
(argument parsing, console output, cleaning, volume writing) and only replaces the
two functions that talk to YouTube. That way the GUIs are tested against the
exact text and files real ytrag produces.

If ytrag cannot be imported (for example it lives only inside a pipx venv), a
built-in imitation prints the same lines and writes the same folder layout.

Tuning via environment variables:
  YTRAG_FAKE_VIDEOS   number of videos on the fake channel (default 12)
  YTRAG_FAKE_DELAY    seconds per video (default 0.4)
  YTRAG_FAKE_FAIL     "info" = fail while connecting, "none" = no per-video errors
  YTRAG_FAKE_CHANNEL  channel name (default "Demo Channel")
"""

import argparse
import json
import math
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

N_VIDEOS = int(os.environ.get("YTRAG_FAKE_VIDEOS", "12"))
DELAY = float(os.environ.get("YTRAG_FAKE_DELAY", "0.4"))
FAIL = os.environ.get("YTRAG_FAKE_FAIL", "")
CHANNEL = os.environ.get("YTRAG_FAKE_CHANNEL", "Demo Channel")

WORDS = ("rag pipelines need clean text so we strip timestamps merge cues and keep "
         "paragraph breaks where the speaker pauses for more than a moment").split()


def _video(i):
    rnd = random.Random(i)
    vid = "".join(rnd.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")
                  for _ in range(11))
    return {"id": vid, "date": f"2026{(i % 12) + 1:02d}{(i % 27) + 1:02d}",
            "title": f"Episode {i:03d} - Topic {rnd.randint(1, 99)}",
            # every 5th video has no subtitles, video 7 errors (unless disabled)
            "has_subs": i % 5 != 0, "error": i == 7 and FAIL != "none"}


def _vtt_text(i):
    rnd = random.Random(1000 + i)
    out, t = ["WEBVTT", "Kind: captions", "Language: en", ""], 0.0
    for _ in range(18):
        dur = rnd.uniform(1.5, 3.0)
        gap = 3.0 if rnd.random() < 0.2 else 0.1
        s, e = t, t + dur
        out.append(f"{_ts(s)} --> {_ts(e)}")
        out.append(" ".join(rnd.choice(WORDS) for _ in range(rnd.randint(5, 10))))
        out.append("")
        t = e + gap
    return "\n".join(out)


def _ts(x):
    h, rem = divmod(x, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def _download(temp_dir, langs, archive_path, hooks, stats):
    last_index = 0
    archived = set()
    if archive_path and Path(archive_path).exists():
        archived = {ln.split()[-1] for ln in Path(archive_path).read_text().splitlines() if ln.strip()}
    for i in range(1, N_VIDEOS + 1):
        v = _video(i)
        if v["id"] in archived:      # yt-dlp skips archived videos before its per-video wait
            continue
        time.sleep(DELAY)
        if v["error"]:
            stats["errors"] += 1
            stats["failed_videos"].append(v["id"])
            continue
        if v["has_subs"]:
            lang = (langs or ["en"])[0]
            name = f"{v['date']}_{v['title']}.{lang}.vtt"
            (Path(temp_dir) / name).write_text(_vtt_text(i), encoding="utf-8")
        if archive_path:
            with open(archive_path, "a", encoding="utf-8") as fh:
                fh.write(f"youtube {v['id']}\n")
        last_index = i
        for hook in hooks or []:
            hook({"status": "finished", "playlist_index": i, "playlist_count": N_VIDEOS})
    return last_index


# ---------------------------------------------------------------------------- real ytrag
def run_with_real_ytrag():
    import ytrag.main as ym
    from ytrag import downloader as yd

    def get_channel_info(self, url):
        if FAIL == "info":
            raise RuntimeError("HTTP Error 404: Not Found")
        return {"title": CHANNEL, "channel": CHANNEL, "video_count": N_VIDEOS,
                "url": url, "default_language": None}

    def download_to_temp(self, url, langs=None, archive_path=None, progress_hooks=None, **_kw):
        temp_dir = Path(tempfile.mkdtemp(prefix="ytrag_"))
        stats = {"downloaded": 0, "skipped": 0, "errors": 0, "rate_limited": False, "failed_videos": []}
        _download(temp_dir, langs, archive_path, progress_hooks, stats)
        stats["downloaded"] = len(list(temp_dir.glob("*.vtt")))
        return temp_dir, stats

    yd.Downloader.get_channel_info = get_channel_info
    yd.Downloader.download_to_temp = download_to_temp
    sys.argv = ["ytrag"] + sys.argv[1:]
    ym.app()


# ---------------------------------------------------------------------------- imitation
def run_imitation():
    p = argparse.ArgumentParser(prog="ytrag")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("all")
    a.add_argument("url")
    a.add_argument("--output", "-o", default=".")
    a.add_argument("--lang", "-l")
    a.add_argument("--target-volumes", type=int, default=50)
    a.add_argument("--per-volume", "-n", type=int)
    a.add_argument("--keep-raw", action="store_true")
    a.add_argument("--no-keep-raw", dest="keep_raw", action="store_false")
    a.add_argument("--source-marker-frequency", type=int, default=3)
    a.add_argument("--interactive", action="store_true")
    a.add_argument("--no-interactive", dest="interactive", action="store_false")
    args, _unknown = p.parse_known_args()

    out = Path(args.output).resolve()
    print("ytrag v2.3.0 (simulated)")
    print(args.url)
    if FAIL == "info":
        print("Error: Could not fetch info: HTTP Error 404: Not Found")
        sys.exit(1)
    langs = [x.strip() for x in (args.lang or "en").split(",")]
    print(f"  Channel: {CHANNEL}")
    print(f"  Videos: {N_VIDEOS}")
    proj = out / f"ytrag-{CHANNEL}"
    for d in ("clean-transcripts", "rag-volumes"):
        (proj / d).mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix="ytrag_"))
    stats = {"errors": 0, "failed_videos": []}
    last = _download(temp_dir, langs, proj / ".ytrag_archive", None, stats)
    vtts = sorted(temp_dir.glob("*.vtt"))
    print(f"  Downloading subtitles... {last}/{N_VIDEOS} ETA: 0:00:00")
    if vtts:
        print(f"  Downloaded: {len(vtts)} subtitle files")
    if stats["errors"]:
        print(f"  Download errors: {stats['errors']}")
        print(f"  Failed video IDs: {', '.join(stats['failed_videos'][:5])}")
    if args.keep_raw:
        (proj / "raw-subtitles").mkdir(exist_ok=True)
        for f in vtts:
            (proj / "raw-subtitles" / f.name).write_bytes(f.read_bytes())
    if not vtts:
        print("\nNo new transcripts to process.")
        sys.exit(0)
    print(f"\n  Processed: {len(vtts)} transcripts")
    per = args.per_volume or max(1, math.ceil(len(vtts) / max(1, args.target_volumes)))
    # like ytrag: old clean transcripts are deleted and only this run's are written
    for stale in (proj / "clean-transcripts").glob("*.md"):
        stale.unlink()
    for f in vtts:
        base = re.sub(r"\.[a-z-]+\.vtt$", "", f.name)
        date, title = base[:8], base[9:]
        label = f"{date[:4]}-{date[4:6]}-{date[6:]} · {title}"
        words = re.findall(r"^[a-z].*$", f.read_text(encoding="utf-8"), re.M)
        paras = [" ".join(words[i:i + 6]).capitalize() for i in range(0, len(words), 6)]
        body = "\n\n".join((f"[Fuente: {label}]\n{p}" if i % args.source_marker_frequency == 0 else p)
                           for i, p in enumerate(paras))
        (proj / "clean-transcripts" / f"{base}.md").write_text(
            f"## {label}\n**Idioma:** {langs[0].upper()}\n**Canal:** {CHANNEL}\n**Fecha:** {label[:10]}\n"
            f"**Video:** {title}\n**Archivo fuente:** {f.name}\n---\n\n{body}", encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ytrag_core  # same volume format as ytrag's consolidator
    total_vol = ytrag_core.rebuild_volumes(proj, CHANNEL, args.target_volumes, args.per_volume or 0)
    (proj / "manifest.json").write_text(json.dumps({"channel": CHANNEL}), encoding="utf-8")
    for f in vtts:
        f.unlink()
    temp_dir.rmdir()
    print(f"  Target volumes: {args.target_volumes}")
    print(f"  Transcripts per volume: {per}")
    print(f"  Volumes: {total_vol}")
    print(f"\nDone! Output: {proj}")


if __name__ == "__main__":
    try:
        import ytrag.main  # noqa: F401  (only checks that real ytrag is importable)
        REAL = os.environ.get("YTRAG_FAKE_IMITATION") != "1"
    except Exception:
        REAL = False
    if REAL:
        run_with_real_ytrag()
    else:
        run_imitation()
