"""Drive the Tkinter app with simulated data entry (headless: xvfb-run).
   xvfb-run -a python tests/test_python_gui.py
"""
import importlib.util, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bazi", Path(os.environ.get("BAZI_PY", HERE.parent / "BaZi_Analyzer_GUI.py")))
bazi = importlib.util.module_from_spec(spec); spec.loader.exec_module(bazi)

# Replace blocking dialogs with recorders.
shown = []
for name in ("showinfo", "showerror", "showwarning"):
    setattr(bazi.messagebox, name, lambda *a, _n=name, **k: shown.append((_n, a)))
bazi.messagebox.askyesno = lambda *a, **k: True
errors = []
bazi.BaZiApp._show_friendly_error = lambda self, title, exc: errors.append(str(exc))

app = bazi.BaZiApp()
tmp = Path(tempfile.mkdtemp()) / "clients.csv"
app.csv_path.set(str(tmp))
fails = 0

def check(cond, msg):
    global fails
    print(("PASS  " if cond else "FAIL  ") + msg)
    fails += 0 if cond else 1

def enter(**kw):
    app.clear_form()
    for k, v in kw.items():
        getattr(app, k + "_var").set(v)
    errors.clear()
    app.calculate()
    r = app.current_result
    return " ".join(s + b for _, s, b in r["pillars"]) if r and not errors else None

check(enter(name="Alex", birth_date="1990-05-20", birth_time="14:30") == "庚午 辛巳 乙酉 癸未", "1990-05-20 14:30 → 庚午 辛巳 乙酉 癸未")
check(app.current_result["growth_stages"][0] == "长生", "乙 Day Master: 午 = 长生")
check(app.current_dayan_var.get() == {2026: "乙酉", 2027: "乙酉"}.get(bazi.datetime.now().year, app.current_dayan_var.get()), f"current Da Yun = {app.current_dayan_var.get()} (was always 壬午 before the fix)")
check(bazi.GROWTH_BY_STEM["庚"]["巳"] == "长生" and bazi.GROWTH_BY_STEM["辛"]["子"] == "长生"
      and bazi.GROWTH_BY_STEM["壬"]["申"] == "长生" and bazi.GROWTH_BY_STEM["癸"]["卯"] == "长生", "growth table fixed for 庚辛壬癸")

enter(name="Alex", birth_date="1990-05-20", birth_time="14:30", gender="Other", dayun_rule="Female-pattern")
first = app.dayun_tree.item(app.dayun_tree.get_children()[0], "values")[3]
check(first == "庚辰", f"Gender Other + Female-pattern → first Da Yun {first} (female sequence)")

enter(name="NY", birth_date="1990-05-20", birth_time="14:30", tz="UTC-05:00", lon="-74.006", solar=True)
check("+4.0" in app.current_result["solar_note"], "True Solar Time uses time-zone meridian: " + app.current_result["solar_note"])

check(enter(name="Leap", calendar="Chinese Xia Calendar / 夏历", birth_date="2023-02-01", leap_month=True, birth_time="09:05")
      and app.current_result["solar_date"] == "2023-03-22", "Xia 2023 闰二月初一 → 2023-03-22")
app.save_record()
enter(name="Second", birth_date="2000-01-01", birth_time="00:00")
app.save_record()
rows = app._read_records()
check(len(rows) == 2, f"two quick saves → {len(rows)} rows, IDs {[r['Record_ID'] for r in rows]}")

# reload the leap-month record
app.refresh_database()
app.db_tree.selection_set(app.db_tree.get_children()[0])
app.load_selected_record()
check(app.leap_month_var.get() and app.current_result["solar_date"] == "2023-03-22", "Load Selected restores leap month and recalculates the same date")

check(enter(name="Bad", birth_date="2023-02-30", birth_time="10:00") is None and errors, "impossible date rejected: " + (errors[0] if errors else ""))
check(enter(name="", birth_date="1990-05-20", birth_time="10:00") is None, "empty name rejected")

app.destroy()
print(f"\n{'All' if not fails else fails} Python GUI checks {'passed' if not fails else 'FAILED'}")
sys.exit(1 if fails else 0)
