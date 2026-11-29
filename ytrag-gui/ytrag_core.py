"""
ytrag_core.py - shared, UI-independent logic for the ytrag desktop GUI and the web GUI.

Everything that decides *what* happens lives here (validation, the ytrag command line,
progress tracking, post-processing, the run report), so the Tkinter app
(ytrag_gui_v3.py) and the browser app (ytrag_web.py + ytrag_web.html) behave the same
and can be tested without a screen.

Written against ytrag 2.3.0. Facts about ytrag this module relies on:
  * `ytrag all` only asks its questions when stdin is a real terminal. Answers piped to
    stdin are ignored, so every setting is passed as a command-line flag instead.
  * When it is not attached to a terminal, ytrag prints no per-video progress, only a
    few summary lines. Live progress comes from watching files on disk: the subtitle
    files in ytrag's temporary folder (redirected into the output folder through
    TMPDIR/TEMP/TMP) and the download archive (one line per finished video).
  * Output layout: <output>/ytrag-<Channel>/{rag-volumes,clean-transcripts,raw-subtitles,
    manifest.json,.ytrag_archive}
  * Volume and transcript files use Spanish labels ("[FIN DE TRANSCRIPCION]",
    "[Fuente: ...]", "**Idioma:**" ...). english_labels() rewrites them in English.
  * On a re-run, only videos missing from the archive are downloaded, and ytrag then
    DELETES the existing volumes and clean transcripts and writes new ones built from
    the new videos alone. backup_existing() copies the old ones first, and
    merge_library() puts the old transcripts back and rebuilds every volume from
    old + new, so the library stays complete without downloading anything twice.
"""

import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

APP_VERSION = "3.0"
HERE = Path(__file__).resolve().parent
FAKE_YTRAG = HERE / "fake_ytrag.py"
SETTINGS_PATH = Path.home() / ".ytrag_gui_settings.json"
REPORT_NAME = "ytrag_gui_run_report.txt"
TMP_DIR_NAME = ".ytrag_gui_tmp"
ARCHIVE_NAME = ".ytrag_archive"
BACKUP_DIR_NAME = "_previous-versions"
MAX_LOG_LINES = 5000
MAX_ISSUES = 500
MAX_FILE_ROWS = 500
SCAN_INTERVAL = 2.0

STAGES = ["Listing videos", "Downloading subtitles", "Cleaning transcripts", "Writing volumes"]

# Overall bar weights per stage (start %, end %)
STAGE_SPAN = [(0, 3), (3, 88), (88, 92), (92, 100)]


def _default_outdir():
    home = Path.home()
    downloads = home / "Downloads"
    return str((downloads if downloads.is_dir() else home) / "ytrag-output")


DEFAULTS = {
    "url": "",
    "lang": "en",
    "volumes": "50",
    "override": "0",
    "marker": "3",
    "sleep_min": "10",
    "sleep_max": "20",
    "outdir": _default_outdir(),
    "keep_vtt": False,
    "english_labels": True,
    "backup": True,
    "merge": True,
    "notebooklm": True,
    "nlm_words": "480000",
    "auto_open": False,
    "simulate": False,
}


# ============================================================================ helpers
def fmt_secs(secs):
    secs = int(max(0, secs))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
BOX_RE = re.compile(r"[\u2500-\u257f\u2580-\u259f\u2800-\u28ff]+")  # box drawing, blocks, braille spinners


def clean_line(line):
    """Strip ANSI codes and Rich box/spinner characters, collapse spaces."""
    line = ANSI_RE.sub("", line)
    line = BOX_RE.sub(" ", line)
    return re.sub(r"[ \t]{2,}", "  ", line).rstrip()


def load_settings():
    data = dict(DEFAULTS)
    try:
        saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return data
    if not isinstance(saved, dict):
        return data
    for key, default in DEFAULTS.items():
        if key in saved and saved[key] is not None:
            val = saved[key]
            data[key] = bool(val) if isinstance(default, bool) else str(val)
    return data


def save_settings(raw):
    data = {k: raw.get(k, v) for k, v in DEFAULTS.items()}
    try:
        SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def open_in_file_manager(path):
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 - local folder chosen by the user
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# ============================================================================ validation
RE_URL = re.compile(r"^https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+$", re.I)
RE_LANG_ITEM = re.compile(r"^[A-Za-z0-9*._-]{1,20}$")


def validate(raw):
    """Check raw form values (strings / bools). Returns (values, None) or (None, error)."""
    url = str(raw.get("url", "")).strip().strip("\"'").strip()
    if not url:
        return None, "Please enter a YouTube channel, playlist or video URL."
    if re.match(r"^(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/", url, re.I):
        url = "https://" + url  # ytrag rejects links without http(s)://
    if not RE_URL.match(url):
        return None, ("The URL doesn't look like a YouTube link. Use a link such as "
                      "https://www.youtube.com/@ChannelName")

    lang_raw = str(raw.get("lang", "")).strip() or "en"
    langs = [p.strip() for p in lang_raw.split(",") if p.strip()]
    if not langs or not all(RE_LANG_ITEM.match(p) for p in langs):
        return None, "Subtitle language must be a code such as en, or a list such as en,es."
    lang = ",".join(langs)

    def num(key, label, lo, hi, kind=int):
        # a field that wasn't sent at all (older form or settings file) uses its default
        text = str(raw[key] if key in raw else DEFAULTS[key]).strip()
        try:
            val = kind(text)
        except ValueError:
            word = "a whole number" if kind is int else "a number"
            return None, f"{label} must be {word} (you entered \"{text}\")."
        if kind is float and not math.isfinite(val):
            return None, f"{label} must be a normal number."
        if not lo <= val <= hi:
            return None, f"{label} must be between {lo} and {hi}."
        return val, None

    out = {"url": url, "lang": lang}
    for key, label, lo, hi, kind in (
        ("volumes", "Target RAG volumes", 1, 1000, int),
        ("override", "Transcripts per volume", 0, 100000, int),
        ("marker", "Source marker interval", 1, 1000, int),
        ("sleep_min", "Minimum wait between videos", 0, 600, float),
        ("sleep_max", "Maximum wait between videos", 0, 600, float),
        ("nlm_words", "Words per NotebookLM file", 1000, NLM_MAX_WORDS, int),
    ):
        val, err = num(key, label, lo, hi, kind)
        if err:
            return None, err
        out[key] = val
    if out["sleep_max"] < out["sleep_min"]:
        return None, "Maximum wait between videos can't be less than the minimum wait."

    outdir = str(raw.get("outdir", "")).strip().strip("\"'")
    if not outdir:
        return None, "Please choose an output folder on your computer."
    path = Path(os.path.expandvars(os.path.expanduser(outdir)))
    if not path.is_absolute():
        return None, "Please enter a full folder path (for example C:\\Users\\you\\Downloads\\ytrag-output)."
    if path.exists() and not path.is_dir():
        return None, "The output path points to a file, not a folder."
    out["outdir"] = str(path)

    for key in ("keep_vtt", "english_labels", "backup", "merge", "notebooklm", "auto_open", "simulate"):
        val = raw.get(key, DEFAULTS[key])
        out[key] = val if isinstance(val, bool) else str(val).lower() in ("1", "true", "yes", "on")
    if out["merge"]:
        out["backup"] = True  # merging restores the earlier transcripts from this backup
    return out, None


# ============================================================================ command
INSTALL_HINT = ("Install it by double-clicking Install-or-update-ytrag.bat (Windows), "
                "or run:  pipx install ytrag")


def console_python():
    """python.exe rather than pythonw.exe, for child processes whose output we read."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        twin = exe.with_name("python.exe")
        if twin.is_file():
            return str(twin)
    return sys.executable


def pipx_bin_dirs():
    """Where pipx puts programs. Right after an install, Windows programs started from
    Explorer often don't see the updated PATH until the next sign-in, so look directly."""
    dirs = []
    if os.environ.get("PIPX_BIN_DIR"):
        dirs.append(Path(os.environ["PIPX_BIN_DIR"]))
    dirs.append(Path.home() / ".local" / "bin")
    return dirs


def resolve_command(simulate=False):
    """Base command that runs ytrag, or None if it can't be found."""
    if simulate:
        return [console_python(), str(FAKE_YTRAG)]
    exe = shutil.which("ytrag")
    if exe:
        return [exe]
    for d in pipx_bin_dirs():
        for name in ("ytrag.exe", "ytrag"):
            if (d / name).is_file():
                return [str(d / name)]
    pipx = shutil.which("pipx")
    if pipx:
        return [pipx, "run", "ytrag"]
    try:
        import importlib.util
        if importlib.util.find_spec("pipx"):
            return [console_python(), "-m", "pipx", "run", "ytrag"]
    except (ImportError, ValueError):
        pass
    return None


def build_command(base_cmd, v):
    cmd = list(base_cmd) + [
        "all", v["url"],
        "--output", v["outdir"],
        "--lang", v["lang"],
        "--target-volumes", str(v["volumes"]),
        "--source-marker-frequency", str(v["marker"]),
        "--keep-raw" if v["keep_vtt"] else "--no-keep-raw",
        "--sleep-interval", _num_str(v["sleep_min"]),
        "--max-sleep-interval", _num_str(v["sleep_max"]),
        "--no-interactive",
    ]
    if v["override"] > 0:
        cmd += ["--per-volume", str(v["override"])]
    return cmd


def _num_str(x):
    return str(int(x)) if float(x).is_integer() else str(x)


def child_env(tmp_dir):
    env = os.environ.copy()
    env.update({
        "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "250",
        "LANGUAGE": "en",  # English messages from tools that are translated
        "TMPDIR": tmp_dir, "TEMP": tmp_dir, "TMP": tmp_dir,
    })
    env.pop("FORCE_COLOR", None)
    return env


def quote_cmd(cmd):
    return " ".join(f'"{c}"' if (" " in c or not c) else c for c in cmd)


# ============================================================================ file system
def _count_lines(path):
    try:
        with open(path, "rb") as fh:
            return sum(1 for ln in fh if ln.strip())
    except OSError:
        return 0


def archive_counts(out_dir):
    """{archive path: number of entries} for every ytrag project in out_dir."""
    res = {}
    try:
        for child in Path(out_dir).iterdir():
            arc = child / ARCHIVE_NAME
            if child.is_dir() and arc.is_file():
                res[str(arc)] = _count_lines(arc)
    except OSError:
        pass
    return res


VTT_LANG_RE = re.compile(r"\.[a-z]{2,3}(?:-[a-z0-9]{2,8})?\.vtt$", re.I)


def scan_folder(out_dir, since=0.0):
    """Look at the output folder. Cheap enough to run every couple of seconds."""
    out = Path(out_dir)
    data = {"vtt_files": 0, "vtt_videos": 0, "clean_md": 0, "volumes": 0,
            "archive": archive_counts(out_dir), "rows": [], "count": 0, "bytes": 0}
    if not out.is_dir():
        return data
    bases = set()
    tmp = out / TMP_DIR_NAME
    if tmp.is_dir():
        for f in tmp.rglob("*.vtt"):
            data["vtt_files"] += 1
            bases.add(VTT_LANG_RE.sub("", f.name).lower())
    data["vtt_videos"] = len(bases)
    rows = []
    for dirpath, dirs, files in os.walk(out):
        dirs[:] = [d for d in dirs if d not in (TMP_DIR_NAME, BACKUP_DIR_NAME)]
        for fn in files:
            fp = os.path.join(dirpath, fn)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if since and st.st_mtime < since - 2:
                continue
            parent = os.path.basename(dirpath)
            if parent == "clean-transcripts" and fn.endswith(".md"):
                data["clean_md"] += 1
            elif parent == "rag-volumes" and fn.endswith(".txt"):
                data["volumes"] += 1
            if fn in (ARCHIVE_NAME, REPORT_NAME):
                continue
            rows.append((os.path.relpath(fp, out), st.st_size, st.st_mtime))
            data["bytes"] += st.st_size
    rows.sort(key=lambda r: r[2], reverse=True)
    data["count"] = len(rows)
    data["rows"] = rows[:MAX_FILE_ROWS]
    return data


def path_key(p):
    """One spelling per folder, so different spellings compare equal (Windows short names
    like RUNNER~1, drive-letter case, links)."""
    try:
        p = Path(p).resolve()
    except OSError:
        p = Path(p).absolute()
    return os.path.normcase(str(p))


def backup_existing(out_dir, keep=5):
    """Copy existing volumes / clean transcripts before ytrag deletes them on a re-run.
    Returns {project folder: backup folder}. Only the newest `keep` backups are kept."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    made = {}
    try:
        projects = [p for p in Path(out_dir).iterdir() if p.is_dir() and p.name.startswith("ytrag-")]
    except OSError:
        return made
    for proj in projects:
        for sub in ("rag-volumes", "clean-transcripts"):
            src = proj / sub
            if src.is_dir() and any(src.iterdir()):
                dst = proj / BACKUP_DIR_NAME / stamp / sub
                shutil.copytree(src, dst, dirs_exist_ok=True)
                made[path_key(proj)] = str(dst.parent)
        root = proj / BACKUP_DIR_NAME
        if root.is_dir():
            old = sorted(d for d in root.iterdir() if d.is_dir())
            for d in old[:-keep] if len(old) > keep else []:
                shutil.rmtree(d, ignore_errors=True)
    return made


# ytrag's volume format (consolidator.create_volumes), reproduced so volumes can be rebuilt
# from clean transcripts without downloading again.
SEPARATOR = "\n\n---\n[FIN DE TRANSCRIPCION]\n---\n\n"
RE_SOURCE_FILE = re.compile(r"^\*\*(?:Archivo fuente|Source file):\*\* (.+?)\s*$", re.M)


def _transcript_base(md_path, text):
    m = RE_SOURCE_FILE.search(text)
    if m:
        name = VTT_LANG_RE.sub("", m.group(1).strip())
        return re.sub(r"\.vtt$", "", name, flags=re.I)
    return md_path.stem


def _channel_name(project_dir, fallback=""):
    try:
        ch = json.loads((Path(project_dir) / "manifest.json").read_text(encoding="utf-8")).get("channel")
        if ch:
            return ch
    except Exception:
        pass
    return fallback or Path(project_dir).name[len("ytrag-"):]


def rebuild_volumes(project_dir, channel, target_volumes, per_volume=0):
    """Write every volume again from all clean transcripts, the same way ytrag does."""
    proj = Path(project_dir)
    clean, vols = proj / "clean-transcripts", proj / "rag-volumes"
    items = []
    for f in clean.glob("*.md"):
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        items.append((_transcript_base(f, text), f.name, text.rstrip("\n")))
    items.sort(key=lambda x: x[0])
    n = len(items)
    vols.mkdir(parents=True, exist_ok=True)
    for stale in vols.glob("*_Vol*.txt"):
        stale.unlink()
    if not n:
        return 0
    per = per_volume or max(1, math.ceil(n / max(1, target_volumes)))
    total = math.ceil(n / per)
    for v in range(total):
        start = v * per
        batch = items[start:start + per]
        parts = [f"=== COLECCIÓN: {channel} ===\n", f"=== VOLUMEN: {v + 1} de {total} ===\n",
                 f"=== CONTENIDO: Transcripciones {start + 1} a {start + len(batch)} ===\n\n"]
        for i, (_base, _name, text) in enumerate(batch):
            parts.append(text)
            if i < len(batch) - 1:
                parts.append(SEPARATOR)
        parts += ["\n\n" + "=" * 60 + "\n", "=== ÍNDICE DE ESTE VOLUMEN ===\n", "=" * 60 + "\n\n",
                  "\n".join(f"{start + i + 1}. {b}" for i, (b, _n, _t) in enumerate(batch)), "\n"]
        (vols / f"{channel}_Vol{v + 1:02d}.txt").write_text("".join(parts), encoding="utf-8")
    try:
        mpath = proj / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.is_file() else {}
        manifest.update({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "channel": channel,
                         "total_transcripts": n, "clean_transcripts": [x[1] for x in items],
                         "volumes": [f"{channel}_Vol{v + 1:02d}.txt" for v in range(total)],
                         "merged_by": f"ytrag GUI {APP_VERSION}"})
        mpath.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return total


def merge_library(project_dir, backup_dir, since, target_volumes, per_volume=0, channel=""):
    """After a re-run: put back the earlier transcripts ytrag deleted, then rebuild all volumes.
    Returns None when there was nothing to merge, else a dict with the numbers."""
    proj = Path(project_dir)
    clean = proj / "clean-transcripts"
    old_dir = Path(backup_dir) / "clean-transcripts"
    if not old_dir.is_dir():
        return None
    clean.mkdir(parents=True, exist_ok=True)

    def changed(f):                       # new or rewritten by ytrag in this run (no file times:
        old = old_dir / f.name            # those are coarse on FAT32 / exFAT drives)
        try:
            return not old.is_file() or old.read_bytes() != f.read_bytes()
        except OSError:
            return True
    new = [f for f in clean.glob("*.md") if changed(f)]
    restored = 0
    for f in old_dir.glob("*.md"):
        target = clean / f.name
        if not target.exists():           # a newer copy of the same video wins
            shutil.copy2(f, target)
            restored += 1
    if not new and not restored:
        return None                       # ytrag changed nothing; leave the library as it is
    ch = _channel_name(proj, channel)
    volumes = rebuild_volumes(proj, ch, target_volumes, per_volume)
    total = len(list(clean.glob("*.md")))
    return {"total": total, "new": len(new), "restored": restored, "volumes": volumes}


ENGLISH_RULES = [
    (re.compile(r"^=== COLECCIÓN: (.*) ===$", re.M), r"=== COLLECTION: \1 ==="),
    (re.compile(r"^=== VOLUMEN: (\d+) de (\d+) ===$", re.M), r"=== VOLUME: \1 of \2 ==="),
    (re.compile(r"^=== CONTENIDO: Transcripciones (\d+) a (\d+) ===$", re.M),
     r"=== CONTENTS: Transcripts \1 to \2 ==="),
    (re.compile(r"^=== ÍNDICE DE ESTE VOLUMEN ===$", re.M), "=== INDEX OF THIS VOLUME ==="),
    (re.compile(r"^\*\*Idioma:\*\* ", re.M), "**Language:** "),
    (re.compile(r"^\*\*Canal:\*\* ", re.M), "**Channel:** "),
    (re.compile(r"^\*\*Fecha:\*\* Sin fecha$", re.M), "**Date:** No date"),
    (re.compile(r"^\*\*Fecha:\*\* ", re.M), "**Date:** "),
    (re.compile(r"^\*\*Archivo fuente:\*\* ", re.M), "**Source file:** "),
    (re.compile(r"^\[Fuente: ", re.M), "[Source: "),
    (re.compile(r"^\[FIN DE TRANSCRIPCION\]$", re.M), "[END OF TRANSCRIPT]"),
]


def english_text(text):
    for rx, repl in ENGLISH_RULES:
        text = rx.sub(repl, text)
    return text


def english_labels(project_dir):
    """Rewrite ytrag's Spanish labels in English. Returns the number of files changed."""
    changed = 0
    proj = Path(project_dir)
    for pattern in ("rag-volumes/*.txt", "clean-transcripts/*.md"):
        for f in proj.glob(pattern):
            try:
                text = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            new = english_text(text)
            if new != text:
                tmp = f.with_suffix(f.suffix + ".tmp")
                tmp.write_text(new, encoding="utf-8")
                os.replace(tmp, f)
                changed += 1
    return changed


# ============================================================================ NotebookLM file
# NotebookLM (Gemini Notebook) accepts sources of up to 500,000 words and 200 MB each
# (support.google.com/notebooklm/answer/16269187). The default stays a little below the
# word limit because NotebookLM may count words slightly differently.
NLM_MAX_WORDS = 500_000
NLM_MAX_BYTES = 200 * 1024 * 1024
NLM_DIR_NAME = "notebooklm"
NLM_SEPARATOR = "\n\n---\n[END OF TRANSCRIPT]\n---\n\n"
RE_LABEL = re.compile(r"^## (.+?)\s*$", re.M)


def find_projects(folder):
    """ytrag-<Channel> folders: the folder itself, or the ones directly inside it."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    if _is_project(folder):
        return [folder]
    return sorted(p for p in folder.iterdir() if p.is_dir() and _is_project(p))


def _is_project(p):
    return ((p / "clean-transcripts").is_dir() or (p / "rag-volumes").is_dir()
            or (p / "manifest.json").is_file() or any(p.glob("*_Vol*.txt")))


def _library_transcripts(proj):
    """[(sort key, label, text)], one per video. Uses clean-transcripts (one file per video);
    falls back to splitting the volume files when there are none."""
    proj = Path(proj)
    items = []
    for f in sorted((proj / "clean-transcripts").glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if text:
            m = RE_LABEL.search(text)
            items.append((_transcript_base(f, text), m.group(1) if m else f.stem, text))
    if items:
        return sorted(items, key=lambda x: x[0])
    vols = sorted(proj.glob("rag-volumes/*_Vol*.txt")) or sorted(proj.glob("*_Vol*.txt"))
    for v in vols:
        try:
            text = v.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        text = re.split(r"\n={60}\n=== (?:ÍNDICE DE ESTE VOLUMEN|INDEX OF THIS VOLUME) ===", text)[0]
        for block in re.split(r"\n*---\n\[(?:FIN DE TRANSCRIPCION|END OF TRANSCRIPT)\]\n---\n*", text):
            start = block.find("\n## ") + 1 if not block.startswith("## ") else 0
            block = block[start:].strip() if "## " in block else ""
            if block:
                m = RE_LABEL.search(block)
                label = m.group(1) if m else f"{v.stem} part {len(items) + 1}"
                items.append((f"{v.name}:{len(items):06d}", label, block))
    return items


def _split_long(label, text, max_words):
    """A single transcript longer than one file: cut it at paragraph breaks."""
    parts, cur, n = [], [], 0
    for para in text.split("\n\n"):
        w = len(para.split())
        if cur and n + w > max_words:
            parts.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(para)
        n += w
    if cur:
        parts.append("\n\n".join(cur))
    total = len(parts)
    return [(f"{label} (part {i + 1} of {total})", p if i == 0 else f"## {label} (continued, part {i + 1} "
             f"of {total})\n\n{p}") for i, p in enumerate(parts)]


def make_notebooklm(project_dir, max_words=480_000, english=True):
    """Combine a channel's transcripts into as few files as NotebookLM allows (one if it fits).
    Writes <project>/notebooklm/<Channel>_NotebookLM[_partNNofMM].txt and returns the details."""
    proj = Path(project_dir)
    max_words = max(1000, min(int(max_words), NLM_MAX_WORDS))
    items = _library_transcripts(proj)
    channel = _channel_name(proj)
    out_dir = proj / NLM_DIR_NAME
    if not items:
        return {"project": str(proj), "channel": channel, "transcripts": 0, "files": [], "words": 0}

    blocks = []  # (label, text, words)
    for _key, label, text in items:
        if english:
            text = english_text(text)
        w = len(text.split())
        if w > max_words - 2000:
            for lab, part in _split_long(label, text, max_words - 2000):
                blocks.append((lab, part, len(part.split())))
        else:
            blocks.append((label, text, w))

    def header(batch, part, total):
        first, last = batch[0][0], batch[-1][0]
        lines = [f"=== {channel}: YouTube transcript library ===",
                 f"=== {len(batch)} transcripts" + (f" | part {part} of {total}" if total > 1 else "") + " ===",
                 f"=== From: {first} ===", f"=== To:   {last} ===", "", "Contents:"]
        lines += [f"{i}. {lab}" for i, (lab, _t, _w) in enumerate(batch, 1)]
        return "\n".join(lines) + "\n\n" + "=" * 60 + "\n\n"

    # Fill each file in date order with running totals; never split a transcript between files.
    # Per transcript: its words, its line in the contents list, and the separator (5 words).
    sep_words, sep_bytes = len(NLM_SEPARATOR.split()), len(NLM_SEPARATOR.encode("utf-8"))
    fixed_words, fixed_bytes = 60, 1000          # header lines (generous)
    files, cur, words, size = [], [], fixed_words, fixed_bytes
    for b in blocks:
        label, text, w = b
        add_w = w + sep_words + len(label.split()) + 1
        add_b = len(text.encode("utf-8")) + sep_bytes + len(label.encode("utf-8")) + 12
        if cur and (words + add_w > max_words or size + add_b > NLM_MAX_BYTES - 1024 * 1024):
            files.append(cur)
            cur, words, size = [], fixed_words, fixed_bytes
        cur.append(b)
        words += add_w
        size += add_b
    if cur:
        files.append(cur)

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*_NotebookLM*.txt"):
        old.unlink()
    safe = sanitize_name(channel)
    written = []
    for i, batch in enumerate(files, 1):
        name = f"{safe}_NotebookLM.txt" if len(files) == 1 else f"{safe}_NotebookLM_part{i:02d}of{len(files):02d}.txt"
        text = header(batch, i, len(files)) + NLM_SEPARATOR.join(t for _l, t, _w in batch) + "\n"
        path = out_dir / name
        path.write_text(text, encoding="utf-8")
        written.append({"path": str(path), "name": name, "transcripts": len(batch),
                        "words": len(text.split()), "bytes": len(text.encode("utf-8"))})
    return {"project": str(proj), "channel": channel, "transcripts": len(items), "files": written,
            "words": sum(f["words"] for f in written), "folder": str(out_dir)}


def sanitize_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:120] or "channel"


def describe_notebooklm(res):
    """Human-readable lines for a make_notebooklm() result."""
    if not res["files"]:
        return [f"{res['channel']}: no transcripts found, so no NotebookLM file was made."]
    n = len(res["files"])
    lines = [f"{res['channel']}: {res['transcripts']} transcripts, {res['words']:,} words -> "
             + ("1 NotebookLM file" if n == 1 else f"{n} NotebookLM files (over the word limit for one)")]
    for f in res["files"]:
        lines.append(f"  - {f['name']}  ({f['transcripts']} transcripts, {f['words']:,} words, "
                     f"{fmt_size(f['bytes'])})")
    lines.append(f"  Folder: {res['folder']}")
    return lines


def make_zip(folder, zip_path):
    folder = Path(folder)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in folder.rglob("*"):
            if f.is_file() and TMP_DIR_NAME not in f.parts and f.name != ARCHIVE_NAME:
                zf.write(f, f.relative_to(folder.parent))
    return zip_path


# ============================================================================ progress tracker
class Tracker:
    """Turns ytrag's console lines and folder scans into progress numbers. Not thread-safe:
    RunSession holds a lock around every call."""

    RE_CHANNEL = re.compile(r"^\s*Channel:\s*(.+?)\s*$")
    RE_VIDEOS = re.compile(r"^\s*Videos:\s*(\d+)")
    RE_BAR = re.compile(r"Downloading subtitles\.\.\..*?(\d+)\s*/\s*(\d+)")
    RE_DOWNLOADED = re.compile(r"^\s*Downloaded:\s*(\d+)\s+subtitle files")
    RE_DL_ERRORS = re.compile(r"^\s*Download errors:\s*(\d+)")
    RE_FAILED_IDS = re.compile(r"^\s*Failed video IDs:\s*(.+)$")
    RE_PROCESSED = re.compile(r"^\s*Processed:\s*(\d+)\s+transcripts")
    RE_PER_VOLUME = re.compile(r"^\s*Transcripts per volume:\s*(\d+)")
    RE_VOLUMES = re.compile(r"^\s*Volumes:\s*(\d+)\s*$")
    RE_DONE = re.compile(r"^\s*Done!\s*Output:\s*(.+?)\s*$")
    RE_NO_NEW = re.compile(r"No new transcripts to process")
    RE_ERROR = re.compile(r"^\s*(?:Error:|ERROR\b|\[error\]|Traceback \(most recent call last\))", re.I)
    RE_USAGE = re.compile(r"No such option|Invalid value for|Missing argument|unexpected extra argument|"
                          r"No such command", re.I)
    RE_WARNING = re.compile(r"^\s*WARNING\b|rate-limited", re.I)

    def __init__(self, values, baseline_archive=None):
        self.v = values
        self.baseline = dict(baseline_archive or {})
        self.stage = 0
        self.total = 0
        self.checked = 0            # videos finished (archive lines added this run)
        self.saved_live = 0         # distinct videos with a subtitle file on disk
        self.reported_files = None  # "Downloaded: N subtitle files"
        self.errors = 0
        self.failed_ids = []
        self.rate_limited = False
        self.processed = None
        self.per_volume = None
        self.volumes_expected = 0
        self.volumes_written = 0
        self.clean_written = 0
        self.channel = ""
        self.project_dir = ""
        self.no_new = False
        self.done_line = False
        self.usage_error = False
        self.files_count = 0
        self.files_bytes = 0
        self.issues = []
        self._issue_keys = set()
        self.last_event = ""
        self.status = "Connecting to YouTube..."
        self.start = time.time()
        self.download_start = 0.0
        self.outcome = None
        self.in_traceback = False
        self.library_total = None   # transcripts in the whole library after a merge

    # ---------------------------------------------------------------- issues
    def add_issue(self, level, text):
        text = text.strip()[:400]
        key = (level, text)
        if not text or key in self._issue_keys:
            return
        self._issue_keys.add(key)
        if len(self.issues) < MAX_ISSUES:
            self.issues.append((time.strftime("%H:%M:%S"), level, text))

    # ---------------------------------------------------------------- stages
    def _set_stage(self, idx):
        if idx > self.stage:
            self.stage = idx
            if idx >= 1 and not self.download_start:
                self.download_start = time.time()
            self.status = {1: "Downloading subtitles...", 2: "Cleaning transcripts...",
                           3: "Writing RAG volumes..."}.get(idx, self.status)

    def _expect_volumes(self):
        if self.processed:
            per = self.per_volume or (self.v["override"] or
                                      max(1, math.ceil(self.processed / max(1, self.v["volumes"]))))
            self.volumes_expected = math.ceil(self.processed / per)

    # ---------------------------------------------------------------- console lines
    def parse_line(self, raw_line):
        line = clean_line(raw_line)
        if not line.strip():
            return
        self.last_event = line.strip()[:140]

        if self.in_traceback:
            # last line of a traceback carries the exception message
            if re.match(r"^\S", line) and not line.startswith("Traceback"):
                self.add_issue("error", line)
                self.in_traceback = False
            return

        m = self.RE_CHANNEL.match(line)
        if m:
            self.channel = m.group(1)
            self.status = f"Channel found: {self.channel}"
            return
        m = self.RE_VIDEOS.match(line)
        if m:
            self.total = int(m.group(1))
            self._set_stage(1)
            self.status = f"Found {self.total} video(s). Downloading subtitles..."
            return
        m = self.RE_BAR.search(line)
        if m:
            done, tot = int(m.group(1)), int(m.group(2))
            if tot:
                self.total = tot
            self.checked = max(self.checked, min(done, self.total or done))
            self._set_stage(2)
            return
        m = self.RE_DOWNLOADED.match(line)
        if m:
            self.reported_files = int(m.group(1))
            self._set_stage(2)
            return
        m = self.RE_DL_ERRORS.match(line)
        if m:
            self.errors = int(m.group(1))
            self._set_stage(2)
            self.add_issue("error", f"{self.errors} video(s) could not be downloaded")
            return
        m = self.RE_FAILED_IDS.match(line)
        if m:
            self.failed_ids = [x.strip() for x in m.group(1).split(",") if x.strip()]
            self.add_issue("info", "Failed video IDs (first 5): " + ", ".join(self.failed_ids))
            return
        m = self.RE_PROCESSED.match(line)
        if m:
            self.processed = int(m.group(1))
            self._expect_volumes()
            self._set_stage(3)
            return
        m = self.RE_PER_VOLUME.match(line)
        if m:
            self.per_volume = int(m.group(1))
            self._expect_volumes()
            return
        m = self.RE_VOLUMES.match(line)
        if m and self.stage >= 3:
            self.volumes_written = int(m.group(1))
            self.volumes_expected = self.volumes_written
            return
        m = self.RE_DONE.match(line)
        if m:
            self.done_line = True
            self.project_dir = m.group(1)
            self.status = "Finishing up..."
            return
        if self.RE_NO_NEW.search(line):
            self.no_new = True
            self._set_stage(2)
            self.add_issue("info", "No new transcripts: every video is already in the download "
                                   "archive or has no subtitles in the chosen language.")
            return
        if self.RE_USAGE.search(line):
            self.usage_error = True
            self.add_issue("error", line.strip() + "  (your ytrag may be too old for these options: "
                                                   "run  pipx upgrade ytrag)")
            return
        if line.lstrip().startswith("Traceback"):
            self.in_traceback = True
            return
        if self.RE_ERROR.match(line):
            self.add_issue("error", line)
            return
        if self.RE_WARNING.search(line):
            if "rate-limited" in line.lower():
                self.rate_limited = True
            self.add_issue("warning", line)

    # ---------------------------------------------------------------- folder scans
    def apply_scan(self, scan):
        checked = sum(max(0, n - self.baseline.get(p, 0)) for p, n in scan["archive"].items())
        if self.stage <= 1:
            if checked > self.checked:
                self.checked = checked
            if scan["vtt_videos"] > self.saved_live:
                self.saved_live = scan["vtt_videos"]
            if (self.checked or scan["vtt_files"]) and self.stage < 1:
                self._set_stage(1)
        if self.total and self.checked > self.total:
            self.checked = self.total
        self.clean_written = max(self.clean_written, scan["clean_md"])
        if self.stage >= 2 and scan["volumes"]:
            self.volumes_written = max(self.volumes_written, min(scan["volumes"], self.volumes_expected or 10 ** 9))
        if not self.channel and len(scan["archive"]) == 1:
            self.channel = Path(next(iter(scan["archive"]))).parent.name[len("ytrag-"):]
        self.files_count = scan["count"]
        self.files_bytes = scan["bytes"]

    # ---------------------------------------------------------------- derived numbers
    def transcripts(self):
        if self.processed is not None:
            return self.processed
        return self.saved_live

    def no_transcript(self):
        """Videos that were checked but produced no transcript (no subtitles in that language)."""
        if self.no_new and self.checked == 0:
            return 0
        # the final "N/M" bar counts failed videos too; the archive does not
        return max(0, self.checked - self.transcripts() - self.errors)

    def view(self, running):
        now = time.time()
        st = self.stage
        stage_pct, stage_txt = None, ""
        if st == 0:
            stage_txt = "Connecting to YouTube and reading the video list..."
        elif st == 1:
            if self.total:
                stage_pct = 100.0 * min(self.checked, self.total) / self.total
                stage_txt = f"{self.checked} of {self.total} videos checked, {self.saved_live} with subtitles"
            else:
                stage_txt = f"{self.checked} video(s) checked"
        elif st == 2:
            stage_txt = "Cleaning subtitle text into paragraphs..."
        elif st == 3:
            if self.volumes_expected:
                stage_pct = 100.0 * min(self.volumes_written, self.volumes_expected) / self.volumes_expected
                stage_txt = f"{self.volumes_written} of {self.volumes_expected} volume files written"
            else:
                stage_txt = "Writing volume files..."
        lo, hi = STAGE_SPAN[min(st, 3)]
        overall = lo + (hi - lo) * (stage_pct or 0) / 100.0
        eta = ""
        if running and st == 1 and self.total and self.download_start and 0 < self.checked < self.total:
            per = (now - self.download_start) / self.checked
            eta = fmt_secs(per * (self.total - self.checked))
        outcome = self.outcome
        if outcome == "COMPLETED":
            overall, stage_pct = 100.0, 100.0
        return {
            "running": running,
            "outcome": outcome,
            "status": self.status,
            "stage": st,
            "stages": STAGES,
            "overall_pct": round(overall, 1),
            "stage_pct": None if stage_pct is None else round(stage_pct, 1),
            "stage_text": stage_txt,
            "eta": eta,
            "elapsed": fmt_secs(now - self.start),
            "channel": self.channel,
            "total": self.total,
            "checked": self.checked,
            "transcripts": self.transcripts(),
            "library": self.library_total if self.library_total is not None else self.transcripts(),
            "notebooklm": [f["name"] for f in getattr(self, "notebooklm", {}).get("files", [])],
            "no_transcript": self.no_transcript(),
            "failed": self.errors,
            "volumes_written": self.volumes_written,
            "volumes_expected": self.volumes_expected,
            "clean_files": self.clean_written,
            "files": self.files_count,
            "bytes": fmt_size(self.files_bytes),
            "last_event": self.last_event,
            "issues": len(self.issues),
            "project_dir": self.project_dir,
        }


# ============================================================================ process runner
class ProcessRunner:
    """Runs a command in a background thread, streams lines, kills the whole process tree."""

    def __init__(self, cmd, cwd, env, on_line, on_exit):
        self.cmd, self.cwd, self.env = cmd, cwd, env
        self.on_line, self.on_exit = on_line, on_exit
        self.proc = None
        self.lock = threading.Lock()
        self.cancelled = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      text=True, bufsize=1, encoding="utf-8", errors="replace",
                      cwd=self.cwd, env=self.env)
            if sys.platform.startswith("win"):
                kw["creationflags"] = subprocess.CREATE_NO_WINDOW
            else:
                kw["start_new_session"] = True
            with self.lock:
                if self.cancelled:
                    self.on_exit(None, "cancelled before start")
                    return
                self.proc = subprocess.Popen(self.cmd, **kw)
            for line in self.proc.stdout:
                self.on_line(line.rstrip("\r\n"))
            rc = self.proc.wait()
            self.on_exit(rc, None)
        except FileNotFoundError:
            self.on_exit(None, "ytrag was not found. " + INSTALL_HINT)
        except Exception as e:  # pragma: no cover - unexpected OS errors
            self.on_exit(None, f"Could not run ytrag: {type(e).__name__}: {e}")

    def cancel(self):
        with self.lock:
            self.cancelled = True
            p = self.proc
        if not p or p.poll() is not None:
            return
        try:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                threading.Timer(4.0, self._force_kill, args=(p,)).start()
        except Exception:
            try:
                p.kill()
            except Exception:
                pass

    @staticmethod
    def _force_kill(p):
        if p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except Exception:
                pass


# ============================================================================ run session
class RunSession:
    """One ytrag run: start it, poll it from any thread, cancel it. Both GUIs use this."""

    def __init__(self, values, base_cmd):
        self.v = values
        self.base_cmd = base_cmd
        self.out_dir = Path(values["outdir"])
        self.tmp_dir = self.out_dir / TMP_DIR_NAME
        self.lock = threading.RLock()
        self.log = deque(maxlen=MAX_LOG_LINES)
        self.seq = 0
        self.tracker = None
        self.runner = None
        self.running = False
        self.finished = False
        self.summary = []
        self.report_path = ""
        self.start_ts = 0.0
        self.end_ts = 0.0
        self.cancel_requested = False
        self.rows = []
        self.backups = {}

    # ---------------------------------------------------------------- logging
    def _log(self, text, kind="out"):
        with self.lock:
            self.seq += 1
            self.log.append((self.seq, kind, text))

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        if self.tmp_dir.exists():
            self._save_partial(self.tmp_dir, note="left over from an earlier run")
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.start_ts = time.time()
        baseline = archive_counts(self.out_dir)
        self.tracker = Tracker(self.v, baseline)
        self.running = True

        if self.v["backup"] and baseline:
            self.backups = backup_existing(self.out_dir)
            if self.backups:
                self._log(f"Backed up the existing library to ytrag-<channel>/{BACKUP_DIR_NAME}/", "info")
                with self.lock:
                    if self.v["merge"]:
                        self.tracker.add_issue(
                            "info", "Updating an existing library: only new videos are downloaded, then "
                                    "they are merged with the earlier transcripts and all volumes are rebuilt.")
                    else:
                        self.tracker.add_issue(
                            "info", "This folder already has ytrag output. Only new videos will be fetched, "
                                    "and with merging off the volumes will hold only those. The previous "
                                    f"volumes were copied to ytrag-<channel>/{BACKUP_DIR_NAME}/.")

        cmd = build_command(self.base_cmd, self.v)
        self._log("$ " + quote_cmd(cmd), "cmd")
        if self.v["simulate"]:
            self._log("SIMULATION MODE: no YouTube access, fake channel data.", "info")
        self.runner = ProcessRunner(cmd, str(self.out_dir), child_env(str(self.tmp_dir)),
                                    self._on_line, self._on_exit)
        self.runner.start()
        threading.Thread(target=self._scan_loop, daemon=True).start()

    def cancel(self):
        if self.running and self.runner:
            self.cancel_requested = True
            with self.lock:
                self.tracker.status = "Cancelling..."
            self.runner.cancel()

    def _on_line(self, line):
        self._log(line)
        with self.lock:
            self.tracker.parse_line(line)

    def _scan_loop(self):
        while self.running:
            self._scan_once()
            for _ in range(int(SCAN_INTERVAL * 10)):
                if not self.running:
                    break
                time.sleep(0.1)

    def _scan_once(self):
        try:
            scan = scan_folder(self.out_dir, self.start_ts)
        except Exception:
            return
        with self.lock:
            self.tracker.apply_scan(scan)
            self.rows = scan["rows"]

    def _on_exit(self, rc, error):
        self._scan_once()  # catch subtitle files before they are cleaned up
        t = self.tracker
        with self.lock:
            if self.cancel_requested:
                outcome = "CANCELLED"
                t.status = "Cancelled."
            elif error:
                outcome = "FAILED"
                t.add_issue("error", error)
                t.status = "Error: " + error
            elif rc == 0 and t.done_line:
                outcome = "COMPLETED"
                t.status = "Done."
            elif rc == 0 and t.no_new:
                outcome = "NOTHING NEW"
                t.status = "Finished: no new transcripts."
            elif rc == 0:
                outcome = "COMPLETED"
                t.status = "Finished."
            else:
                outcome = f"FAILED (exit code {rc})"
                t.status = f"ytrag stopped with exit code {rc}. See the Issues tab."
                if not any(i[1] == "error" for i in t.issues):
                    t.add_issue("error", f"ytrag exited with code {rc}: {t.last_event}")
        self._log({"CANCELLED": "--- Cancelled by user ---"}.get(
            outcome, f"--- {outcome.title()} ---"), "info")
        try:
            self._postprocess(outcome)
        except Exception as e:
            self._log(f"(post-processing error: {type(e).__name__}: {e})", "info")
        with self.lock:
            t.outcome = outcome
            if outcome == "COMPLETED":
                t.stage = len(STAGES)
            self.end_ts = time.time()
            self.running = False
        self._scan_once()
        with self.lock:
            self.finished = True

    # ---------------------------------------------------------------- after the run
    def _project_dir(self):
        t = self.tracker
        if t.project_dir and Path(t.project_dir).is_dir():
            return Path(t.project_dir)
        cands = [p for p in self.out_dir.glob("ytrag-*") if p.is_dir()]
        if t.channel:
            named = [p for p in cands if p.name == f"ytrag-{t.channel}"]
            if named:
                return named[0]
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return cands[0] if cands and cands[0].stat().st_mtime >= self.start_ts - 2 else None

    def _save_partial(self, tmp, note):
        vtts = list(Path(tmp).rglob("*.vtt"))
        dest = None
        if vtts:
            dest = self.out_dir / f"ytrag-partial-subtitles-{time.strftime('%Y%m%d-%H%M%S')}"
            dest.mkdir(parents=True, exist_ok=True)
            for f in vtts:
                shutil.move(str(f), str(dest / f.name))
            self._log(f"Saved {len(vtts)} subtitle file(s) {note} to {dest}", "info")
        shutil.rmtree(tmp, ignore_errors=True)
        return dest, len(vtts)

    def _postprocess(self, outcome):
        t = self.tracker
        proj = self._project_dir()
        if proj and not t.project_dir:
            t.project_dir = str(proj)

        if outcome != "COMPLETED":
            dest, n = self._save_partial(self.tmp_dir, "downloaded before the run stopped")
            if dest:
                ch = t.channel or "<Channel name>"
                with self.lock:
                    t.add_issue("warning", f"{n} subtitle file(s) were saved to {dest.name}. ytrag already marked "
                                           "those videos as done, so build volumes from them with:  ytrag rebuild "
                                           f"\"{dest}\" \"{ch}\" --output \"{self.out_dir}\"")
        else:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)

        if proj and self.v["merge"] and self.backups.get(path_key(proj)):
            with self.lock:
                t.status = "Merging with earlier runs..."
            res = merge_library(proj, self.backups[path_key(proj)], self.start_ts, self.v["volumes"],
                                self.v["override"], t.channel)
            if res:
                self._log(f"Merged: {res['new']} new + {res['restored']} earlier transcripts = "
                          f"{res['total']} in the library, written as {res['volumes']} volume file(s).", "info")
                with self.lock:
                    t.library_total = res["total"]
                    t.volumes_written = t.volumes_expected = res["volumes"]
                    t.merged = res

        if proj and self.v["english_labels"]:
            n = english_labels(proj)
            if n:
                self._log(f"English labels written in {n} file(s).", "info")

        if proj and self.v.get("notebooklm"):
            try:
                res = make_notebooklm(proj, self.v.get("nlm_words", 480_000), self.v["english_labels"])
                if res["files"]:
                    with self.lock:
                        t.notebooklm = res
                    for ln in describe_notebooklm(res):
                        self._log(ln, "info")
            except Exception as e:
                self._log(f"(Could not make the NotebookLM file: {type(e).__name__}: {e})", "info")

        self.summary = self._build_summary(outcome, proj)
        target = proj or self.out_dir
        report = Path(target) / REPORT_NAME
        try:
            report.write_text("\n".join(self.summary) + "\n", encoding="utf-8")
            self.report_path = str(report)
            self.summary.append(f"Report saved to: {report}")
        except OSError as e:
            self.summary.append(f"(Could not write the report file: {e})")
        for ln in self.summary:
            self._log(ln, "summary")
        if outcome == "COMPLETED" and self.v["auto_open"]:
            try:
                open_in_file_manager(str(target))
            except Exception:
                pass

    def _build_summary(self, outcome, proj):
        t = self.tracker
        scan = scan_folder(self.out_dir, self.start_ts)
        words = 0
        if proj:
            for f in list(Path(proj).glob("rag-volumes/*.txt"))[:2000]:
                try:
                    if f.stat().st_mtime >= self.start_ts - 2:
                        words += len(f.read_text(encoding="utf-8", errors="replace").split())
                except OSError:
                    pass
        n_err = sum(1 for i in t.issues if i[1] == "error")
        n_warn = sum(1 for i in t.issues if i[1] == "warning")
        L = ["=" * 64, f"RUN SUMMARY - {outcome}", "=" * 64]
        L.append(f"Channel URL          : {self.v['url']}")
        L.append(f"Channel              : {t.channel or 'unknown'}")
        L.append(f"Duration             : {fmt_secs(time.time() - self.start_ts)}")
        L.append(f"Videos on channel    : {t.total or 'unknown'}")
        L.append(f"Videos checked       : {t.checked}")
        L.append(f"Transcripts saved    : {t.transcripts()}")
        L.append(f"No transcript        : {t.no_transcript()}  (no subtitles in '{self.v['lang']}')")
        L.append(f"Failed               : {t.errors}")
        merged = getattr(t, "merged", None)
        if merged:
            L.append(f"Library after merge  : {merged['total']} transcripts  ({merged['new']} new + "
                     f"{merged['restored']} from earlier runs)")
        vol = (f"{t.volumes_written}" + (f" of {t.volumes_expected}" if t.volumes_expected else ""))
        L.append(f"Volume files         : {vol}")
        nlm = getattr(t, "notebooklm", None)
        if nlm and nlm["files"]:
            n = len(nlm["files"])
            L.append(f"NotebookLM file(s)   : {n}  ({nlm['words']:,} words, in {NLM_DIR_NAME}"
                     f"{os.sep})" + ("" if n == 1 else "  - split: over the word limit for one file"))
        L.append(f"Language / labels    : {self.v['lang']} / "
                 f"{'English' if self.v['english_labels'] else 'Spanish (ytrag default)'}")
        L.append(f"Files written        : {scan['count']}  ({fmt_size(scan['bytes'])})")
        if words:
            L.append(f"Words in volumes     : about {words:,}")
        L.append(f"Errors / warnings    : {n_err} / {n_warn}")
        L.append(f"Output folder        : {proj or self.out_dir}")
        vols = [r for r in scan["rows"] if r[0].replace("\\", "/").split("/")[-2:-1] == ["rag-volumes"]]
        if vols:
            L.append("")
            L.append("Volume files:")
            for name, size, _ in sorted(vols)[:20]:
                L.append(f"  - {name}  ({fmt_size(size)})")
            if len(vols) > 20:
                L.append(f"  ... and {len(vols) - 20} more")
        if t.issues:
            L.append("")
            L.append(f"Issues ({len(t.issues)}), first 25:")
            for ts, level, msg in t.issues[:25]:
                L.append(f"  [{ts}] {level.upper():8s} {msg}")
        L.append("=" * 64)
        return L

    # ---------------------------------------------------------------- polling
    def poll(self, since=0):
        with self.lock:
            view = self.tracker.view(self.running) if self.tracker else {}
            if self.end_ts and self.tracker:
                view["elapsed"] = fmt_secs(self.end_ts - self.start_ts)
            lines = [entry for entry in self.log if entry[0] > since]
            return {
                "view": view,
                "log": lines,
                "seq": self.seq,
                "issues": list(self.tracker.issues) if self.tracker else [],
                "rows": list(self.rows),
                "finished": self.finished,
                "report": self.report_path,
                "out_dir": str(self.out_dir),
            }
