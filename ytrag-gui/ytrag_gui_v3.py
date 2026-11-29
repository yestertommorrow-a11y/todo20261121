"""
ytrag_gui_v3.py - desktop (Tkinter) app for ytrag: YouTube transcripts -> RAG-ready volumes.

Usage:   py ytrag_gui_v3.py            (Windows)
         python3 ytrag_gui_v3.py       (macOS / Linux)
         add  --simulate  to try it offline with a fake channel

Needs:   ytrag 2.3 or newer, installed with  pipx install ytrag  (or pip), and
         ytrag_core.py + fake_ytrag.py in the same folder as this file.

Fixes compared with v2 (see README.md for the full list):
  * Settings now actually reach ytrag. v2 piped answers to ytrag's questions, but ytrag
    only asks them in a real terminal, so language, volume count, VTT and marker
    settings were silently ignored. They are now passed as command-line options.
  * The subtitle language is English ("en") unless you change it. With no language
    given, ytrag falls back to the channel's language, or Spanish ("es") when it asks.
  * ytrag writes Spanish labels into the files ([FIN DE TRANSCRIPCION], [Fuente: ...],
    Idioma/Canal/Fecha). "English labels" rewrites them in English.
  * Progress works: ytrag prints no per-video progress when not in a terminal, and
    downloads into a system temp folder the v2 folder watcher never saw. Progress
    now comes from the download archive and a temp folder inside your output folder.
  * Cancelling no longer loses work: subtitles downloaded before a cancel are kept.
  * Re-runs no longer silently replace your volumes: old ones are backed up first.
"""

import argparse
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, scrolledtext

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ytrag_core as core  # noqa: E402

POLL_MS = 150


class YtragGUI:
    def __init__(self, root, simulate=False):
        self.root = root
        self.root.title(f"ytrag GUI {core.APP_VERSION} - YouTube Transcript Collator")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(980, sw - 60), min(900, sh - 90)
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        self.root.minsize(760, 600)

        self.session = None
        self.log_seq = 0
        self.issues_shown = 0
        self.rows_sig = None
        self.finished_handled = True
        self.side_q = queue.Queue()
        self.last_files_refresh = 0.0

        base = tkfont.nametofont("TkDefaultFont")
        self.bold = base.copy()
        self.bold.configure(weight="bold")
        self.bigbold = base.copy()
        self.bigbold.configure(weight="bold", size=base.cget("size") + 1)

        self._build_ui()
        self._load_settings(simulate)
        self._render_stages(-1)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_id = self.root.after(POLL_MS, self._poll)

    # ================================================================ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 4}
        self.inputs = []

        top = ttk.LabelFrame(self.root, text="YouTube link")
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Channel, playlist or video URL:").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        self.url_var = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.url_var, width=60)
        e.grid(row=0, column=1, sticky="ew", padx=8, pady=6)
        e.bind("<Return>", lambda _e: self._start())
        self.url_entry = e
        self.inputs.append(e)
        b = ttk.Button(top, text="Paste", command=self._paste_url)
        b.grid(row=0, column=2, padx=(0, 8))
        self.inputs.append(b)
        top.columnconfigure(1, weight=1)

        opts = ttk.LabelFrame(self.root, text="Settings")
        opts.pack(fill="x", **pad)
        self.vars = {}

        def field(row, col, key, label, width, hint=""):
            ttk.Label(opts, text=label).grid(row=row, column=col, sticky="w", padx=8, pady=3)
            var = tk.StringVar()
            ent = ttk.Entry(opts, textvariable=var, width=width)
            ent.grid(row=row, column=col + 1, sticky="w", padx=8, pady=3)
            if hint:
                ttk.Label(opts, text=hint, foreground="#666666").grid(
                    row=row, column=col + 2, sticky="w", padx=(0, 8))
            self.vars[key] = var
            self.inputs.append(ent)
            return ent

        field(0, 0, "lang", "Subtitle language:", 10, "en, or en,es")
        field(0, 3, "volumes", "Target RAG volumes:", 8, "50 for NotebookLM")
        field(1, 0, "override", "Transcripts per volume:", 10, "0 = automatic")
        field(1, 3, "marker", "Source marker every N paragraphs:", 8)
        field(2, 0, "sleep_min", "Wait between videos, min (s):", 10)
        field(2, 3, "sleep_max", "Wait between videos, max (s):", 8)
        ttk.Label(opts, text="Shorter waits are faster, but YouTube may then block downloads for a while.",
                  foreground="#666666").grid(row=3, column=0, columnspan=6, sticky="w", padx=8)

        for row, items in ((4, (("keep_vtt", "Keep raw VTT files"),
                                ("english_labels", "English labels in output files"),
                                ("backup", "Back up previous volumes before re-running"))),
                           (5, (("merge", "Merge new videos into the existing library"),
                                ("auto_open", "Open output folder when finished"),
                                ("simulate", "Simulation mode (offline test)")))):
            checks = ttk.Frame(opts)
            checks.grid(row=row, column=0, columnspan=6, sticky="w", padx=4, pady=(2, 0))
            for key, text in items:
                var = tk.BooleanVar()
                cb = ttk.Checkbutton(checks, text=text, variable=var)
                cb.pack(side="left", padx=4)
                self.vars[key] = var
                self.inputs.append(cb)

        nlm = ttk.Frame(opts)
        nlm.grid(row=7, column=0, columnspan=6, sticky="w", padx=4, pady=(0, 6))
        self.vars["notebooklm"] = tk.BooleanVar()
        cb = ttk.Checkbutton(nlm, text="Make a NotebookLM file after each run, at most",
                             variable=self.vars["notebooklm"])
        cb.pack(side="left", padx=4)
        self.vars["nlm_words"] = tk.StringVar()
        ne = ttk.Entry(nlm, textvariable=self.vars["nlm_words"], width=9)
        ne.pack(side="left")
        ttk.Label(nlm, text="words per file (NotebookLM's limit: 500,000; split only if over)",
                  foreground="#666666").pack(side="left", padx=6)
        self.inputs += [cb, ne]

        ttk.Label(opts, text="Save output to folder:").grid(row=6, column=0, sticky="w", padx=8, pady=(6, 6))
        self.vars["outdir"] = tk.StringVar()
        oe = ttk.Entry(opts, textvariable=self.vars["outdir"])
        oe.grid(row=6, column=1, columnspan=4, sticky="ew", padx=8, pady=(6, 6))
        ob = ttk.Button(opts, text="Browse...", command=self._choose_dir)
        ob.grid(row=6, column=5, sticky="w", padx=8, pady=(6, 6))
        self.inputs += [oe, ob]
        opts.columnconfigure(2, weight=1)
        opts.columnconfigure(5, weight=1)

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        self.start_btn = ttk.Button(btns, text="▶ Start", command=self._start)
        self.start_btn.pack(side="left", padx=4)
        self.cancel_btn = ttk.Button(btns, text="■ Cancel", command=self._cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=4)
        ttk.Button(btns, text="Open Output Folder", command=self._open_folder).pack(side="left", padx=4)
        ttk.Button(btns, text="Save Log...", command=self._save_log).pack(side="left", padx=4)
        self.nlm_btn = ttk.Button(btns, text="Make NotebookLM file...", command=self._make_notebooklm)
        self.nlm_btn.pack(side="left", padx=4)
        self.inputs.append(self.nlm_btn)
        self.check_btn = ttk.Button(btns, text="Check ytrag", command=self._check_ytrag)
        self.check_btn.pack(side="left", padx=4)
        self.inputs.append(self.check_btn)

        prog = ttk.LabelFrame(self.root, text="Progress")
        prog.pack(fill="x", **pad)
        row = ttk.Frame(prog)
        row.pack(fill="x", padx=8, pady=(6, 2))
        self.stage_labels = []
        for _ in core.STAGES:
            lbl = tk.Label(row, text="", anchor="w", padx=4)
            lbl.pack(side="left", padx=(0, 8))
            self.stage_labels.append(lbl)

        self.status_var = tk.StringVar(value="Ready. Enter a YouTube link and press Start.")
        ttk.Label(prog, textvariable=self.status_var, font=self.bigbold).pack(fill="x", padx=8, pady=(4, 2))

        ttk.Label(prog, text="Overall").pack(fill="x", padx=8)
        self.overall_bar = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.overall_bar.pack(fill="x", padx=8, pady=2)
        self.overall_var = tk.StringVar(value="0%")
        ttk.Label(prog, textvariable=self.overall_var).pack(fill="x", padx=8)

        ttk.Label(prog, text="Current step").pack(fill="x", padx=8, pady=(4, 0))
        self.stage_bar = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.stage_bar.pack(fill="x", padx=8, pady=2)
        self.stage_var = tk.StringVar(value="-")
        ttk.Label(prog, textvariable=self.stage_var).pack(fill="x", padx=8)

        ttk.Separator(prog).pack(fill="x", padx=8, pady=4)
        self.stats_var = tk.StringVar(value="")
        ttk.Label(prog, textvariable=self.stats_var).pack(fill="x", padx=8)
        self.event_var = tk.StringVar(value="Last message: -")
        ttk.Label(prog, textvariable=self.event_var, foreground="#555555").pack(fill="x", padx=8)
        self.time_var = tk.StringVar(value="Elapsed: 00:00")
        ttk.Label(prog, textvariable=self.time_var).pack(fill="x", padx=8, pady=(0, 6))

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, **pad)
        log_tab = ttk.Frame(self.nb)
        self.nb.add(log_tab, text="Live Log")
        mono = tkfont.nametofont("TkFixedFont")
        self.log = scrolledtext.ScrolledText(log_tab, height=8, wrap="word", state="disabled", font=mono)
        self.log.pack(fill="both", expand=True, padx=4, pady=4)
        self.log.tag_configure("cmd", foreground="#1565c0")
        self.log.tag_configure("info", foreground="#6a1b9a")
        self.log.tag_configure("summary", foreground="#1b5e20")

        self.issues_tab = ttk.Frame(self.nb)
        self.nb.add(self.issues_tab, text="Issues (0)")
        self.issues_tree = self._tree(self.issues_tab, (("time", "Time", 70, "w"), ("level", "Level", 80, "w"),
                                                        ("message", "Message", 700, "w")))
        self.issues_tree.tag_configure("error", foreground="#c62828")
        self.issues_tree.tag_configure("warning", foreground="#e65100")
        self.issues_tree.tag_configure("info", foreground="#1565c0")

        files_tab = ttk.Frame(self.nb)
        self.nb.add(files_tab, text="Output Files")
        bar = ttk.Frame(files_tab)
        bar.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Button(bar, text="Refresh", command=self._refresh_files).pack(side="left")
        ttk.Label(bar, text="  Double-click a file to open it.", foreground="#666666").pack(side="left")
        self.files_tree = self._tree(files_tab, (("name", "File", 560, "w"), ("size", "Size", 90, "e"),
                                                 ("modified", "Modified", 150, "w")))
        self.files_tree.bind("<Double-1>", self._open_selected_file)
        self._set_stats(None)
        # merging needs the backup of the earlier transcripts, so the two are linked
        self.vars["merge"].trace_add("write", lambda *_: self.vars["merge"].get() and self.vars["backup"].set(True))
        self.vars["backup"].trace_add("write", lambda *_: self.vars["backup"].get() or self.vars["merge"].set(False))

    def _tree(self, parent, cols):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        tree = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings", height=6)
        for key, text, width, anchor in cols:
            tree.heading(key, text=text)
            tree.column(key, width=width, anchor=anchor)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return tree

    # ================================================================ settings
    def _form(self):
        raw = {"url": self.url_var.get()}
        for k, var in self.vars.items():
            raw[k] = var.get()
        return raw

    def _load_settings(self, simulate):
        data = core.load_settings()
        self.url_var.set(data["url"])
        for k, var in self.vars.items():
            var.set(data[k])
        if simulate:
            self.vars["simulate"].set(True)

    # ================================================================ helpers
    def _paste_url(self):
        try:
            self.url_var.set(self.root.clipboard_get().strip())
        except tk.TclError:
            pass

    def _choose_dir(self):
        start = self.vars["outdir"].get().strip()
        while start and not Path(start).is_dir() and Path(start).parent != Path(start):
            start = str(Path(start).parent)
        d = filedialog.askdirectory(initialdir=start or str(Path.home()), title="Choose where to save the output")
        if d:
            self.vars["outdir"].set(str(Path(d)))

    def _current_outdir(self):
        if self.session:
            return str(self.session.out_dir)
        return self.vars["outdir"].get().strip()

    def _open_folder(self):
        path = self._current_outdir()
        if self.session and self.session.tracker and self.session.tracker.project_dir:
            if Path(self.session.tracker.project_dir).is_dir():
                path = self.session.tracker.project_dir
        if not path or not Path(path).is_dir():
            messagebox.showinfo("Not yet", "The output folder doesn't exist yet. It is created when you press Start.")
            return
        try:
            core.open_in_file_manager(path)
        except Exception as e:
            messagebox.showerror("Error", f"Could not open the folder:\n{e}")

    def _open_selected_file(self, _event=None):
        sel = self.files_tree.selection()
        if not sel:
            return
        rel = self.files_tree.item(sel[0], "values")[0]
        path = Path(self._current_outdir()) / rel
        if path.exists():
            try:
                core.open_in_file_manager(str(path))
            except Exception as e:
                messagebox.showerror("Error", f"Could not open the file:\n{e}")

    def _log(self, text, tag="out"):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", (tag,))
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > core.MAX_LOG_LINES:
            self.log.delete("1.0", f"{lines - core.MAX_LOG_LINES + 1}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _save_log(self):
        content = self.log.get("1.0", "end-1c")
        if not content.strip():
            messagebox.showinfo("Nothing to save", "The log is empty.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", initialdir=self._current_outdir() or str(Path.home()),
            initialfile=f"ytrag_log_{time.strftime('%Y%m%d_%H%M%S')}.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if path:
            try:
                Path(path).write_text(content, encoding="utf-8")
            except Exception as e:
                messagebox.showerror("Error", f"Could not save the log:\n{e}")

    def _set_inputs(self, enabled):
        for w in self.inputs:
            try:
                w.configure(state="normal" if enabled else "disabled")
            except tk.TclError:
                pass

    # ================================================================ progress rendering
    def _render_stages(self, idx, all_done=False):
        for i, lbl in enumerate(self.stage_labels):
            name = core.STAGES[i]
            if all_done or (0 <= idx and i < idx):
                lbl.configure(text=f"✓ {name}", fg="#2e7d32", font=tkfont.nametofont("TkDefaultFont"))
            elif i == idx:
                lbl.configure(text=f"▶ {name}", fg="#1565c0", font=self.bold)
            else:
                lbl.configure(text=f"○ {name}", fg="#888888", font=tkfont.nametofont("TkDefaultFont"))

    @staticmethod
    def _bar(bar, pct):
        if pct is None:
            if str(bar.cget("mode")) != "indeterminate":
                bar.configure(mode="indeterminate")
                bar.start(12)
        else:
            if str(bar.cget("mode")) != "determinate":
                bar.stop()
                bar.configure(mode="determinate")
            bar["value"] = pct

    def _set_stats(self, v):
        if not v:
            self.stats_var.set("Videos checked: 0   |   Transcripts: 0   |   No transcript: 0   |   "
                               "Failed: 0   |   Volumes: 0")
            return
        vol = f"{v['volumes_written']}" + (f"/{v['volumes_expected']}" if v["volumes_expected"] else "")
        parts = [f"Videos checked: {v['checked']}" + (f"/{v['total']}" if v["total"] else ""),
                 f"Transcripts: {v['transcripts']}", f"In library: {v['library']}",
                 f"No transcript: {v['no_transcript']}",
                 f"Failed: {v['failed']}", f"Volumes: {vol}", f"Files: {v['files']} ({v['bytes']})"]
        self.stats_var.set("   |   ".join(parts))

    def _render(self, data):
        v = data["view"]
        if not v:
            return
        done = v["outcome"] == "COMPLETED"
        self._render_stages(v["stage"], all_done=done)
        self.status_var.set(v["status"] + (f"   ({v['channel']})" if v["channel"] and v["running"] else ""))
        running = v["running"]
        overall = v["overall_pct"]
        if running and v["stage"] == 0:
            self._bar(self.overall_bar, None)
        else:
            self._bar(self.overall_bar, overall)
        self.overall_var.set(f"{overall:.0f}%" + (f"   -   about {v['eta']} left" if v["eta"] else ""))
        if running:
            self._bar(self.stage_bar, v["stage_pct"])
        else:
            self._bar(self.stage_bar, 100 if done else (v["stage_pct"] or 0))
        self.stage_var.set(v["stage_text"] if running else (v["outcome"] or "").title())
        self._set_stats(v)
        self.event_var.set("Last message: " + (v["last_event"] or "-"))
        self.time_var.set(f"Elapsed: {v['elapsed']}")

        for _seq, kind, text in data["log"]:
            self._log(text, kind)
        self.log_seq = data["seq"]

        issues = data["issues"]
        if len(issues) > self.issues_shown:
            for row in issues[self.issues_shown:]:
                self.issues_tree.insert("", "end", values=row, tags=(row[1],))
            self.issues_shown = len(issues)
            self.issues_tree.yview_moveto(1.0)
            self.nb.tab(self.issues_tab, text=f"Issues ({len(issues)})")

        now = time.time()
        if data["finished"] or now - self.last_files_refresh > 2:
            self.last_files_refresh = now
            self._fill_files(data["rows"])

    def _fill_files(self, rows):
        sig = tuple(rows[:50])
        if sig == self.rows_sig:
            return
        self.rows_sig = sig
        self.files_tree.delete(*self.files_tree.get_children())
        for name, size, mtime in rows:
            self.files_tree.insert("", "end", values=(
                name, core.fmt_size(size), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime))))

    def _refresh_files(self):
        out = self._current_outdir()
        if not out or not Path(out).is_dir():
            return
        since = self.session.start_ts if self.session else 0.0

        def worker():
            self.side_q.put(("rows", core.scan_folder(out, since)["rows"]))
        threading.Thread(target=worker, daemon=True).start()

    # ================================================================ run
    def _start(self):
        if self.session and self.session.running:
            return
        values, err = core.validate(self._form())
        if err:
            messagebox.showerror("Please check your settings", err)
            return
        base = core.resolve_command(values["simulate"])
        if not base:
            messagebox.showerror(
                "ytrag not found",
                "ytrag was not found on this computer.\n\n"
                "Double-click Install-or-update-ytrag.bat in this folder (Windows),\n"
                "or run:  pipx install ytrag\nthen restart this app.\n\n"
                "Or tick 'Simulation mode' to try the app offline.")
            return
        self.url_var.set(values["url"])
        self.vars["outdir"].set(values["outdir"])
        core.save_settings(self._form())

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.issues_tree.delete(*self.issues_tree.get_children())
        self.files_tree.delete(*self.files_tree.get_children())
        self.issues_shown, self.log_seq, self.rows_sig = 0, 0, None
        self.nb.tab(self.issues_tab, text="Issues (0)")
        self.nb.select(0)

        self.session = core.RunSession(values, base)
        try:
            self.session.start()
        except OSError as e:
            messagebox.showerror("Output folder", f"Could not use the output folder:\n{e}")
            self.session = None
            return
        self.finished_handled = False
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self._set_inputs(False)

    def _cancel(self):
        if self.session and self.session.running:
            self.session.cancel()
            self.cancel_btn.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                kind, payload = self.side_q.get_nowait()
                if kind == "log":
                    self._log(payload, "info")
                elif kind == "rows":
                    self.rows_sig = None
                    self._fill_files(payload)
                elif kind == "check_done":
                    self.check_btn.configure(state="normal")
                elif kind == "nlm_done":
                    self._notebooklm_done(payload)
        except queue.Empty:
            pass
        if self.session:
            data = self.session.poll(self.log_seq)
            self._render(data)
            if data["finished"] and not self.finished_handled:
                self.finished_handled = True
                self.start_btn.configure(state="normal")
                self.cancel_btn.configure(state="disabled")
                self._set_inputs(True)
                if data["view"].get("outcome") != "COMPLETED":
                    self.root.bell()
        self._poll_id = self.root.after(POLL_MS, self._poll)

    def stop_polling(self):
        """Stop the update timer so it doesn't fire after the window is gone."""
        if self._poll_id:
            self.root.after_cancel(self._poll_id)
            self._poll_id = None

    # ================================================================ check ytrag
    # ================================================================ NotebookLM file
    def _make_notebooklm(self, folder=None):
        """Combine an existing output folder into NotebookLM-sized file(s)."""
        try:
            max_words = int(self.vars["nlm_words"].get().strip())
        except ValueError:
            max_words = 0
        if not 1000 <= max_words <= core.NLM_MAX_WORDS:
            messagebox.showerror("Please check your settings",
                                 f"Words per NotebookLM file must be between 1000 and {core.NLM_MAX_WORDS:,}.")
            return
        if folder is None:
            start = self._current_outdir() or str(Path.home())
            while start and not Path(start).is_dir() and Path(start).parent != Path(start):
                start = str(Path(start).parent)
            folder = filedialog.askdirectory(
                initialdir=start, title="Choose a ytrag-<Channel> folder, or the folder that holds them")
            if not folder:
                return
        projects = core.find_projects(folder)
        if not projects:
            messagebox.showinfo("No ytrag output here",
                                "That folder has no ytrag output.\n\nChoose a ytrag-<Channel> folder, "
                                "or the folder that contains them.")
            return
        self.nlm_btn.configure(state="disabled")
        self.nb.select(0)
        english = self.vars["english_labels"].get()

        def worker():
            results = []
            for proj in projects:
                try:
                    results.append(core.make_notebooklm(proj, max_words, english))
                except Exception as e:
                    results.append({"error": f"{proj.name}: {type(e).__name__}: {e}"})
            self.side_q.put(("nlm_done", results))
        threading.Thread(target=worker, daemon=True).start()

    def _notebooklm_done(self, results):
        self.nlm_btn.configure(state="normal")
        lines = []
        for res in results:
            lines += [res["error"]] if "error" in res else core.describe_notebooklm(res)
        for ln in lines:
            self._log(ln, "summary")
        self.last_notebooklm = results
        made = [r for r in results if r.get("files")]
        if made:
            try:
                core.open_in_file_manager(made[0]["folder"])
            except Exception:
                pass
        messagebox.showinfo("NotebookLM file", "\n".join(lines) or "Nothing was made.")

    def _check_ytrag(self):
        base = core.resolve_command(self.vars["simulate"].get())
        if not base:
            messagebox.showerror("ytrag not found", "ytrag was not found on this computer.\n\n"
                                                    + core.INSTALL_HINT)
            return
        self.check_btn.configure(state="disabled")
        self.nb.select(0)
        threading.Thread(target=self._check_worker, args=(base,), daemon=True).start()

    def _check_worker(self, base):
        for args in (["--version"], ["all", "--help"]):
            self.side_q.put(("log", "$ " + core.quote_cmd(base + args)))
            try:
                kw = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60, env=core.child_env(str(Path.home())), stdin=subprocess.DEVNULL)
                if sys.platform.startswith("win"):
                    kw["creationflags"] = subprocess.CREATE_NO_WINDOW
                res = subprocess.run(base + args, **kw)
                for ln in ((res.stdout or "") + (res.stderr or "")).splitlines() or ["(no output)"]:
                    self.side_q.put(("log", core.clean_line(ln)))
            except Exception as e:
                self.side_q.put(("log", f"Could not run ytrag: {e}"))
        self.side_q.put(("check_done", None))

    # ================================================================ close
    def _on_close(self):
        if self.session and self.session.running:
            if not messagebox.askyesno("Quit", "A download is still running.\nCancel it and quit?\n\n"
                                               "Subtitles downloaded so far are kept in the output folder."):
                return
            self.session.cancel()
            deadline = time.time() + 8
            while not self.session.finished and time.time() < deadline:
                self.root.update()
                time.sleep(0.05)
        core.save_settings(self._form())
        self.stop_polling()
        self.root.destroy()


def main():
    ap = argparse.ArgumentParser(description="Desktop GUI for ytrag")
    ap.add_argument("--simulate", action="store_true", help="start with Simulation mode ticked")
    args = ap.parse_args()
    root = tk.Tk()
    try:
        style = ttk.Style()
        preferred = ("vista",) if sys.platform.startswith("win") else ("clam",) if sys.platform.startswith("linux") else ()
        for theme in preferred:
            if theme in style.theme_names():
                style.theme_use(theme)
                break
    except tk.TclError:
        pass
    YtragGUI(root, simulate=args.simulate)
    root.mainloop()


if __name__ == "__main__":
    main()
