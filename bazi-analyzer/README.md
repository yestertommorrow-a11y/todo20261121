# BaZi 八字 Analyzer — Python + HTML

| File | What it is |
|---|---|
| `BaZi_Analyzer.html` | **Single-file web app.** Double-click to open in any browser. Works offline (calendar engine bundled). |
| `BaZi_Analyzer_GUI.py` | Windows Tkinter version (bug-fixed). `python BaZi_Analyzer_GUI.py` |
| `src/` | Sources for the HTML: `bazi-core.js` (logic), `app.html` (UI), `test-cases.js` (simulated entries), `lunar.js` (lunar-javascript 1.7.8, MIT) |
| `tests/` | Automated simulated data-entry tests |

## Saving to your own drive
* **Chrome / Edge:** “Choose save location…” and “Export Report” open a normal *Save As* window, so you pick the folder and file name.
  Later record saves write straight back into that same CSV.
* **Firefox / Safari:** files are downloaded. Turn on *“Always ask where to save files”* in the browser settings to pick the folder each time.
* The CSV uses the same columns as the Python version (plus `Leap_Month`, `DaYun_Rule`). Both apps can open each other's files.

## Tests (simulated data entry)
```
node tests/run-tests.js                         # 30 logic cases (same set as the in-page "Run self-test" button)
node build.js && node tests/e2e.js              # types into the real page in Chromium (needs playwright)
xvfb-run -a python tests/test_python_gui.py     # drives the Tkinter app (needs lunar-python)
```

## Bugs fixed (in both versions)
1. 十二长生 table wrong for 庚/辛/壬/癸 Day Masters (e.g. 庚 at 巳 showed 冠带 instead of 长生).
2. “Current 大运” always showed the first period: age was compared with the start-*year* column.
3. Gender “Other” ignored the chosen Da Yun pattern (always used the female pattern).
4. True Solar Time always used 120°E, so any zone other than UTC+8 got a wrong correction (New York: −776 min).
5. Two records saved within the same second got the same ID, and the second overwrote the first.
6. Leap-month (闰月) flag was not saved, so re-loading a leap-month record calculated a different date.
7. (HTML) Hour Pillar for an unknown birth time is marked as a placeholder and left out of 五行 / relationships.
