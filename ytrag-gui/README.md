# ytrag GUI v3: desktop and browser versions

[![tests](https://github.com/yestertommorrow-a11y/ytrag/actions/workflows/tests.yml/badge.svg)](https://github.com/yestertommorrow-a11y/ytrag/actions/workflows/tests.yml)

Two front ends for [ytrag](https://pypi.org/project/ytrag/) (YouTube transcripts to RAG-ready volumes).
Website with setup steps: https://yestertommorrow-a11y.github.io/ytrag/

This repository holds the GUIs only. ytrag itself is a separate project by its own author and is
installed with pipx.
Both save the output to a folder **you choose on your own drive** and share the same logic (`ytrag_core.py`).

| File | What it is |
|---|---|
| `ytrag_gui_v3.py` | Desktop app (Tkinter). Replaces `ytrag_gui_v2.py`. |
| `ytrag_web.py` + `ytrag_web.html` | Browser app. The `.py` is a small helper that runs ytrag on this computer and writes the files; the `.html` is the page. |
| `ytrag_core.py` | Shared logic: validation, ytrag command, progress, English labels, report. |
| `fake_ytrag.py` | Offline stand-in for ytrag, used by **Simulation mode** and the tests. |
| `make_notebooklm.py` | Combines an output folder into one file for NotebookLM (also built into both apps). |
| `*.bat` | Windows double-click launchers: install/update ytrag, start the desktop app, start the browser app, make a NotebookLM file. |
| `tests/` | Automated tests that simulate a user typing and clicking. |

Keep all of these files in the same folder.

## Run it (Windows, no command line)

1. Install Python from https://www.python.org/downloads/ and tick **Add python.exe to PATH**.
2. Download the ZIP. Right-click it, choose **Properties**, tick **Unblock**, click OK, then unzip it.
3. Double-click **`Install-or-update-ytrag.bat`**. Run it again any time to update ytrag.
4. Double-click **`Start-ytrag-desktop.bat`** (desktop app), or **`Start-ytrag-browser.bat`**
   (browser app; keep its small window open while you use the page, and close it to stop).

Try either one offline first by ticking **Simulation mode**.

From a terminal instead (also macOS / Linux, with `python3` instead of `py`):

```bash
py -m pipx install ytrag
```

```bash
py ytrag_gui_v3.py
```

```bash
py ytrag_web.py
```

Add `--simulate` to either one to start with Simulation mode ticked.

Output goes to `<your folder>\ytrag-<Channel>\`:
- `rag-volumes\`: the volume `.txt` files
- `clean-transcripts\`: one `.md` per video
- `manifest.json`
- `ytrag_gui_run_report.txt`

The browser app can also hand you the whole folder as a ZIP.

## Bugs fixed from v2

1. **Settings were ignored.** v2 piped answers into ytrag's questions, but ytrag 2.3 only asks
   them when it runs in a real terminal. Language, volume count, the Keep VTT option and the marker
   interval never reached ytrag. They are now passed as command-line options.
2. **Language not English.** With no language passed, ytrag uses the channel's language,
   or Spanish (`es`) when it prompts. The language is now always sent; the default is `en`.
3. **Spanish text in the output.** ytrag writes `[FIN DE TRANSCRIPCION]`, `[Fuente: …]`,
   `Idioma / Canal / Fecha`, `COLECCIÓN / VOLUMEN / ÍNDICE`. **English labels** (on by default)
   rewrites these labels only; the transcript text itself is not changed.
4. **Progress never moved.** Outside a terminal, ytrag prints no per-video lines, and it
   downloads into a system temp folder that v2's folder watcher never looked at. Progress now
   comes from ytrag's download archive and from a temp folder redirected into your output folder.
5. **Cancel lost work.** ytrag marks videos as done while it downloads, so after a cancel a
   re-run skipped them and their subtitles were gone. Subtitles downloaded before a
   cancel or failure are now saved to `ytrag-partial-subtitles-…`, with the `ytrag rebuild`
   command to use them.
6. **Re-runs replaced your volumes.** On a re-run, ytrag fetches only new videos, then deletes
   the old volumes and writes new ones from the new videos alone. v3 now **merges**: it copies
   the library to `ytrag-<Channel>\_previous-versions\` (newest 5 kept), puts back the earlier
   transcripts ytrag deleted, and rebuilds every volume from old + new. See "Updating a channel".
7. **Bad default folder.** `cwd\rag-volumes` could point to `C:\Windows\System32` when the app
   was started by double-click. The default is now `Downloads\ytrag-output`.
8. URLs without `https://` were accepted by the GUI, then rejected by ytrag. They are now fixed
   up automatically.
9. A `Traceback` line ends with `:`, so v2 mistook it for a prompt and never reported the error.
10. A WARNING line containing "failed to" was counted as a failed video.
11. Cancel was ignored if pressed before ytrag had fully started.
12. Emoji on the buttons (📁 💾) can crash older Tk builds on Windows. They are replaced with plain text.
13. The 920×900 window was taller than many laptop screens. It now fits the screen.
14. Fonts were hard-coded to Windows-only names. The app now uses the system default fonts.
15. The settings boxes could be edited during a run, although the run kept the old values. They are now locked while a run is going.

New options:
- Wait between videos (min/max). ytrag waits 10–20 s per video by default to avoid YouTube blocks.
- Back up previous volumes.
- Simulation mode.
- Check ytrag (shows the version and help).

## One file for NotebookLM

NotebookLM (Gemini Notebook) takes sources of up to **500,000 words** and **200 MB** each
([Google's FAQ](https://support.google.com/notebooklm/answer/16269187)). After every run, both apps
write `ytrag-<Channel>\notebooklm\<Channel>_NotebookLM.txt` (option **Make a NotebookLM file after
each run**, on by default):

- every transcript once (from `clean-transcripts`), in date order, with a contents list at the top and
  a heading per video, so NotebookLM can cite the right one
- English labels, if that option is on
- a single file whenever the channel fits. A bigger channel gets the fewest files that fit, named
  `_part01of03` and so on, split between videos, never inside one.
- at most 480,000 words per file by default, a little under the limit because NotebookLM may count
  words slightly differently. Change it under **Words per NotebookLM file**, up to 500,000.

For folders you already have, without downloading again, use any of these:
- **Make NotebookLM file…** in either app
- drag a `ytrag-<Channel>` folder (or the folder that holds several) onto
  **`Make-NotebookLM-file.bat`**, or double-click it and choose the folder
- run `py make_notebooklm.py "<folder>"` in a terminal

## Updating a channel

Run the same channel again into the same output folder. With **Merge new videos into the
existing library** ticked (the default):

- Only videos that are not in ytrag's download archive are downloaded.
- The earlier transcripts are kept, and all volumes are rebuilt from old + new, using your
  current settings for the target volume count and transcripts per volume.
- The result is identical to downloading the whole channel from scratch. The tests check this
  byte for byte against the real ytrag.

Speed: downloading is the slow part. ytrag waits 10–20 s per video (plus 5 s before each
subtitle file) so YouTube doesn't block it, and merging takes about a second. In a measured
simulation, a 100-video channel with 5 new videos updated 14 times faster than downloading
everything again. With real waits, that is minutes instead of roughly half an hour or more.

Not covered:
- Transcripts lost before v3 (for example, volumes replaced by an earlier re-run) can't be
  recovered. Only what is in the folder when you press Start is kept.
- Videos that failed earlier are tried again on every update, because ytrag doesn't record
  failures in its archive.
- If an earlier run used a different subtitle language, the old transcripts stay in that
  language.

## Tests (simulated data entry)

GitHub Actions runs every test below on each push, on Linux and Windows, both with and without
the real ytrag installed (see `.github/workflows/tests.yml`). To run them yourself:

```bash
python -m unittest discover -s tests -v
```

```bash
xvfb-run -a python3 tests/test_gui_tk.py
```

```bash
node tests/test_web.mjs
```

- The first command covers the logic: form entries, the ytrag command line, progress parsing,
  English labels, and full runs including cancel, failure and re-run.
  Set `YTRAG_TEST_PYTHON` to a Python that has ytrag installed to run the real ytrag
  pipeline with only the YouTube calls faked.
- The second drives the desktop app: it types into the boxes and presses the buttons.
  On Windows, run it with `py` and leave out `xvfb-run -a`.
- The third drives the browser app with Playwright.

## License

MIT, see [LICENSE](LICENSE). This covers the GUI code in this repository only; ytrag itself
has its own license from its author.
