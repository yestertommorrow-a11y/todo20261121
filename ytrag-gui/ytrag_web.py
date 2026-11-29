"""
ytrag_web.py - browser (HTML) version of the ytrag GUI.

    py ytrag_web.py              starts a small server on this computer and opens your browser
    py ytrag_web.py --simulate   same, with Simulation mode ticked (offline fake channel)
    options: --port 8765  --no-browser

Why a local server? A web page can't run programs or write to folders by itself, so
this script runs ytrag for the page and saves the output to the folder you choose on
your own drive. The server listens only on 127.0.0.1 (this computer). Every request
must carry a random token that is built into the page when it is served, so other
websites open in your browser can't use it.

Files: ytrag_web.html (the page), ytrag_core.py (shared logic), fake_ytrag.py (simulation).
"""

import argparse
import json
import mimetypes
import os
import secrets
import string
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ytrag_core as core  # noqa: E402

HTML_PATH = core.HERE / "ytrag_web.html"
TOKEN = secrets.token_urlsafe(24)
STATE = {"session": None, "simulate_default": False, "port": 8765, "nlm_roots": []}
STATE_LOCK = threading.RLock()  # re-entrant: helpers that take it may call each other

PICK_FOLDER_SCRIPT = r"""
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw()
try: r.attributes('-topmost', True)
except Exception: pass
p = filedialog.askdirectory(initialdir=sys.argv[1] if len(sys.argv) > 1 else None,
                            title='Choose where to save the ytrag output')
sys.stdout.write(p or '')
"""


def list_dirs(path_text):
    """Folder browser data for the page (works even where no native dialog is available)."""
    roots = []
    if sys.platform.startswith("win"):
        roots = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    else:
        roots = ["/"]
    home = str(Path.home())
    p = Path(os.path.expanduser(path_text or home))
    if not p.is_absolute():
        p = Path(home)
    while not p.is_dir() and p.parent != p:
        p = p.parent
    if not p.is_dir():
        p = Path(home)
    dirs = []
    try:
        for c in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            try:
                if c.is_dir() and not c.name.startswith((".", "$")):
                    dirs.append(c.name)
            except OSError:
                continue
    except OSError as e:
        return {"path": str(p), "parent": str(p.parent), "dirs": [], "roots": roots, "home": home,
                "error": f"Can't open this folder: {e.strerror or e}"}
    quick = [q for q in (home, str(Path(home) / "Downloads"), str(Path(home) / "Documents"),
                         str(Path(home) / "Desktop")) if Path(q).is_dir()]
    return {"path": str(p), "parent": str(p.parent) if p.parent != p else "", "dirs": dirs[:1000],
            "roots": roots, "home": home, "quick": quick}


def pick_folder_native(initial):
    try:
        res = subprocess.run([core.console_python(), "-c", PICK_FOLDER_SCRIPT, initial or str(Path.home())],
                             capture_output=True, text=True, timeout=600,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return None, f"The folder window could not be opened ({e}). Use Browse in the page instead."
    if res.returncode != 0:
        return None, "The folder window is not available here. Use the folder list instead."
    return res.stdout.strip(), None


def ytrag_info(simulate):
    base = core.resolve_command(simulate)
    if not base:
        return {"found": False, "text": "ytrag was not found on this computer.\n\n"
                                        + core.INSTALL_HINT + "\nthen restart ytrag_web.py."}
    out = []
    for args in (["--version"], ["all", "--help"]):
        out.append("$ " + core.quote_cmd(base + args))
        try:
            res = subprocess.run(base + args, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                                 env=core.child_env(str(Path.home())),
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out += [core.clean_line(x) for x in ((res.stdout or "") + (res.stderr or "")).splitlines()]
        except Exception as e:
            out.append(f"Could not run ytrag: {e}")
    return {"found": True, "text": "\n".join(out)}


class Handler(BaseHTTPRequestHandler):
    server_version = "ytrag-web"

    def log_message(self, *_a):  # keep the console quiet
        pass

    # ---------------------------------------------------------------- plumbing
    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _token_ok(self, query):
        tok = self.headers.get("X-Ytrag-Token") or (query.get("token") or [""])[0]
        return secrets.compare_digest(tok, TOKEN)

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, name, ctype=None):
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header("Content-Type", ctype or mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(1 << 16)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def _session(self):
        with STATE_LOCK:
            return STATE["session"]

    def _output_root(self):
        s = self._session()
        if s:
            return s.out_dir
        return Path(core.load_settings()["outdir"])

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "Forbidden host"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            html = HTML_PATH.read_text(encoding="utf-8")
            html = html.replace("__YTRAG_TOKEN__", TOKEN)
            return self._send(200, html, "text/html; charset=utf-8",
                              {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                          "script-src 'self' 'unsafe-inline'; img-src 'self' data:"})
        if u.path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if not u.path.startswith("/api/"):
            return self._send(404, {"error": "Not found"})
        if not self._token_ok(q):
            return self._send(403, {"error": "Missing or wrong token. Reload the page."})

        if u.path == "/api/config":
            data = core.load_settings()
            if STATE["simulate_default"]:
                data["simulate"] = True
            return self._send(200, {
                "settings": data, "defaults": core.DEFAULTS, "stages": core.STAGES,
                "ytrag_found": core.resolve_command(False) is not None,
                "platform": sys.platform, "home": str(Path.home()), "version": core.APP_VERSION})
        if u.path == "/api/state":
            s = self._session()
            if not s:
                return self._send(200, {"idle": True})
            since = int((q.get("since") or ["0"])[0] or 0)
            data = s.poll(since)
            data["rows"] = [[n, core.fmt_size(sz), time.strftime("%Y-%m-%d %H:%M", time.localtime(m))]
                            for n, sz, m in data["rows"][:300]]
            return self._send(200, data)
        if u.path == "/api/list-dirs":
            return self._send(200, list_dirs((q.get("path") or [""])[0]))
        if u.path == "/api/ytrag-info":
            sim = (q.get("simulate") or ["0"])[0] == "1"
            return self._send(200, ytrag_info(sim))
        if u.path == "/api/files":
            root = Path((q.get("path") or [""])[0] or self._output_root())
            if not root.is_dir():
                return self._send(200, {"rows": [], "path": str(root)})
            rows = core.scan_folder(root, 0)["rows"]
            return self._send(200, {"path": str(root), "rows": [
                [n, core.fmt_size(sz), time.strftime("%Y-%m-%d %H:%M", time.localtime(m))] for n, sz, m in rows[:300]]})
        if u.path == "/api/download":
            return self._download(q)
        if u.path == "/api/zip":
            return self._zip()
        return self._send(404, {"error": "Unknown API call"})

    def _download(self, q):
        """Only files inside the output folder, or a folder combined for NotebookLM, are served."""
        rel = (q.get("path") or [""])[0]
        output_root = self._output_root().resolve()      # takes STATE_LOCK itself: not inside it
        with STATE_LOCK:
            roots = [output_root] + [Path(r) for r in STATE["nlm_roots"]]
        for root in roots:
            target = (root / rel).resolve()
            if root in target.parents and target.is_file():
                return self._send_file(target, target.name)
        return self._send(404, {"error": "File not found in the output folder"})

    def _zip(self):
        s = self._session()
        if not s or not s.finished:
            return self._send(409, {"error": "Run ytrag first; the ZIP is made from the finished output."})
        proj = Path(s.tracker.project_dir) if s.tracker.project_dir else None
        if not proj or not proj.is_dir():
            return self._send(404, {"error": "No ytrag output folder was found for this run."})
        fd, tmp = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        try:
            core.make_zip(proj, tmp)
            return self._send_file(tmp, proj.name + ".zip", "application/zip")
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _notebooklm(self, body):
        s = self._session()
        if s and s.running:
            return self._send(409, {"error": "Wait for the current run to finish first."})
        folder = str(body.get("path") or "").strip().strip("\"'")
        if not folder or not Path(os.path.expanduser(folder)).is_absolute():
            return self._send(400, {"error": "Put the output folder (full path) in 'Save output to' first."})
        folder = Path(os.path.expanduser(folder))
        try:
            max_words = int(str(body.get("nlm_words", "480000")).strip())
        except ValueError:
            max_words = 0
        if not 1000 <= max_words <= core.NLM_MAX_WORDS:
            return self._send(400, {"error": f"Words per NotebookLM file must be between 1000 and "
                                             f"{core.NLM_MAX_WORDS:,}."})
        projects = core.find_projects(folder)
        if not projects:
            return self._send(400, {"error": f"No ytrag output found in {folder}. Choose the output folder "
                                             "(or a ytrag-<Channel> folder) in 'Save output to'."})
        english = body.get("english_labels", True) not in (False, "false", "0")
        root = folder.resolve()
        with STATE_LOCK:
            if str(root) not in STATE["nlm_roots"]:
                STATE["nlm_roots"] = (STATE["nlm_roots"] + [str(root)])[-10:]
        results, lines = [], []
        for proj in projects:
            res = core.make_notebooklm(proj, max_words, english)
            lines += core.describe_notebooklm(res)
            for f in res["files"]:
                f["size"] = core.fmt_size(f["bytes"])
                p = Path(f["path"]).resolve()
                f["rel"] = str(p.relative_to(root)) if root in p.parents else ""
            results.append(res)
        return self._send(200, {"results": results, "lines": lines})

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"error": "Forbidden host"})
        u = urlparse(self.path)
        if not self._token_ok({}):
            return self._send(403, {"error": "Missing or wrong token. Reload the page."})
        body = self._body()

        if u.path == "/api/start":
            with STATE_LOCK:
                cur = STATE["session"]
                if cur and cur.running:
                    return self._send(409, {"error": "A run is already in progress."})
                values, err = core.validate(body)
                if err:
                    return self._send(400, {"error": err})
                base = core.resolve_command(values["simulate"])
                if not base:
                    return self._send(400, {"error": "ytrag was not found on this computer. " + core.INSTALL_HINT
                                                     + " - or tick Simulation mode to test offline."})
                core.save_settings({**body, "url": values["url"], "outdir": values["outdir"]})
                s = core.RunSession(values, base)
                try:
                    s.start()
                except OSError as e:
                    return self._send(400, {"error": f"Could not use the output folder: {e}"})
                STATE["session"] = s
            return self._send(200, {"ok": True, "values": values})
        if u.path == "/api/cancel":
            s = self._session()
            if s and s.running:
                s.cancel()
                return self._send(200, {"ok": True})
            return self._send(200, {"ok": False, "error": "Nothing is running."})
        if u.path == "/api/validate":
            values, err = core.validate(body)
            return self._send(200, {"ok": not err, "error": err, "values": values})
        if u.path == "/api/notebooklm":
            return self._notebooklm(body)
        if u.path == "/api/save-settings":
            core.save_settings(body)
            return self._send(200, {"ok": True})
        if u.path == "/api/pick-folder":
            path, err = pick_folder_native(body.get("initial", ""))
            return self._send(200, {"path": path, "error": err})
        if u.path == "/api/open-folder":
            s = self._session()
            path = body.get("path") or (s.tracker.project_dir if s and s.tracker and s.tracker.project_dir
                                        else str(self._output_root()))
            if not Path(path).is_dir():
                return self._send(200, {"ok": False, "error": "That folder doesn't exist yet."})
            try:
                core.open_in_file_manager(path)
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(200, {"ok": False, "error": str(e)})
        return self._send(404, {"error": "Unknown API call"})


def main():
    ap = argparse.ArgumentParser(description="Browser GUI for ytrag (runs locally)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--simulate", action="store_true", help="start with Simulation mode ticked")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    args = ap.parse_args()
    STATE["simulate_default"] = args.simulate

    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if not server:
        sys.exit(f"No free port between {args.port} and {args.port + 19}.")
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"ytrag web GUI {core.APP_VERSION} running at {url}")
    print("Keep this window open while you use the page. Press Ctrl+C to stop.")
    sys.stdout.flush()
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        s = STATE["session"]
        if s and s.running:
            print("Stopping the running ytrag job...")
            s.cancel()
            deadline = time.time() + 8
            while not s.finished and time.time() < deadline:
                time.sleep(0.1)
        server.server_close()


if __name__ == "__main__":
    main()
