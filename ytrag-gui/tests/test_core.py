"""
Logic tests for ytrag_core: simulated form entries, the ytrag command line, the
progress tracker, English labels, and full runs through fake_ytrag.py.

    python -m unittest discover -s tests -v

Set YTRAG_TEST_PYTHON to a Python that has ytrag installed to run the full-run tests
against the REAL ytrag pipeline (only its YouTube calls are faked). Without it, the
built-in imitation in fake_ytrag.py is used.
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import ytrag_core as core  # noqa: E402

PY = os.environ.get("YTRAG_TEST_PYTHON") or sys.executable


def form(**over):
    base = {"url": "https://www.youtube.com/@demo", "lang": "en", "volumes": "4", "override": "0",
            "marker": "3", "sleep_min": "0", "sleep_max": "0", "outdir": "", "keep_vtt": False,
            "english_labels": True, "backup": True, "auto_open": False, "simulate": True}
    base.update(over)
    return base


class TestValidation(unittest.TestCase):
    """Simulated data entry: what a user might type into each box."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, ok, **over):
        over.setdefault("outdir", self.tmp)
        values, err = core.validate(form(**over))
        if ok:
            self.assertIsNone(err, f"{over} -> {err}")
        else:
            self.assertIsNotNone(err, f"{over} should be rejected")
        return values, err

    def test_urls(self):
        good = ["https://www.youtube.com/@demo", "http://youtube.com/@demo", "https://m.youtube.com/@x",
                "https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/playlist?list=PL123",
                "  https://www.youtube.com/@demo  ", '"https://www.youtube.com/@demo"']
        for u in good:
            self.check(True, url=u)
        v, _ = self.check(True, url="youtube.com/@demo")      # no scheme: fixed up
        self.assertEqual(v["url"], "https://youtube.com/@demo")
        v, _ = self.check(True, url="www.youtube.com/@demo")
        self.assertEqual(v["url"], "https://www.youtube.com/@demo")
        for u in ["", "   ", "https://vimeo.com/123", "not a url", "https://www.youtube.com/",
                  "https://music.youtube.com/@x", "ftp://youtube.com/@x", "https://www.youtube.com/@a b"]:
            self.check(False, url=u)

    def test_language(self):
        v, _ = self.check(True, lang="")
        self.assertEqual(v["lang"], "en", "empty language must default to English")
        v, _ = self.check(True, lang=" en , es ")
        self.assertEqual(v["lang"], "en,es")
        for good in ["en", "en-US", "pt-BR", "en.*", "all"]:
            self.check(True, lang=good)
        for bad in ["english please", "en;rm -rf", "e n", ",,", "<script>"]:
            self.check(False, lang=bad)

    def test_numbers(self):
        for key in ("volumes", "marker"):
            for bad in ["", "abc", "0", "-1", "3.5", "1e3", "99999"]:
                self.check(False, **{key: bad})
        self.check(True, override="0")
        self.check(True, override="25")
        for bad in ["-1", "x", "2.5"]:
            self.check(False, override=bad)
        self.check(True, sleep_min="1.5", sleep_max="2")
        _, err = self.check(False, sleep_min="20", sleep_max="10")
        self.assertIn("less than the minimum", err)
        for bad in ["nan", "inf", "-1", "601"]:
            self.check(False, sleep_min=bad)
        _, err = self.check(False, volumes="abc")
        self.assertIn('"abc"', err)

    def test_outdir(self):
        self.check(False, outdir="")
        self.check(False, outdir="relative/folder")
        f = Path(self.tmp) / "file.txt"
        f.write_text("x")
        _, err = self.check(False, outdir=str(f))
        self.assertIn("file", err)
        v, _ = self.check(True, outdir=str(Path(self.tmp) / "new" / "deeper"))  # created on start
        self.assertTrue(v["outdir"].endswith("deeper"))
        v, _ = self.check(True, outdir="~/ytrag-test-out")
        self.assertFalse(v["outdir"].startswith("~"))

    def test_bools_from_strings(self):
        v, _ = self.check(True, keep_vtt="true", backup="0", merge="false", english_labels="on")
        self.assertEqual((v["keep_vtt"], v["backup"], v["english_labels"]), (True, False, True))


class TestCommand(unittest.TestCase):
    def test_flags_replace_prompts(self):
        v, _ = core.validate(form(outdir=tempfile.gettempdir(), override="7", keep_vtt=True,
                                  sleep_min="1.5", sleep_max="3"))
        cmd = core.build_command(["ytrag"], v)
        self.assertEqual(cmd[:3], ["ytrag", "all", "https://www.youtube.com/@demo"])
        joined = " ".join(cmd)
        for part in ("--lang en", "--target-volumes 4", "--per-volume 7", "--keep-raw",
                     "--source-marker-frequency 3", "--no-interactive", "--sleep-interval 1.5",
                     "--max-sleep-interval 3", "--output"):
            self.assertIn(part, joined)
        v["override"], v["keep_vtt"] = 0, False
        joined = " ".join(core.build_command(["ytrag"], v))
        self.assertNotIn("--per-volume", joined)
        self.assertIn("--no-keep-raw", joined)

    def test_finds_ytrag_in_pipx_folder_when_not_on_path(self):
        """Right after installing, Windows programs started from Explorer may not see the new
        PATH; the app must still find ytrag in pipx's folder."""
        d = tempfile.mkdtemp()
        old_which, old_env = core.shutil.which, os.environ.get("PIPX_BIN_DIR")
        try:
            name = "ytrag.exe" if sys.platform.startswith("win") else "ytrag"
            Path(d, name).write_text("")
            core.shutil.which = lambda _n: None
            os.environ["PIPX_BIN_DIR"] = d
            self.assertEqual(core.resolve_command(), [str(Path(d) / name)])
        finally:
            core.shutil.which = old_which
            if old_env is None:
                os.environ.pop("PIPX_BIN_DIR", None)
            else:
                os.environ["PIPX_BIN_DIR"] = old_env
            shutil.rmtree(d, ignore_errors=True)

    def test_simulation_uses_console_python(self):
        self.assertFalse(core.resolve_command(simulate=True)[0].lower().endswith("pythonw.exe"))

    def test_child_env(self):
        env = core.child_env("/x/tmp")
        self.assertEqual((env["TMPDIR"], env["TEMP"], env["TMP"]), ("/x/tmp",) * 3)
        self.assertEqual(env["PYTHONUNBUFFERED"], "1")


class TestTracker(unittest.TestCase):
    """Feed real ytrag 2.3.0 console lines (captured) into the tracker."""
    REAL_OUTPUT = """\
╭─── ytrag ───╮
│ ytrag v2.3.0                  │
│ https://www.youtube.com/@demo │
╰────────╯
  Channel: Demo Channel
  Videos: 12
  Downloading subtitles... ━━━━━━━ 12/12 ETA: 0:00:00
  Downloaded: 9 subtitle files
  Download errors: 1
  Failed video IDs: pTyGJMuHbEL

  Processed: 9 transcripts
  Target volumes: 4
  Transcripts per volume: 3
  Volumes: 3

Done! Output: /out/ytrag-Demo Channel"""

    def make(self, **over):
        v, _ = core.validate(form(outdir=tempfile.gettempdir(), **over))
        return core.Tracker(v)

    def test_full_output(self):
        t = self.make()
        stages = []
        for ln in self.REAL_OUTPUT.splitlines():
            t.parse_line(ln)
            stages.append(t.stage)
        self.assertEqual(stages, sorted(stages), "stages must only move forward")
        self.assertEqual((t.channel, t.total, t.checked, t.processed), ("Demo Channel", 12, 12, 9))
        self.assertEqual((t.errors, t.failed_ids), (1, ["pTyGJMuHbEL"]))
        self.assertEqual((t.volumes_written, t.volumes_expected, t.per_volume), (3, 3, 3))
        self.assertEqual(t.no_transcript(), 2)  # 12 checked - 9 saved - 1 failed
        self.assertTrue(t.done_line)
        self.assertEqual(t.project_dir, "/out/ytrag-Demo Channel")

    def test_live_scan_progress(self):
        t = self.make()
        t.parse_line("  Channel: Demo Channel")
        t.parse_line("  Videos: 10")
        arc = "/o/ytrag-Demo Channel/.ytrag_archive"
        t.baseline = {arc: 5}                          # 5 videos from an earlier run
        scan = {"archive": {arc: 9}, "vtt_videos": 3, "vtt_files": 4, "clean_md": 0, "volumes": 0,
                "count": 0, "bytes": 0}
        t.apply_scan(scan)
        v = t.view(True)
        self.assertEqual((v["checked"], v["transcripts"], v["stage"]), (4, 3, 1))
        self.assertAlmostEqual(v["stage_pct"], 40.0)
        self.assertTrue(3 < v["overall_pct"] < 88)

    def test_errors_and_prompts(self):
        t = self.make()
        t.parse_line("Error: Could not fetch info: HTTP Error 404: Not Found")
        t.parse_line("Traceback (most recent call last):")   # v2 skipped this (it ends with ':')
        t.parse_line('  File "x.py", line 1, in <module>')
        t.parse_line("ValueError: Invalid YouTube URL: abc")
        t.parse_line("  YouTube rate-limited this session. Failed videos were not added")
        t.parse_line("No such option: --target-volumes")
        levels = [i[1] for i in t.issues]
        msgs = " | ".join(i[2] for i in t.issues)
        self.assertEqual(levels.count("error"), 3)
        self.assertIn("ValueError: Invalid YouTube URL", msgs)
        self.assertIn("pipx upgrade ytrag", msgs)
        self.assertTrue(t.rate_limited)
        t.parse_line("Error: Could not fetch info: HTTP Error 404: Not Found")  # duplicate
        self.assertEqual(len(t.issues), 4 + 0)

    def test_no_new(self):
        t = self.make()
        for ln in ["  Channel: X", "  Videos: 3", "Downloading subtitles... 3/3", "", "No new transcripts to process."]:
            t.parse_line(ln)
        self.assertTrue(t.no_new)
        self.assertEqual(t.issues[-1][1], "info")


class TestEnglish(unittest.TestCase):
    SPANISH = ("=== COLECCIÓN: Chan ===\n=== VOLUMEN: 2 de 5 ===\n=== CONTENIDO: Transcripciones 4 a 6 ===\n\n"
               "## 2026-01-01 · T\n**Idioma:** EN\n**Canal:** Chan\n**Fecha:** Sin fecha\n**Video:** T\n"
               "**Archivo fuente:** a.en.vtt\n---\n\n[Fuente: 2026-01-01 · T]\nhola [Fuente: x] Fecha\n"
               "\n---\n[FIN DE TRANSCRIPCION]\n---\n\n=== ÍNDICE DE ESTE VOLUMEN ===\n")

    def test_rewrite(self):
        out = core.english_text(self.SPANISH)
        for en in ("=== COLLECTION: Chan ===", "=== VOLUME: 2 of 5 ===", "=== CONTENTS: Transcripts 4 to 6 ===",
                   "**Language:** EN", "**Channel:** Chan", "**Date:** No date", "**Source file:** a.en.vtt",
                   "[Source: 2026-01-01", "[END OF TRANSCRIPT]", "=== INDEX OF THIS VOLUME ==="):
            self.assertIn(en, out)
        self.assertIn("hola [Fuente: x] Fecha", out, "transcript text itself must not be touched")
        self.assertEqual(core.english_text(out), out, "must be safe to run twice")


class FullRunBase(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        os.environ.update({"YTRAG_FAKE_DELAY": "0.08", "YTRAG_FAKE_VIDEOS": "12"})
        os.environ.pop("YTRAG_FAKE_FAIL", None)
        core.SCAN_INTERVAL = 0.3   # scan the folder often so short fake runs show live progress

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    def run_session(self, cancel_after=None, **over):
        v, err = core.validate(form(outdir=self.out, **over))
        self.assertIsNone(err)
        s = core.RunSession(v, [PY, str(core.FAKE_YTRAG)])
        s.start()
        t0 = time.time()
        seen_checked = []
        while not s.finished:
            vw = s.poll()["view"]
            seen_checked.append(vw["checked"])
            ready = cancel_after(vw) if callable(cancel_after) else (
                cancel_after and time.time() - t0 > cancel_after)
            if ready and s.running:
                s.cancel()
                cancel_after = None
            self.assertLess(time.time() - t0, 60, "run took too long")
            time.sleep(0.05)
        return s, s.poll(), seen_checked


class TestFullRuns(FullRunBase):
    def test_success(self):
        s, data, seen = self.run_session()
        v = data["view"]
        self.assertEqual(v["outcome"], "COMPLETED")
        self.assertEqual((v["total"], v["transcripts"], v["failed"], v["no_transcript"]), (12, 9, 1, 2))
        self.assertEqual((v["volumes_written"], v["volumes_expected"]), (3, 3))
        self.assertEqual(seen, sorted(seen), "checked counter must never go backwards")
        self.assertTrue(any(0 < c < 12 for c in seen), "live progress should be visible during download")
        proj = Path(self.out) / "ytrag-Demo Channel"
        vols = sorted((proj / "rag-volumes").glob("*.txt"))
        self.assertEqual(len(vols), 3)
        text = vols[0].read_text(encoding="utf-8")
        self.assertIn("=== COLLECTION: Demo Channel ===", text)
        self.assertNotIn("FIN DE TRANSCRIPCION", text)
        self.assertTrue((proj / core.REPORT_NAME).is_file())
        self.assertFalse((Path(self.out) / core.TMP_DIR_NAME).exists(), "temp folder must be removed")
        self.assertIn("RUN SUMMARY - COMPLETED", "\n".join(x[2] for x in data["log"]))

    def test_spanish_kept_when_unticked(self):
        _s, _d, _ = self.run_session(english_labels=False)
        vol = next((Path(self.out) / "ytrag-Demo Channel" / "rag-volumes").glob("*.txt"))
        self.assertIn("FIN DE TRANSCRIPCION", vol.read_text(encoding="utf-8"))

    def test_keep_raw(self):
        self.run_session(keep_vtt=True)
        raw = list((Path(self.out) / "ytrag-Demo Channel" / "raw-subtitles").glob("*.vtt"))
        self.assertEqual(len(raw), 9)

    def test_cancel_keeps_partial_subtitles(self):
        os.environ["YTRAG_FAKE_DELAY"] = "0.3"
        # cancel once a few subtitles are on disk (start-up takes longer on Windows)
        s, data, _ = self.run_session(cancel_after=lambda vw: vw.get("transcripts", 0) >= 2)
        v = data["view"]
        self.assertEqual(v["outcome"], "CANCELLED")
        partial = list(Path(self.out).glob("ytrag-partial-subtitles-*"))
        self.assertEqual(len(partial), 1, "subtitles downloaded before cancel must be saved")
        self.assertGreater(len(list(partial[0].glob("*.vtt"))), 0)
        self.assertTrue(any("ytrag rebuild" in i[2] for i in data["issues"]))
        self.assertEqual(v["eta"], "", "no time-left estimate once the run has stopped")
        self.assertFalse((Path(self.out) / core.TMP_DIR_NAME).exists())

    def test_cancel_immediately(self):
        v, _ = core.validate(form(outdir=self.out))
        s = core.RunSession(v, [PY, str(core.FAKE_YTRAG)])
        s.start()
        s.cancel()
        t0 = time.time()
        while not s.finished and time.time() - t0 < 30:
            time.sleep(0.05)
        self.assertTrue(s.finished)
        self.assertEqual(s.poll()["view"]["outcome"], "CANCELLED")

    def test_connection_failure(self):
        os.environ["YTRAG_FAKE_FAIL"] = "info"
        _s, data, _ = self.run_session()
        v = data["view"]
        self.assertTrue(v["outcome"].startswith("FAILED"), v["outcome"])
        self.assertTrue(any("Could not fetch info" in i[2] for i in data["issues"]))

    def test_missing_program(self):
        v, _ = core.validate(form(outdir=self.out))
        s = core.RunSession(v, [str(Path(self.out) / "no-such-ytrag")])
        s.start()
        while not s.finished:
            time.sleep(0.05)
        d = s.poll()
        self.assertEqual(d["view"]["outcome"], "FAILED")
        self.assertTrue(any("pipx install ytrag" in i[2] for i in d["issues"]))

    def test_rerun_backs_up_and_reports_nothing_new(self):
        self.run_session()
        s, data, _ = self.run_session()          # everything is in the archive now
        v = data["view"]
        self.assertEqual(v["outcome"], "NOTHING NEW")
        backups = list((Path(self.out) / "ytrag-Demo Channel" / core.BACKUP_DIR_NAME).glob("*/rag-volumes/*.txt"))
        self.assertEqual(len(backups), 3, "old volumes must be backed up before a re-run")
        self.assertEqual(v["checked"], 0)
        self.assertEqual(v["no_transcript"], 0)



class TestMergeUpdates(FullRunBase):
    """Channel had 12 videos at the first run and 15 at the update (3 new, one without subtitles)."""

    def library(self, out):
        proj = Path(out) / "ytrag-Demo Channel"
        vols = sorted((proj / "rag-volumes").glob("*.txt"))
        return proj, vols, {v.name: v.read_text(encoding="utf-8") for v in vols}

    def test_update_merges_old_and_new(self):
        self.run_session()                                   # first run: 12 videos, 9 transcripts
        os.environ["YTRAG_FAKE_VIDEOS"] = "15"
        s, data, _ = self.run_session()                      # update: 3 new videos
        v = data["view"]
        self.assertEqual(v["outcome"], "COMPLETED")
        self.assertEqual(v["transcripts"], 2, "only the new videos are downloaded")
        self.assertEqual(v["library"], 11, "9 earlier + 2 new transcripts")
        self.assertEqual((v["volumes_written"], v["volumes_expected"]), (4, 4))
        proj, vols, texts = self.library(self.out)
        self.assertEqual(len(list((proj / "clean-transcripts").glob("*.md"))), 11)
        index = [ln for t in texts.values() for ln in t.splitlines() if re.match(r"^\d+\. ", ln)]
        self.assertEqual([int(x.split(".")[0]) for x in index], list(range(1, 12)), "one numbered index across volumes")
        self.assertEqual(len(set(x.split(". ", 1)[1] for x in index)), 11, "no transcript twice")
        for t in texts.values():
            self.assertNotIn("FIN DE TRANSCRIPCION", t)
        manifest = json.loads((proj / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["total_transcripts"], 11)
        self.assertIn("Library after merge  : 11 transcripts  (2 new + 9 from earlier runs)",
                      "\n".join(x[2] for x in data["log"]))

        # The merged library must equal a fresh download of all 15 videos.
        fresh = tempfile.mkdtemp()
        try:
            self.out, keep = fresh, self.out
            self.run_session()
            _p, _v, fresh_texts = self.library(fresh)
            self.assertEqual(fresh_texts, texts, "merged volumes must match a full fresh run exactly")
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
            self.out = keep

    def test_update_without_merge_keeps_ytrag_behaviour(self):
        self.run_session(merge=False)
        os.environ["YTRAG_FAKE_VIDEOS"] = "15"
        _s, data, _ = self.run_session(merge=False)
        v = data["view"]
        self.assertEqual((v["transcripts"], v["library"]), (2, 2))
        _p, _v, texts = self.library(self.out)
        self.assertEqual(sum(t.count("\n## ") + t.startswith("## ") for t in texts.values()), 2)

    def test_merge_when_folder_is_spelled_differently(self):
        """Windows can name one folder several ways (C:\\Users\\RUNNER~1 vs C:\\Users\\runneradmin,
        c: vs C:). A link gives the same situation on any system."""
        real = self.out
        alias = real + "-link"
        try:
            os.symlink(real, alias, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("can't create a link here")
        try:
            self.out = alias
            self.run_session()
            os.environ["YTRAG_FAKE_VIDEOS"] = "15"
            _s, data, _ = self.run_session()
            self.assertEqual(data["view"]["library"], 11)
        finally:
            self.out = real
            os.remove(alias) if os.path.islink(alias) else None

    def test_merge_needs_backup(self):
        v, _ = core.validate(form(outdir=self.out, merge=True, backup=False))
        self.assertTrue(v["backup"], "merging turns the backup on")

    def test_nothing_new_leaves_library_alone(self):
        self.run_session()
        _p, _v, before = self.library(self.out)
        _s, data, _ = self.run_session()
        self.assertEqual(data["view"]["outcome"], "NOTHING NEW")
        _p, _v, after = self.library(self.out)
        self.assertEqual(before, after)



def make_library(folder, n, words_each, channel="Big Channel"):
    """A ytrag project with n clean transcripts of about words_each words."""
    proj = Path(folder) / f"ytrag-{channel}"
    (proj / "clean-transcripts").mkdir(parents=True)
    (proj / "manifest.json").write_text(json.dumps({"channel": channel}), encoding="utf-8")
    for i in range(n):
        date = f"2025{(i % 12) + 1:02d}{(i % 28) + 1:02d}"
        base = f"{date}_Video {i:04d}"
        paras = [" ".join(f"w{i}_{p}_{k}" for k in range(50)) for p in range(max(1, words_each // 50))]
        (proj / "clean-transcripts" / f"{base}.md").write_text(
            f"## {date[:4]}-{date[4:6]}-{date[6:]} · Video {i:04d}\n**Idioma:** EN\n**Canal:** {channel}\n"
            f"**Fecha:** {date[:4]}-{date[4:6]}-{date[6:]}\n**Video:** Video {i:04d}\n"
            f"**Archivo fuente:** {base}.en.vtt\n---\n\n" + "\n\n".join(f"[Fuente: x]\n{p}" for p in paras),
            encoding="utf-8")
    return proj


class TestNotebookLM(FullRunBase):
    def read_parts(self, res):
        return [Path(f["path"]).read_text(encoding="utf-8") for f in res["files"]]

    def test_run_makes_one_english_file(self):
        _s, data, _ = self.run_session()
        files = list((Path(self.out) / "ytrag-Demo Channel" / "notebooklm").glob("*.txt"))
        self.assertEqual([f.name for f in files], ["Demo Channel_NotebookLM.txt"])
        text = files[0].read_text(encoding="utf-8")
        self.assertEqual(text.count("\n## "), 9, "each of the 9 transcripts exactly once")
        self.assertIn("=== Demo Channel: YouTube transcript library ===", text)
        self.assertNotIn("FIN DE TRANSCRIPCION", text)
        self.assertNotIn("**Idioma:**", text)
        dates = re.findall(r"^## (\d{4}-\d{2}-\d{2})", text, re.M)
        self.assertEqual(dates, sorted(dates), "date order")
        self.assertLess(len(text.split()), 480_000)
        self.assertEqual(data["view"]["notebooklm"], ["Demo Channel_NotebookLM.txt"])
        self.assertIn("NotebookLM file(s)   : 1", "\n".join(x[2] for x in data["log"]))

    def test_update_refreshes_the_file(self):
        self.run_session()
        os.environ["YTRAG_FAKE_VIDEOS"] = "15"
        self.run_session()
        text = next((Path(self.out) / "ytrag-Demo Channel" / "notebooklm").glob("*.txt")).read_text(encoding="utf-8")
        self.assertEqual(text.count("\n## "), 11, "9 earlier + 2 new")

    def test_option_off(self):
        self.run_session(notebooklm=False)
        self.assertFalse((Path(self.out) / "ytrag-Demo Channel" / "notebooklm").exists())

    def test_split_only_when_over_the_limit(self):
        proj = make_library(self.out, 30, 400)                    # about 12,000+ words
        one = core.make_notebooklm(proj, 480_000)
        self.assertEqual(len(one["files"]), 1)
        res = core.make_notebooklm(proj, 3000)
        texts = self.read_parts(res)
        self.assertGreater(len(texts), 1)
        self.assertEqual(len(texts), len(res["files"]))
        for f, t in zip(res["files"], texts):
            self.assertLessEqual(len(t.split()), 3000, f["name"])
            self.assertRegex(f["name"], r"^Big Channel_NotebookLM_part\d\dof\d\d\.txt$")
        labels = [m for t in texts for m in re.findall(r"^## (.+)$", t, re.M)]
        self.assertEqual(len(labels), 30, "every transcript once, none split")
        self.assertEqual(labels, sorted(labels))
        # fewest files: no two neighbouring parts could have been merged
        words = [len(t.split()) for t in texts]
        for a, b in zip(words, words[1:]):
            self.assertGreater(a + b, 3000 - 200)
        # fewer parts next time: old part files are removed
        core.make_notebooklm(proj, 480_000)
        self.assertEqual(len(list((proj / "notebooklm").glob("*.txt"))), 1)

    def test_one_very_long_transcript(self):
        proj = make_library(self.out, 1, 9000)
        res = core.make_notebooklm(proj, 3000)
        texts = self.read_parts(res)
        self.assertGreater(len(texts), 2)
        for t in texts:
            self.assertLessEqual(len(t.split()), 3000)
        body = " ".join(texts)
        for p in range(9000 // 50):
            self.assertIn(f"w0_{p}_0 ", body, "no paragraph lost")

    def test_size_limit(self):
        proj = make_library(self.out, 20, 400)
        old = core.NLM_MAX_BYTES
        try:
            core.NLM_MAX_BYTES = 1024 * 1024 + 20_000     # 1 MB is kept as a safety margin
            res = core.make_notebooklm(proj, 480_000)
        finally:
            core.NLM_MAX_BYTES = old
        self.assertGreater(len(res["files"]), 1)
        for f in res["files"]:
            self.assertLessEqual(f["bytes"], 20_000)

    def test_from_volumes_only(self):
        self.run_session()
        proj = Path(self.out) / "ytrag-Demo Channel"
        shutil.rmtree(proj / "clean-transcripts")
        res = core.make_notebooklm(proj)
        self.assertEqual(res["transcripts"], 9)
        self.assertEqual(self.read_parts(res)[0].count("\n## "), 9)

    def test_find_projects(self):
        a = make_library(self.out, 2, 100, "One")
        b = make_library(self.out, 2, 100, "Two")
        self.assertEqual(core.find_projects(self.out), [a, b])
        self.assertEqual(core.find_projects(a), [a])
        self.assertEqual(core.find_projects(Path(self.out) / "missing"), [])

    def test_drag_and_drop_tool(self):
        import make_notebooklm as tool
        make_library(self.out, 3, 100, "One")
        make_library(self.out, 3, 100, "Two")
        self.assertEqual(tool.main([self.out, "--no-open"]), 0)
        for ch in ("One", "Two"):
            self.assertTrue((Path(self.out) / f"ytrag-{ch}" / "notebooklm" / f"{ch}_NotebookLM.txt").is_file())
        self.assertEqual(tool.main([str(Path(self.out) / "empty-nothing"), "--no-open"]), 1)

    def test_word_limit_setting(self):
        for bad in ("999", "500001", "lots"):
            _v, err = core.validate(form(outdir=self.out, nlm_words=bad))
            self.assertIn("NotebookLM", err)
        v, _ = core.validate(form(outdir=self.out, nlm_words="500000"))
        self.assertEqual(v["nlm_words"], 500000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
