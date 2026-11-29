"""
Drives the Tkinter app like a user: types into the boxes, presses buttons, and checks
what the window shows. Needs a display (on Linux CI: xvfb-run).

    xvfb-run -a python3 tests/test_gui_tk.py
"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import ytrag_core as core  # noqa: E402

TMP_HOME = tempfile.mkdtemp()
core.SETTINGS_PATH = Path(TMP_HOME) / "settings.json"   # never touch the real settings file
core.SCAN_INTERVAL = 0.3
os.environ.update({"YTRAG_FAKE_DELAY": "0.25", "YTRAG_FAKE_VIDEOS": "12"})

try:
    import tkinter as tk
    from tkinter import messagebox
    tk.Tk().destroy()
except Exception as _e:  # no Tkinter in this Python, or no screen
    raise unittest.SkipTest(f"Tkinter GUI tests need Tkinter and a display: {_e}")
import ytrag_gui_v3 as gui  # noqa: E402

SHOTS = os.environ.get("YTRAG_SHOTS")  # folder for screenshots, optional


class TkAppTest(unittest.TestCase):
    def setUp(self):
        os.environ.update({"YTRAG_FAKE_DELAY": "0.25", "YTRAG_FAKE_VIDEOS": "12"})
        os.environ.pop("YTRAG_FAKE_FAIL", None)
        core.SCAN_INTERVAL = 0.3
        self.errors = []
        messagebox.showerror = lambda title, msg, **kw: self.errors.append(msg)
        self.infos = []
        messagebox.showinfo = lambda title, msg="", **kw: self.infos.append(msg)
        self.out = tempfile.mkdtemp()
        self.root = tk.Tk()
        self.app = gui.YtragGUI(self.root, simulate=True)
        self.pump(0.3)

    def tearDown(self):
        if self.app.session and self.app.session.running:
            self.app.session.cancel()
            self.wait_finished()
        self.app.stop_polling()
        self.root.destroy()
        shutil.rmtree(self.out, ignore_errors=True)

    # ---------------------------------------------------------------- user actions
    def pump(self, secs):
        end = time.time() + secs
        while time.time() < end:
            self.root.update()
            time.sleep(0.02)

    def type_into(self, entry, text):
        """Clear a box and type into it key by key, like a person."""
        entry.focus_force()
        entry.select_range(0, "end")
        entry.delete(0, "end")
        self.root.update()
        for ch in text:
            entry.event_generate("<KeyPress>", keysym=self._keysym(ch), when="tail")
        self.root.update()
        if entry.get() != text:  # some key symbols can't be synthesised; fall back
            entry.delete(0, "end")
            entry.insert(0, text)

    @staticmethod
    def _keysym(ch):
        names = {" ": "space", ":": "colon", "/": "slash", ".": "period", "@": "at", "-": "minus",
                 "_": "underscore", ",": "comma", "?": "question", "=": "equal", "~": "asciitilde"}
        return names.get(ch, ch)

    def entry_for(self, key):
        for w in self.app.inputs:
            if isinstance(w, tk.Widget) and str(w.cget("textvariable") if "textvariable" in w.keys() else "") == \
                    str(self.app.vars[key]):
                return w
        raise KeyError(key)

    def fill(self, **fields):
        for key, val in fields.items():
            if key == "url":
                self.type_into(self.app.url_entry, val)
            elif isinstance(self.app.vars[key], tk.BooleanVar):
                self.app.vars[key].set(val)
            else:
                self.type_into(self.entry_for(key), val)

    def good_form(self, **over):
        f = dict(url="https://www.youtube.com/@demo", lang="en", volumes="4", override="0", marker="3",
                 sleep_min="0", sleep_max="0", outdir=self.out, simulate=True, english_labels=True)
        f.update(over)
        self.fill(**f)

    def wait_finished(self, limit=60):
        t0 = time.time()
        while not (self.app.session and self.app.session.finished and self.app.finished_handled):
            self.pump(0.1)
            self.assertLess(time.time() - t0, limit)
        self.pump(0.4)

    def shot(self, name):
        if not SHOTS:
            return
        self.root.update()
        os.makedirs(SHOTS, exist_ok=True)
        os.system(f"import -window {self.root.winfo_id()} -frame '{SHOTS}/{name}.png' 2>/dev/null || "
                  f"xwd -id {self.root.winfo_id()} -out '{SHOTS}/{name}.xwd' 2>/dev/null")

    # ---------------------------------------------------------------- tests
    def test_typing_reaches_the_form(self):
        self.good_form(lang="en,es", volumes="12")
        raw = self.app._form()
        self.assertEqual((raw["url"], raw["lang"], raw["volumes"]), ("https://www.youtube.com/@demo", "en,es", "12"))

    def test_bad_entries_show_errors_and_do_not_start(self):
        cases = [
            (dict(url=""), "enter a YouTube"),
            (dict(url="https://vimeo.com/1"), "doesn't look like a YouTube"),
            (dict(volumes="abc"), "whole number"),
            (dict(volumes="0"), "between 1 and"),
            (dict(lang="english please"), "language"),
            (dict(sleep_min="30", sleep_max="5"), "less than the minimum"),
            (dict(outdir="relative/path"), "full folder path"),
        ]
        for over, expect in cases:
            self.errors.clear()
            self.good_form(**over)
            self.app.start_btn.invoke()
            self.pump(0.1)
            self.assertTrue(self.errors, f"{over} should show an error")
            self.assertIn(expect.lower(), self.errors[-1].lower(), over)
            self.assertIsNone(self.app.session, f"{over} must not start a run")

    def test_full_run(self):
        self.good_form(url="youtube.com/@demo")          # no https:// - app fixes it
        self.app.start_btn.invoke()
        self.pump(0.2)
        self.assertEqual(str(self.app.start_btn.cget("state")), "disabled")
        self.assertEqual(str(self.app.url_entry.cget("state")), "disabled", "inputs locked during a run")
        self.assertEqual(self.app.url_var.get(), "https://youtube.com/@demo")
        mid_seen = False
        t0 = time.time()
        while not self.app.session.finished:
            self.pump(0.1)
            if "of 12 videos checked" in self.app.stage_var.get():
                mid_seen = True
                if not getattr(self, "_mid_shot", False):
                    self._mid_shot = True
                    self.shot("tk_running")
            self.assertLess(time.time() - t0, 60)
        self.wait_finished()
        self.shot("tk_done")
        self.assertTrue(mid_seen, "stage text should show live video counts")
        self.assertEqual(self.app.status_var.get(), "Done.")
        stats = self.app.stats_var.get()
        for part in ("Videos checked: 12/12", "Transcripts: 9", "No transcript: 2", "Failed: 1", "Volumes: 3/3"):
            self.assertIn(part, stats)
        self.assertEqual(self.app.overall_bar["value"], 100)
        self.assertTrue(self.app.nb.tab(self.app.issues_tab, "text").startswith("Issues ("))
        self.assertGreater(len(self.app.issues_tree.get_children()), 0)
        names = [self.app.files_tree.item(i, "values")[0] for i in self.app.files_tree.get_children()]
        self.assertTrue(any("rag-volumes" in n for n in names), names)
        log = self.app.log.get("1.0", "end")
        self.assertIn("RUN SUMMARY - COMPLETED", log)
        self.assertIn("--no-interactive", log)
        self.assertEqual(str(self.app.start_btn.cget("state")), "normal")
        self.assertEqual(str(self.app.url_entry.cget("state")), "normal")
        saved = core.load_settings()
        self.assertEqual((saved["volumes"], saved["outdir"]), ("4", self.out), "settings remembered")

    def test_notebooklm_file(self):
        self.good_form()
        self.app.start_btn.invoke()
        self.wait_finished()
        nlm = Path(self.out) / "ytrag-Demo Channel" / "notebooklm" / "Demo Channel_NotebookLM.txt"
        self.assertTrue(nlm.is_file(), "made automatically after the run")
        nlm.unlink()
        core.open_in_file_manager = lambda _p: None          # don't open Explorer during tests
        self.app._make_notebooklm(folder=self.out)            # the button, with the folder already chosen
        t0 = time.time()
        while not self.infos and time.time() - t0 < 20:
            self.pump(0.1)
        self.assertTrue(nlm.is_file(), "made again by the button")
        self.assertIn("1 NotebookLM file", self.infos[-1])
        self.assertIn("Demo Channel_NotebookLM.txt", self.app.log.get("1.0", "end"))

    def test_cancel(self):
        self.good_form()
        self.app.start_btn.invoke()
        self.pump(1.5)
        self.app.cancel_btn.invoke()
        self.wait_finished()
        self.assertEqual(self.app.status_var.get(), "Cancelled.")
        self.assertEqual(str(self.app.cancel_btn.cget("state")), "disabled")
        self.assertTrue(list(Path(self.out).glob("ytrag-partial-subtitles-*")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
