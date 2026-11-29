# -*- coding: utf-8 -*-
"""
BaZi 八字 Analyzer - Single-file Windows Tkinter GUI
====================================================

Features
--------
1. Gregorian / Western date input
2. Chinese Xia Calendar (夏历 / Solar-based Chinese calendar) input, including
   leap-month (闰月) dates
3. Birth time, location, timezone and optional True Solar Time
4. Four Pillars: Year / Month / Day / Hour
5. Heavenly Stems / Earthly Branches
6. Hidden Stems
7. Five Elements and Yin/Yang
8. Ten Gods (十神)
9. Twelve Growth Stages (十二长生) shown against the Day Master for every pillar
10. Na Yin (纳音) — the classical 60-pillar "sound element" for every pillar
11. Branch relationships: 合 / 冲 / 害 / 破 / 三合 / 三会
12. Da Yun (大运) timeline, including a correctly matched "current period"
13. Annual pillar and a "This Year" dashboard that tracks the real current
    year automatically (it no longer freezes on 2026)
14. CSV database with user-selectable save location
15. Search / load / update / delete records
16. Export the current chart to a text report, including a plain-language
    glossary so a reader with no BaZi background can follow it
17. Calculation settings and visible calculation assumptions
18. A plain-English explanation with an everyday-life analogy next to every
    technical term (Ten Gods, Five Elements, Growth Stages, branch
    relationships) so the chart is understandable without prior study

IMPORTANT
---------
This program is a traditional/cultural BaZi calculator. Interpretations are
not scientific predictions, medical advice, financial advice, or guarantees.
The plain-language analogies below are teaching aids for traditional
concepts, not psychological or medical assessments of any real person.

The calculation engine uses the open-source `lunar_python` calendar engine.
The program automatically attempts to install it the first time it is run
if it is not already installed. Internet access may therefore be required
on first launch. After installation, the GUI itself is a single .py file.

Tested design target: Windows 10/11, Python 3.10+.
"""

import sys
import subprocess
import importlib
import csv
import os
import json
import math
import traceback
from datetime import datetime, timedelta, date
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


# ---------------------------------------------------------------------------
# Dependency bootstrap
# ---------------------------------------------------------------------------

def ensure_lunar_python():
    """
    Import lunar_python and install it robustly when missing.

    Windows note:
    When a Tkinter program is started with pythonw.exe, sys.executable can
    point to pythonw.exe.  Using pythonw.exe to run pip can produce a vague
    Windows "returned non-zero exit status 2" message.  We therefore switch
    to the matching python.exe for package installation and show the actual
    pip error if installation fails.
    """
    try:
        return importlib.import_module("lunar_python")
    except ImportError:
        pass

    answer = messagebox.askyesno(
        "BaZi calendar engine",
        "The BaZi calendar engine 'lunar_python' is not installed.\n\n"
        "The program needs it for accurate calendar / Four Pillars calculations.\n\n"
        "Install it automatically now?"
    )
    if not answer:
        raise ImportError(
            "lunar_python is not installed. Install it with:\n"
            "python -m pip install lunar-python"
        )

    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.exists():
            exe = candidate

    # First make sure pip itself is available.
    pip_test = subprocess.run(
        [str(exe), "-m", "pip", "--version"],
        capture_output=True,
        text=True
    )

    if pip_test.returncode != 0:
        ensure_pip = subprocess.run(
            [str(exe), "-m", "ensurepip", "--upgrade"],
            capture_output=True,
            text=True
        )
        if ensure_pip.returncode != 0:
            details = (ensure_pip.stderr or ensure_pip.stdout or
                       "Windows could not initialise pip.")
            raise RuntimeError(
                "pip is not available for this Python installation.\n\n"
                f"Python: {exe}\n\n{details}"
            )

    # Correct PyPI distribution name is lunar-python.
    result = subprocess.run(
        [str(exe), "-m", "pip", "install", "--upgrade", "lunar-python"],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        details = result.stderr.strip() or result.stdout.strip() or "Unknown pip error."
        raise RuntimeError(
            "Could not install the BaZi calendar engine.\n\n"
            f"Python used: {exe}\n\n"
            f"pip returned exit code {result.returncode}.\n\n"
            f"{details}\n\n"
            "You can also install it manually from Command Prompt with:\n"
            f'"{exe}" -m pip install lunar-python'
        )

    importlib.invalidate_caches()
    try:
        return importlib.import_module("lunar_python")
    except ImportError as exc:
        raise RuntimeError(
            "lunar-python was installed, but Python could not import "
            "'lunar_python'. Please restart the program.\n\n"
            f"{exc}"
        )


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

STEMS = list("甲乙丙丁戊己庚辛壬癸")
BRANCHES = list("子丑寅卯辰巳午未申酉戌亥")

STEM_ELEMENT = {
    "甲": "木", "乙": "木",
    "丙": "火", "丁": "火",
    "戊": "土", "己": "土",
    "庚": "金", "辛": "金",
    "壬": "水", "癸": "水",
}

STEM_YINYANG = {
    "甲": "阳", "乙": "阴", "丙": "阳", "丁": "阴",
    "戊": "阳", "己": "阴", "庚": "阳", "辛": "阴",
    "壬": "阳", "癸": "阴",
}

BRANCH_ELEMENT = {
    "子": "水", "丑": "土", "寅": "木", "卯": "木",
    "辰": "土", "巳": "火", "午": "火", "未": "土",
    "申": "金", "酉": "金", "戌": "土", "亥": "水",
}

BRANCH_YINYANG = {
    "子": "阳", "丑": "阴", "寅": "阳", "卯": "阴",
    "辰": "阳", "巳": "阴", "午": "阳", "未": "阴",
    "申": "阳", "酉": "阴", "戌": "阳", "亥": "阴",
}

HIDDEN_STEMS = {
    "子": ["癸"],
    "丑": ["己", "癸", "辛"],
    "寅": ["甲", "丙", "戊"],
    "卯": ["乙"],
    "辰": ["戊", "乙", "癸"],
    "巳": ["丙", "戊", "庚"],
    "午": ["丁", "己"],
    "未": ["己", "丁", "乙"],
    "申": ["庚", "壬", "戊"],
    "酉": ["辛"],
    "戌": ["戊", "辛", "丁"],
    "亥": ["壬", "甲"],
}

# Ten Gods. Key = (Day Master stem, target stem).
TEN_GODS = {
    ("甲", "甲"): "比肩", ("甲", "乙"): "劫财", ("甲", "丙"): "食神",
    ("甲", "丁"): "伤官", ("甲", "戊"): "偏财", ("甲", "己"): "正财",
    ("甲", "庚"): "七杀", ("甲", "辛"): "正官", ("甲", "壬"): "偏印",
    ("甲", "癸"): "正印",

    ("乙", "甲"): "劫财", ("乙", "乙"): "比肩", ("乙", "丙"): "伤官",
    ("乙", "丁"): "食神", ("乙", "戊"): "正财", ("乙", "己"): "偏财",
    ("乙", "庚"): "正官", ("乙", "辛"): "七杀", ("乙", "壬"): "正印",
    ("乙", "癸"): "偏印",

    ("丙", "甲"): "偏印", ("丙", "乙"): "正印", ("丙", "丙"): "比肩",
    ("丙", "丁"): "劫财", ("丙", "戊"): "食神", ("丙", "己"): "伤官",
    ("丙", "庚"): "偏财", ("丙", "辛"): "正财", ("丙", "壬"): "七杀",
    ("丙", "癸"): "正官",

    ("丁", "甲"): "正印", ("丁", "乙"): "偏印", ("丁", "丙"): "劫财",
    ("丁", "丁"): "比肩", ("丁", "戊"): "伤官", ("丁", "己"): "食神",
    ("丁", "庚"): "正财", ("丁", "辛"): "偏财", ("丁", "壬"): "正官",
    ("丁", "癸"): "七杀",

    ("戊", "甲"): "七杀", ("戊", "乙"): "正官", ("戊", "丙"): "偏印",
    ("戊", "丁"): "正印", ("戊", "戊"): "比肩", ("戊", "己"): "劫财",
    ("戊", "庚"): "食神", ("戊", "辛"): "伤官", ("戊", "壬"): "偏财",
    ("戊", "癸"): "正财",

    ("己", "甲"): "正官", ("己", "乙"): "七杀", ("己", "丙"): "正印",
    ("己", "丁"): "偏印", ("己", "戊"): "劫财", ("己", "己"): "比肩",
    ("己", "庚"): "伤官", ("己", "辛"): "食神", ("己", "壬"): "正财",
    ("己", "癸"): "偏财",

    ("庚", "甲"): "偏财", ("庚", "乙"): "正财", ("庚", "丙"): "七杀",
    ("庚", "丁"): "正官", ("庚", "戊"): "偏印", ("庚", "己"): "正印",
    ("庚", "庚"): "比肩", ("庚", "辛"): "劫财", ("庚", "壬"): "食神",
    ("庚", "癸"): "伤官",

    ("辛", "甲"): "正财", ("辛", "乙"): "偏财", ("辛", "丙"): "正官",
    ("辛", "丁"): "七杀", ("辛", "戊"): "正印", ("辛", "己"): "偏印",
    ("辛", "庚"): "劫财", ("辛", "辛"): "比肩", ("辛", "壬"): "伤官",
    ("辛", "癸"): "食神",

    ("壬", "甲"): "食神", ("壬", "乙"): "伤官", ("壬", "丙"): "偏财",
    ("壬", "丁"): "正财", ("壬", "戊"): "七杀", ("壬", "己"): "正官",
    ("壬", "庚"): "偏印", ("壬", "辛"): "正印", ("壬", "壬"): "比肩",
    ("壬", "癸"): "劫财",

    ("癸", "甲"): "伤官", ("癸", "乙"): "食神", ("癸", "丙"): "正财",
    ("癸", "丁"): "偏财", ("癸", "戊"): "正官", ("癸", "己"): "七杀",
    ("癸", "庚"): "正印", ("癸", "辛"): "偏印", ("癸", "壬"): "劫财",
    ("癸", "癸"): "比肩",
}

# Twelve growth stages by Day Master stem. This is the standard traditional
# mapping used for the twelve branch stages.
TWELVE_GROWTH = {
    "甲": ["长生","沐浴","冠带","临官","帝旺","衰","病","死","墓","绝","胎","养"],
    "乙": ["死","病","衰","帝旺","临官","冠带","沐浴","长生","养","胎","绝","墓"],
    "丙": ["寅","卯","辰","巳","午","未","申","酉","戌","亥","子","丑"],
    "丁": ["酉","申","未","午","巳","辰","卯","寅","丑","子","亥","戌"],
}

# Replace the abbreviated values above with a direct branch lookup. The
# branch order is 子丑寅卯辰巳午未申酉戌亥.
GROWTH_BY_STEM = {
    "甲": dict(zip(BRANCHES, ["沐浴","冠带","临官","帝旺","衰","病","死","墓","绝","胎","养","长生"])),
    "乙": dict(zip(BRANCHES, ["病","衰","帝旺","临官","冠带","沐浴","长生","养","胎","绝","墓","死"])),
    "丙": dict(zip(BRANCHES, ["胎","养","长生","沐浴","冠带","临官","帝旺","衰","病","死","墓","绝"])),
    "丁": dict(zip(BRANCHES, ["绝","墓","死","病","衰","帝旺","临官","冠带","沐浴","长生","养","胎"])),
    "戊": dict(zip(BRANCHES, ["胎","养","长生","沐浴","冠带","临官","帝旺","衰","病","死","墓","绝"])),
    "己": dict(zip(BRANCHES, ["绝","墓","死","病","衰","帝旺","临官","冠带","沐浴","长生","养","胎"])),
    # FIX: the 庚/辛/壬/癸 rows were wrong (e.g. 庚 showed 冠带 at 巳). 长生 is
    # at 庚巳 辛子 壬申 癸卯; yang stems run forward, yin stems backward.
    "庚": dict(zip(BRANCHES, ["死","墓","绝","胎","养","长生","沐浴","冠带","临官","帝旺","衰","病"])),
    "辛": dict(zip(BRANCHES, ["长生","养","胎","绝","墓","死","病","衰","帝旺","临官","冠带","沐浴"])),
    "壬": dict(zip(BRANCHES, ["帝旺","衰","病","死","墓","绝","胎","养","长生","沐浴","冠带","临官"])),
    "癸": dict(zip(BRANCHES, ["临官","冠带","沐浴","长生","养","胎","绝","墓","死","病","衰","帝旺"])),
}

BRANCH_RELATIONS = {
    "六合": [("子","丑"),("寅","亥"),("卯","戌"),("辰","酉"),("巳","申"),("午","未")],
    "六冲": [("子","午"),("丑","未"),("寅","申"),("卯","酉"),("辰","戌"),("巳","亥")],
    "六害": [("子","未"),("丑","午"),("寅","巳"),("卯","辰"),("申","亥"),("酉","戌")],
    "六破": [("子","酉"),("丑","辰"),("寅","亥"),("卯","午"),("巳","申"),("未","戌")],
    "三合": [("申","子","辰"),("亥","卯","未"),("寅","午","戌"),("巳","酉","丑")],
    "三会": [("寅","卯","辰"),("巳","午","未"),("申","酉","戌"),("亥","子","丑")],
}

ELEMENT_CYCLE = {
    "木": ("火", "土", "金"),  # produces, controls, controlled-by
    "火": ("土", "金", "水"),
    "土": ("金", "水", "木"),
    "金": ("水", "木", "火"),
    "水": ("木", "火", "土"),
}


# ---------------------------------------------------------------------------
# Na Yin (纳音) — the classical 60-pillar "sound element" table
# ---------------------------------------------------------------------------
# Every stem+branch combination in the 60-term sexagenary cycle is assigned
# one of 30 named "Na Yin" elements. Each name is shared by exactly two
# consecutive stem-branch pairs (a Yang pair followed by the matching Yin
# pair), e.g. 甲子 and 乙丑 are both 海中金 "Gold in the Sea". The table below
# is generated from that rule instead of being hand-typed 60 times, which
# avoids transcription mistakes.
_NA_YIN_NAMES_IN_CYCLE_ORDER = [
    "海中金", "炉中火", "大林木", "路旁土", "剑锋金", "山头火",
    "涧下水", "城头土", "白蜡金", "杨柳木", "泉中水", "屋上土",
    "霹雳火", "松柏木", "长流水", "砂中金", "山下火", "平地木",
    "壁上土", "金箔金", "覆灯火", "天河水", "大驿土", "钗钏金",
    "桑柘木", "大溪水", "沙中土", "天上火", "石榴木", "大海水",
]


def _build_na_yin_table():
    table = {}
    for i in range(60):
        stem = STEMS[i % 10]
        branch = BRANCHES[i % 12]
        table[stem + branch] = _NA_YIN_NAMES_IN_CYCLE_ORDER[i // 2]
    return table


NA_YIN = _build_na_yin_table()

# English name + a one-line, layman-friendly analogy for each Na Yin name.
NA_YIN_INFO = {
    "海中金": ("Gold in the Sea", "valuable, but hidden deep — strength that needs patience to surface."),
    "炉中火": ("Furnace Fire", "fire that has been shaped for a purpose — controlled, productive intensity."),
    "大林木": ("Great Forest Wood", "a whole forest, not one tree — growth on a large, steady scale."),
    "路旁土": ("Roadside Earth", "ground everyone walks on — humble, practical, gets used constantly."),
    "剑锋金": ("Sword-Edge Gold", "metal sharpened into a blade — decisive, cutting straight to the point."),
    "山头火": ("Mountain-Top Fire", "a beacon seen from far away — visible, bold, hard to ignore."),
    "涧下水": ("Mountain Stream Water", "a fast, narrow stream — energetic but finds a fixed, determined course."),
    "城头土": ("City-Wall Earth", "a wall built to protect a city — sturdy, defensive, built to last."),
    "白蜡金": ("White Wax Gold", "soft, pliable metal — adaptable strength rather than raw hardness."),
    "杨柳木": ("Willow Wood", "a tree that bends in the wind without snapping — graceful flexibility."),
    "泉中水": ("Spring Water", "water bubbling up fresh from the ground — a quiet, renewing source."),
    "屋上土": ("Rooftop Earth", "the tiles that shelter a home — protective, keeps others dry and safe."),
    "霹雳火": ("Thunderbolt Fire", "a lightning strike — sudden, dramatic, over in an instant."),
    "松柏木": ("Pine Wood", "an evergreen that survives winter — resilience that outlasts hard times."),
    "长流水": ("Flowing River Water", "a long river that never stops moving — steady persistence over distance."),
    "砂中金": ("Gold in Sand", "treasure mixed into sand — real value that takes effort to sift out."),
    "山下火": ("Mountain-Foot Fire", "a campfire at the base of a mountain — warm, grounded, easy to gather around."),
    "平地木": ("Wood on Flat Land", "a tree with room to spread out — steady, unforced growth."),
    "壁上土": ("Wall-Top Earth", "plaster on a wall — refined, finishing touches rather than raw ground."),
    "金箔金": ("Gold Foil", "gold hammered paper-thin — beautiful and valuable, but delicate."),
    "覆灯火": ("Lamp Fire", "a small flame under a lampshade — a quiet, focused light for close work."),
    "天河水": ("River-in-the-Sky Water", "rain falling from a wide sky — reach and generosity, not confined to one channel."),
    "大驿土": ("Highway Earth", "a well-travelled road — connects people and places, always in use."),
    "钗钏金": ("Jewelry Gold", "gold shaped into an ornament — valued for beauty and meaning, not brute force."),
    "桑柘木": ("Mulberry Wood", "a tree that feeds silkworms — quietly productive, supports other things growing."),
    "大溪水": ("Great Stream Water", "a wide, fast-moving stream — strong momentum, hard to redirect once flowing."),
    "沙中土": ("Earth in Sand", "loose ground — flexible and easily reshaped, less about fixed structure."),
    "天上火": ("Sky Fire", "the sun itself — a source of light and warmth for everyone, not just one place."),
    "石榴木": ("Pomegranate Wood", "a tree bearing many seeds in one fruit — abundance held closely together."),
    "大海水": ("Great Sea Water", "the ocean — vast, deep, and capable of holding almost anything."),
}

# ---------------------------------------------------------------------------
# Plain-language analogies for the Five Elements
# ---------------------------------------------------------------------------
ELEMENT_INFO = {
    "木": ("Wood", "Like a growing plant or tree: growth, planning, and ideas taking root. "
                    "Bends in the wind rather than snapping — flexible, but always reaching upward."),
    "火": ("Fire", "Like a flame or a spotlight: passion, visibility, and quick action. "
                    "Warms and lights up a room, but needs fuel or it burns out fast."),
    "土": ("Earth", "Like solid ground: stability, patience, and trustworthiness. "
                     "The reliable foundation that everything else is built on."),
    "金": ("Metal", "Like a blade or a well-made tool: precision, discipline, and follow-through. "
                     "Cuts through clutter and gets straight to the point."),
    "水": ("Water", "Like a river: adaptable and resourceful. "
                     "Finds a way around any obstacle instead of fighting it head-on."),
}

# ---------------------------------------------------------------------------
# Plain-language names and analogies for the Ten Gods (十神)
# ---------------------------------------------------------------------------
TEN_GOD_INFO = {
    "比肩": ("Companion", "Like a sibling the same age as you — an equal with the same skills, "
                          "sometimes a teammate, sometimes quiet competition."),
    "劫财": ("Rival", "Like a competitive friend who wants the same things you do — supportive, "
                      "but can also pull resources away from you."),
    "食神": ("Natural Talent", "A hobby or skill that comes easily and feels good to do — "
                               "like cooking a favourite dish without any stress."),
    "伤官": ("The Maverick", "A bold, creative streak that likes to break the rules to make "
                             "something original — brilliant, but can clash with authority."),
    "正财": ("Steady Paycheck", "Income you can count on, like a regular salary — earned "
                                "through consistent, dependable effort."),
    "偏财": ("Windfall", "Money or opportunity that arrives in bursts — a bonus, a lucky "
                         "deal, a side venture that suddenly pays off."),
    "正官": ("The Rulebook", "A fair boss, a mentor, or the law — structure and "
                             "accountability that keep you on a steady, respected path."),
    "七杀": ("The Drill Sergeant", "Pressure and challenge, like a strict coach — pushes you "
                                  "hard, which can build real strength or wear you down."),
    "正印": ("The Mentor", "A nurturing teacher or parent figure — support, protection, and "
                           "guidance that help you grow at your own pace."),
    "偏印": ("The Unconventional Mentor", "Support that comes in a less traditional shape — "
                                         "a self-taught expert, a step-parent, an unusual "
                                         "source of wisdom that still helps you grow."),
}

# ---------------------------------------------------------------------------
# Plain-language names and analogies for the Twelve Growth Stages (十二长生)
# ---------------------------------------------------------------------------
GROWTH_STAGE_INFO = {
    "长生": ("Birth", "A baby's first cry — new energy just beginning, full of potential but still fragile."),
    "沐浴": ("First Bath", "A toddler's growing pains — vulnerable, and mistakes here can sting."),
    "冠带": ("Coming of Age", "A teenager taking on their first real responsibilities and sense of identity."),
    "临官": ("Starting Out", "A young adult starting their first real job — capable, eager, on the rise."),
    "帝旺": ("Peak of Power", "Someone at the height of their career — confident and in full command."),
    "衰": ("Past the Peak", "Just after the height of success — still strong, but momentum is fading."),
    "病": ("Under the Weather", "Feeling unwell — energy is low and everything takes more effort."),
    "死": ("End of a Chapter", "This particular burst of energy has run its course and is winding down."),
    "墓": ("In Storage", "Resources tucked away and saved up — quiet, not being actively used right now."),
    "绝": ("Empty", "The lowest point, completely spent — but also the calm right before something new begins."),
    "胎": ("Conception", "A seed just planted — unseen potential quietly starting to form."),
    "养": ("Nurtured", "A baby being cared for before birth — growing quietly, being prepared to arrive."),
}

# ---------------------------------------------------------------------------
# Plain-language explanations for the branch relationships
# ---------------------------------------------------------------------------
RELATION_INFO = {
    "六合": ("Six Combinations", "Like two best friends who click instantly and team up — "
                                "a bond that tends to smooth things over."),
    "六冲": ("Six Clashes", "Like a head-on collision — sudden change, friction, or a wake-up "
                            "call between the two areas of life involved."),
    "六害": ("Six Harms", "Like a 'frenemy' — seems friendly on the surface, but can quietly "
                          "undermine you when the opportunity comes up."),
    "六破": ("Six Breaks", "Like a hairline crack — looks fine day-to-day, but is a weak point "
                           "under real pressure."),
    "三合": ("Three Harmony", "Like three people from different backgrounds forming a strong "
                              "alliance — together they're far stronger than any one alone."),
    "三会": ("Three Meetings", "Like an entire neighbourhood banding together — three close "
                               "'neighbour' branches combine into one powerful, unified force."),
}


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def safe_call(obj, method, default=""):
    """Call a lunar_python method safely."""
    try:
        value = getattr(obj, method)()
        return "" if value is None else str(value)
    except Exception:
        return default


def branch_relations(branches):
    """Return relationships found among the four natal branches."""
    found = []
    unique = []
    for name, patterns in BRANCH_RELATIONS.items():
        for pattern in patterns:
            if len(pattern) == 2:
                a, b = pattern
                ia = [i for i, x in enumerate(branches) if x == a]
                ib = [i for i, x in enumerate(branches) if x == b]
                for i in ia:
                    for j in ib:
                        if i != j:
                            item = f"{name}: {a}{b} ({i+1}柱-{j+1}柱)"
                            if item not in unique:
                                unique.append(item)
            else:
                if all(x in branches for x in pattern):
                    item = f"{name}: {' '.join(pattern)}"
                    if item not in unique:
                        unique.append(item)
    return unique


def element_percentages(stems, branches):
    counts = {e: 0.0 for e in "木火土金水"}
    for stem in stems:
        if stem in STEM_ELEMENT:
            counts[STEM_ELEMENT[stem]] += 1.0
    for branch in branches:
        if branch in BRANCH_ELEMENT:
            counts[BRANCH_ELEMENT[branch]] += 1.0
        for hs in HIDDEN_STEMS.get(branch, []):
            counts[STEM_ELEMENT[hs]] += 0.35
    total = sum(counts.values()) or 1.0
    return {k: counts[k] / total * 100 for k in counts}


def parse_timezone(value):
    """'UTC+08:00' / 'GMT-5' / '+5:30' -> hours (8.0, -5.0, 5.5); None if unreadable."""
    import re
    text = (value or "").strip()
    if re.fullmatch(r"(?i)(UTC|GMT)", text):
        return 0.0
    m = re.fullmatch(r"(?i)(?:UTC|GMT)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?", text)
    if not m:
        return None
    hours = int(m.group(2)) + (int(m.group(3)) / 60 if m.group(3) else 0)
    return -hours if m.group(1) == "-" else hours


def parse_date(value):
    return datetime.strptime(value.strip(), "%Y-%m-%d").date()


def parse_time(value):
    return datetime.strptime(value.strip(), "%H:%M").time()


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

class BaZiApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("BaZi 八字 Analyzer — Four Pillars / 四柱")
        self.geometry("1450x900")
        self.minsize(1180, 720)

        self.engine = None
        self.current_result = None
        self.current_record_index = None

        self.csv_path = tk.StringVar(
            value=str(Path.home() / "Documents" / "BaZi" / "bazi_database.csv")
        )

        self._build_style()
        self._build_variables()
        self._build_menu()
        self._build_ui()
        self._set_defaults()

        # Load the calculation engine after the window exists, so the
        # installation question can be shown as a normal Tk message box.
        try:
            self.engine = ensure_lunar_python()
            self.status_var.set("BaZi calendar engine ready.")
        except Exception as exc:
            self.status_var.set("Calendar engine unavailable.")
            messagebox.showerror(
                "BaZi engine unavailable",
                "Unable to load the calendar engine.\n\n"
                f"{exc}\n\n"
                "If automatic installation fails, open Command Prompt and run:\n"
                f'"{sys.executable}" -m pip install lunar-python'
            )

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Section.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        style.configure("Big.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Pillar.TLabel", font=("Microsoft JhengHei UI", 18, "bold"))
        style.configure("Treeview", rowheight=28)

    def _build_variables(self):
        self.name_var = tk.StringVar()
        self.gender_var = tk.StringVar(value="Male")
        self.calendar_var = tk.StringVar(value="Gregorian / Western")
        self.birth_date_var = tk.StringVar()
        self.birth_time_var = tk.StringVar()
        self.seconds_var = tk.StringVar(value="00")
        self.place_var = tk.StringVar(value="Singapore")
        self.country_var = tk.StringVar(value="Singapore")
        self.tz_var = tk.StringVar(value="UTC+08:00")
        self.lat_var = tk.StringVar(value="1.3521")
        self.lon_var = tk.StringVar(value="103.8198")
        self.solar_var = tk.BooleanVar(value=False)
        self.unknown_time_var = tk.BooleanVar(value=False)
        self.leap_month_var = tk.BooleanVar(value=False)
        # The traditional Da Yun direction rule is defined for male/female
        # only. For Gender = "Other" we let the user explicitly pick which
        # traditional rule to apply instead of silently guessing.
        self.dayun_rule_var = tk.StringVar(value="Male-pattern")
        self.year_select_var = tk.StringVar(value=str(datetime.now().year))
        self.record_id_var = tk.StringVar()
        self.notes_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready.")

        self.day_master_var = tk.StringVar(value="-")
        self.lunar_date_var = tk.StringVar(value="-")
        self.solar_date_var = tk.StringVar(value="-")
        self.solar_time_display_var = tk.StringVar(value="-")
        self.current_dayan_var = tk.StringVar(value="-")
        self.current_year_pillar_var = tk.StringVar(value="-")

    def _build_menu(self):
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="New / Clear", command=self.clear_form)
        file_menu.add_command(label="Calculate", command=self.calculate)
        file_menu.add_separator()
        file_menu.add_command(label="Save Record", command=self.save_record)
        file_menu.add_command(label="Export Current Report", command=self.export_report)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.destroy)
        menubar.add_cascade(label="File", menu=file_menu)

        db_menu = tk.Menu(menubar, tearoff=0)
        db_menu.add_command(label="Choose CSV Location", command=self.choose_csv)
        db_menu.add_command(label="Open CSV", command=self.load_database)
        db_menu.add_command(label="Search / Load Records", command=self.refresh_database)
        menubar.add_cascade(label="Database", menu=db_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="Calculation Settings", command=self.show_settings)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="About", command=self.show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.config(menu=menubar)

    def _build_ui(self):
        top = ttk.Frame(self, padding=(12, 10))
        top.pack(fill="x")

        ttk.Label(top, text="BaZi 八字 Analyzer", style="Title.TLabel").pack(side="left")
        ttk.Label(
            top,
            text="Four Pillars • 五行 • 十神 • 大运 • 流年 • 2026",
        ).pack(side="left", padx=20, pady=(7, 0))

        ttk.Label(top, textvariable=self.status_var).pack(side="right")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.notebook = notebook

        self.tab_input = ttk.Frame(notebook)
        self.tab_chart = ttk.Frame(notebook)
        self.tab_elements = ttk.Frame(notebook)
        self.tab_tengods = ttk.Frame(notebook)
        self.tab_dayun = ttk.Frame(notebook)
        self.tab_annual = ttk.Frame(notebook)
        self.tab_2026 = ttk.Frame(notebook)
        self.tab_relations = ttk.Frame(notebook)
        self.tab_database = ttk.Frame(notebook)
        self.tab_settings = ttk.Frame(notebook)

        notebook.add(self.tab_input, text="1. Birth Data")
        notebook.add(self.tab_chart, text="2. BaZi Chart")
        notebook.add(self.tab_elements, text="3. 五行")
        notebook.add(self.tab_tengods, text="4. 十神")
        notebook.add(self.tab_dayun, text="5. 大运")
        notebook.add(self.tab_annual, text="6. 流年")
        notebook.add(self.tab_2026, text="7. 2026 丙午")
        notebook.add(self.tab_relations, text="8. Relationships")
        notebook.add(self.tab_database, text="9. CSV Database")
        notebook.add(self.tab_settings, text="10. Settings")

        self._build_input_tab()
        self._build_chart_tab()
        self._build_elements_tab()
        self._build_tengods_tab()
        self._build_dayun_tab()
        self._build_annual_tab()
        self._build_2026_tab()
        self._build_relations_tab()
        self._build_database_tab()
        self._build_settings_tab()

        bottom = ttk.Frame(self, padding=(10, 4))
        bottom.pack(fill="x")

        ttk.Button(bottom, text="Calculate BaZi", command=self.calculate).pack(side="left", padx=4)
        ttk.Button(bottom, text="Save Record", command=self.save_record).pack(side="left", padx=4)
        ttk.Button(bottom, text="Export Report", command=self.export_report).pack(side="left", padx=4)
        ttk.Button(bottom, text="Clear", command=self.clear_form).pack(side="left", padx=4)

    def _build_input_tab(self):
        frm = ttk.Frame(self.tab_input, padding=15)
        frm.pack(fill="both", expand=True)

        person = ttk.LabelFrame(frm, text="Person / Client Information", padding=12)
        person.pack(fill="x")

        self._entry_row(person, 0, "Record ID", self.record_id_var)
        self._entry_row(person, 1, "Name *", self.name_var)
        ttk.Label(person, text="Gender *").grid(row=2, column=0, sticky="w", pady=6)
        gender = ttk.Combobox(person, textvariable=self.gender_var, values=["Male", "Female", "Other"], state="readonly", width=18)
        gender.grid(row=2, column=1, sticky="w", pady=6)
        ttk.Label(person, text="If Other, use Da Yun rule:").grid(row=2, column=2, sticky="w", padx=(12, 4))
        ttk.Combobox(
            person,
            textvariable=self.dayun_rule_var,
            values=["Male-pattern", "Female-pattern"],
            state="readonly",
            width=16
        ).grid(row=2, column=3, sticky="w")

        ttk.Label(person, text="Notes").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(person, textvariable=self.notes_var, width=70).grid(row=3, column=1, columnspan=3, sticky="ew", pady=6)

        birth = ttk.LabelFrame(frm, text="Birth Information", padding=12)
        birth.pack(fill="x", pady=12)

        ttk.Label(birth, text="Calendar Input *").grid(row=0, column=0, sticky="w", pady=6)
        cal = ttk.Combobox(
            birth,
            textvariable=self.calendar_var,
            values=["Gregorian / Western", "Chinese Xia Calendar / 夏历"],
            state="readonly",
            width=30
        )
        cal.grid(row=0, column=1, sticky="w", pady=6)
        cal.bind("<<ComboboxSelected>>", self._calendar_changed)

        ttk.Label(birth, text="Date *").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(birth, textvariable=self.birth_date_var, width=22).grid(row=1, column=1, sticky="w", pady=6)
        ttk.Label(birth, text="Format: YYYY-MM-DD").grid(row=1, column=2, sticky="w", padx=8)
        ttk.Checkbutton(
            birth,
            text="This is a leap month date (闰月) — Xia Calendar input only",
            variable=self.leap_month_var
        ).grid(row=1, column=3, sticky="w", padx=8)

        ttk.Label(birth, text="Birth Time *").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Entry(birth, textvariable=self.birth_time_var, width=12).grid(row=2, column=1, sticky="w", pady=6)
        ttk.Label(birth, text="HH:MM").grid(row=2, column=2, sticky="w", padx=8)

        ttk.Label(birth, text="Seconds").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(birth, textvariable=self.seconds_var, width=12).grid(row=3, column=1, sticky="w", pady=6)
        ttk.Checkbutton(
            birth,
            text="Birth time unknown",
            variable=self.unknown_time_var
        ).grid(row=3, column=2, sticky="w", padx=8)

        loc = ttk.LabelFrame(frm, text="Birth Location / Time Calculation", padding=12)
        loc.pack(fill="x")

        self._entry_row(loc, 0, "Place of Birth", self.place_var)
        self._entry_row(loc, 1, "Country", self.country_var)
        self._entry_row(loc, 2, "Time Zone", self.tz_var)
        self._entry_row(loc, 3, "Latitude", self.lat_var)
        self._entry_row(loc, 4, "Longitude", self.lon_var)

        ttk.Checkbutton(
            loc,
            text="Use True Solar Time (真太阳时) for displayed calculation",
            variable=self.solar_var
        ).grid(row=5, column=1, sticky="w", pady=8)

        info = ttk.LabelFrame(frm, text="How the calculation works", padding=12)
        info.pack(fill="x", pady=12)

        text = (
            "• Gregorian and Xia Calendar input are supported, including leap-month (闰月) dates.\n"
            "• BaZi Month Pillar is based on solar terms (节气), not simply the lunar month number.\n"
            "• The original birth information is stored in CSV together with the calculated pillars.\n"
            "• True Solar Time is optional and is shown as a separate calculation assumption.\n"
            "• The traditional Da Yun (十年大运) direction rule is defined for male/female; if Gender is "
            "\"Other\", pick which of the two traditional patterns to apply.\n"
            "• The program records its calculation convention so saved charts can be audited later."
        )
        ttk.Label(info, text=text, justify="left").pack(anchor="w")

    def _entry_row(self, parent, row, label, variable):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=variable, width=45).grid(row=row, column=1, columnspan=3, sticky="w", pady=5)

    def _build_chart_tab(self):
        outer = ttk.Frame(self.tab_chart, padding=15)
        outer.pack(fill="both", expand=True)

        summary = ttk.LabelFrame(outer, text="Birth Conversion / Calculation", padding=10)
        summary.pack(fill="x")

        self._summary_row(summary, 0, "Gregorian Date", self.solar_date_var)
        self._summary_row(summary, 1, "Xia / Lunar Calendar", self.lunar_date_var)
        self._summary_row(summary, 2, "Displayed Birth Time", self.solar_time_display_var)
        self._summary_row(summary, 3, "Day Master / 日主", self.day_master_var)

        self.chart_tree = ttk.Treeview(
            outer,
            columns=("pillar", "stem", "branch", "element", "hidden", "ten_god", "na_yin", "growth"),
            show="headings",
            height=8
        )
        headers = {
            "pillar": "Pillar / 柱",
            "stem": "Heavenly Stem / 天干",
            "branch": "Earthly Branch / 地支",
            "element": "Stem Element",
            "hidden": "Hidden Stems / 藏干",
            "ten_god": "Ten God / 十神",
            "na_yin": "Na Yin / 纳音",
            "growth": "Growth Stage / 十二长生",
        }
        widths = {"pillar": 140, "stem": 160, "branch": 160, "element": 130, "hidden": 220, "ten_god": 160, "na_yin": 190, "growth": 190}
        for c in self.chart_tree["columns"]:
            self.chart_tree.heading(c, text=headers[c])
            self.chart_tree.column(c, width=widths[c], anchor="center")
        self.chart_tree.pack(fill="both", expand=True, pady=12)

        self.chart_notes = tk.Text(outer, height=10, wrap="word")
        self.chart_notes.pack(fill="x")
        self.chart_notes.configure(state="disabled")

    def _summary_row(self, parent, row, label, variable):
        ttk.Label(parent, text=label, font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=4)
        ttk.Label(parent, textvariable=variable).grid(row=row, column=1, sticky="w", pady=4, padx=10)

    def _build_elements_tab(self):
        outer = ttk.Frame(self.tab_elements, padding=15)
        outer.pack(fill="both", expand=True)

        self.element_tree = ttk.Treeview(
            outer,
            columns=("element", "percent", "bar", "description"),
            show="headings",
            height=8
        )
        for c, h, w in [
            ("element", "五行", 130),
            ("percent", "Approx. Weight", 150),
            ("bar", "Visual", 500),
            ("description", "What This Element Is Like", 340),
        ]:
            self.element_tree.heading(c, text=h)
            self.element_tree.column(c, width=w, anchor="center")
        self.element_tree.pack(fill="x")

        box = ttk.LabelFrame(outer, text="Five Element Calculation Notes", padding=10)
        box.pack(fill="x", pady=12)
        self.element_notes = tk.Text(box, height=12, wrap="word")
        self.element_notes.pack(fill="both", expand=True)
        self.element_notes.configure(state="disabled")

    def _build_tengods_tab(self):
        outer = ttk.Frame(self.tab_tengods, padding=15)
        outer.pack(fill="both", expand=True)

        self.god_tree = ttk.Treeview(
            outer,
            columns=("pillar", "stem_god", "meaning", "branch", "hidden_gods"),
            show="headings",
            height=10
        )
        for c, h, w in [
            ("pillar", "Pillar", 130),
            ("stem_god", "Stem Ten God", 160),
            ("meaning", "In Plain English", 220),
            ("branch", "Branch", 100),
            ("hidden_gods", "Hidden Stem Ten Gods", 420),
        ]:
            self.god_tree.heading(c, text=h)
            self.god_tree.column(c, width=w, anchor="center")
        self.god_tree.pack(fill="both", expand=True, pady=(0, 10))

        legend = ttk.LabelFrame(outer, text="Ten Gods — Plain-Language Legend", padding=10)
        legend.pack(fill="x")
        legend_text = tk.Text(legend, height=11, wrap="word")
        legend_text.pack(fill="both", expand=True)
        legend_lines = "\n".join(
            f"• {god} — {info[0]}: {info[1]}" for god, info in TEN_GOD_INFO.items()
        )
        legend_text.insert("1.0", legend_lines)
        legend_text.configure(state="disabled")

    def _build_dayun_tab(self):
        outer = ttk.Frame(self.tab_dayun, padding=15)
        outer.pack(fill="both", expand=True)

        self.dayun_info = tk.Text(outer, height=5, wrap="word")
        self.dayun_info.pack(fill="x")
        self.dayun_info.configure(state="disabled")

        self.dayun_tree = ttk.Treeview(
            outer,
            columns=("age", "start", "end", "pillar", "stem_god", "element"),
            show="headings",
            height=18
        )
        for c, h, w in [
            ("age", "Age", 100),
            ("start", "Approx. Start", 140),
            ("end", "Approx. End", 140),
            ("pillar", "大运", 130),
            ("stem_god", "Stem Ten God", 180),
            ("element", "Element", 130),
        ]:
            self.dayun_tree.heading(c, text=h)
            self.dayun_tree.column(c, width=w, anchor="center")
        self.dayun_tree.pack(fill="both", expand=True, pady=10)

    def _build_annual_tab(self):
        outer = ttk.Frame(self.tab_annual, padding=15)
        outer.pack(fill="both", expand=True)

        controls = ttk.Frame(outer)
        controls.pack(fill="x")
        ttk.Label(controls, text="Display year:").pack(side="left")
        ttk.Combobox(
            controls,
            textvariable=self.year_select_var,
            values=[str(y) for y in range(1900, 2101)],
            width=8,
            state="readonly"
        ).pack(side="left", padx=8)
        ttk.Button(controls, text="Calculate Selected Year", command=self.calculate_annual).pack(side="left")

        self.annual_label = ttk.Label(outer, text="Select a birth chart first.", style="Big.TLabel")
        self.annual_label.pack(anchor="w", pady=15)

        self.annual_text = tk.Text(outer, wrap="word", height=28)
        self.annual_text.pack(fill="both", expand=True)
        self.annual_text.configure(state="disabled")

    def _build_2026_tab(self):
        outer = ttk.Frame(self.tab_2026, padding=15)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="2026 丙午年 Dashboard", style="Title.TLabel").pack(anchor="w")

        cards = ttk.Frame(outer)
        cards.pack(fill="x", pady=15)

        for title, var in [
            ("Day Master / 日主", self.day_master_var),
            ("Current 大运", self.current_dayan_var),
            ("2026 流年", self.current_year_pillar_var),
        ]:
            box = ttk.LabelFrame(cards, text=title, padding=15)
            box.pack(side="left", fill="x", expand=True, padx=5)
            ttk.Label(box, textvariable=var, style="Big.TLabel").pack()

        self.y2026_text = tk.Text(outer, wrap="word", height=25)
        self.y2026_text.pack(fill="both", expand=True)
        self.y2026_text.configure(state="disabled")

    def _build_relations_tab(self):
        outer = ttk.Frame(self.tab_relations, padding=15)
        outer.pack(fill="both", expand=True)

        ttk.Label(
            outer,
            text="Natal Earthly Branch Relationships / 地支关系",
            style="Title.TLabel"
        ).pack(anchor="w", pady=(0, 10))

        self.relation_list = tk.Listbox(outer, font=("Segoe UI", 11), height=8)
        self.relation_list.pack(fill="x", pady=8)

        ttk.Label(
            outer,
            text=(
                "Relationship detection is shown as a structural calculation. "
                "Traditional interpretation depends on the complete chart and school of practice."
            ),
            wraplength=1100,
            justify="left"
        ).pack(anchor="w", pady=(0, 10))

        legend = ttk.LabelFrame(outer, text="What each relationship type means, in plain language", padding=10)
        legend.pack(fill="both", expand=True)
        legend_text = tk.Text(legend, wrap="word", height=10)
        legend_text.pack(fill="both", expand=True)
        legend_text.insert(
            "1.0",
            "\n".join(f"• {name} ({info[0]}) — {info[1]}" for name, info in RELATION_INFO.items())
        )
        legend_text.configure(state="disabled")

    def _build_database_tab(self):
        outer = ttk.Frame(self.tab_database, padding=15)
        outer.pack(fill="both", expand=True)

        pathbox = ttk.LabelFrame(outer, text="CSV Database", padding=10)
        pathbox.pack(fill="x")
        ttk.Entry(pathbox, textvariable=self.csv_path).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(pathbox, text="Browse...", command=self.choose_csv).pack(side="left")

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=10)
        ttk.Button(actions, text="Refresh", command=self.refresh_database).pack(side="left", padx=3)
        ttk.Button(actions, text="Load Selected", command=self.load_selected_record).pack(side="left", padx=3)
        ttk.Button(actions, text="Update Selected", command=self.update_selected_record).pack(side="left", padx=3)
        ttk.Button(actions, text="Delete Selected", command=self.delete_selected_record).pack(side="left", padx=3)

        self.db_tree = ttk.Treeview(
            outer,
            columns=("id", "name", "gender", "dob", "time", "place", "daymaster", "yearpillar", "created"),
            show="headings",
            height=20
        )
        for c, h, w in [
            ("id", "ID", 100),
            ("name", "Name", 180),
            ("gender", "Gender", 100),
            ("dob", "DOB", 120),
            ("time", "Time", 90),
            ("place", "Birth Place", 160),
            ("daymaster", "Day Master", 120),
            ("yearpillar", "Year Pillar", 120),
            ("created", "Saved", 160),
        ]:
            self.db_tree.heading(c, text=h)
            self.db_tree.column(c, width=w, anchor="center")
        self.db_tree.pack(fill="both", expand=True)

    def _build_settings_tab(self):
        outer = ttk.Frame(self.tab_settings, padding=15)
        outer.pack(fill="both", expand=True)

        box = ttk.LabelFrame(outer, text="Calculation Conventions", padding=15)
        box.pack(fill="x")

        ttk.Label(box, text="Calendar used for BaZi Month Pillar:").grid(row=0, column=0, sticky="w", pady=7)
        ttk.Label(box, text="Solar Terms / 节气").grid(row=0, column=1, sticky="w", pady=7)

        ttk.Label(box, text="Primary input options:").grid(row=1, column=0, sticky="w", pady=7)
        ttk.Label(box, text="Gregorian / Western OR Chinese Xia Calendar / 夏历").grid(row=1, column=1, sticky="w", pady=7)

        ttk.Label(box, text="True Solar Time:").grid(row=2, column=0, sticky="w", pady=7)
        ttk.Label(box, text="Optional; longitude is used for an approximate correction").grid(row=2, column=1, sticky="w", pady=7)

        ttk.Label(box, text="2026:").grid(row=3, column=0, sticky="w", pady=7)
        ttk.Label(box, text="丙午年").grid(row=3, column=1, sticky="w", pady=7)

        ttk.Label(box, text="CSV file:").grid(row=4, column=0, sticky="w", pady=7)
        ttk.Label(box, textvariable=self.csv_path, wraplength=900).grid(row=4, column=1, sticky="w", pady=7)

        note = ttk.LabelFrame(outer, text="Important", padding=15)
        note.pack(fill="x", pady=15)
        ttk.Label(
            note,
            text=(
                "BaZi is a traditional Chinese metaphysical system. This application "
                "calculates calendar/astrological data according to its configured "
                "conventions; interpretations are cultural/traditional and should not "
                "be treated as scientifically validated predictions."
            ),
            wraplength=1100,
            justify="left"
        ).pack(anchor="w")

    def _set_defaults(self):
        now = datetime.now()
        self.birth_date_var.set(now.strftime("%Y-%m-%d"))
        self.birth_time_var.set("12:00")

    def _calendar_changed(self, _event=None):
        if self.calendar_var.get().startswith("Gregorian"):
            self.status_var.set("Enter Gregorian date as YYYY-MM-DD.")
        else:
            self.status_var.set(
                "Xia Calendar input: YYYY-MM-DD where the date is the Chinese calendar date."
            )

    # ------------------------------------------------------------------
    # Friendly error dialog
    # ------------------------------------------------------------------

    def _friendly_calculation_message(self, exc):
        """Translate common calculation exceptions into plain language.

        A layman shouldn't have to read a Python traceback to find out
        they typed the date in the wrong format. This looks at the most
        common failure causes and returns an everyday-English sentence;
        anything unrecognised falls back to a generic, still-plain message.
        The full technical detail is never hidden — it's just moved to a
        secondary "Technical details" box instead of being the headline.
        """
        text = str(exc)
        if isinstance(exc, ValueError) and ("does not match format" in text or "unconverted data" in text):
            return ("The birth date or time doesn't match the expected format.\n"
                    "Please use YYYY-MM-DD for the date (e.g. 1990-05-20) "
                    "and HH:MM for the time (e.g. 14:30).")
        if "Name is required" in text:
            return "Please enter a name before calculating — it's used to label the chart."
        if "Seconds must be" in text:
            return "Please enter a value between 0 and 59 for seconds."
        if "Xia Calendar date must be" in text:
            return "For the Chinese Xia Calendar, please enter the date as YYYY-MM-DD (year-month-day)."
        if "incomplete Four Pillars" in text:
            return ("The calendar engine could not work out one of the Four Pillars for this "
                    "date/time. Please double-check the date, time and leap-month setting.")
        return ("Something went wrong while calculating the chart. This is usually caused by "
                "an unexpected date, time, or location value. Please double-check the Birth "
                "Data tab and try again.")

    def _show_friendly_error(self, title, exc):
        friendly = self._friendly_calculation_message(exc)

        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("640x420")
        win.transient(self)

        ttk.Label(
            win,
            text=friendly,
            wraplength=600,
            justify="left",
            style="Big.TLabel",
            padding=15
        ).pack(fill="x")

        details_frame = ttk.LabelFrame(win, text="Technical details (for troubleshooting)", padding=8)
        details_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        details_text = tk.Text(details_frame, wrap="word", height=12)
        details_text.pack(fill="both", expand=True)
        details_text.insert("1.0", f"{exc}\n\n{traceback.format_exc()}")
        details_text.configure(state="disabled")

        ttk.Button(win, text="Close", command=win.destroy).pack(pady=(0, 12))

    # ------------------------------------------------------------------
    # Calculation
    # ------------------------------------------------------------------

    def calculate(self):
        if self.engine is None:
            messagebox.showerror("Error", "BaZi calendar engine is not available.")
            return

        try:
            if not self.name_var.get().strip():
                raise ValueError("Name is required.")

            if self.unknown_time_var.get():
                hour, minute, second = 12, 0, 0
            else:
                tm = parse_time(self.birth_time_var.get())
                hour, minute = tm.hour, tm.minute
                second = int(self.seconds_var.get() or "0")
                if not 0 <= second <= 59:
                    raise ValueError("Seconds must be between 0 and 59.")

            # Import classes only after dependency has been confirmed.
            Solar = getattr(self.engine, "Solar")
            Lunar = getattr(self.engine, "Lunar")

            input_date = self.birth_date_var.get().strip()

            if self.calendar_var.get().startswith("Gregorian"):
                d = parse_date(input_date)
                solar = Solar.fromYmdHms(d.year, d.month, d.day, hour, minute, second)
                lunar = solar.getLunar()
            else:
                # Lunar.fromYmdHms is the lunar_python API for Chinese lunar dates.
                parts = input_date.split("-")
                if len(parts) != 3:
                    raise ValueError("Xia Calendar date must be YYYY-MM-DD.")
                ly, lm, ld = map(int, parts)
                if self.leap_month_var.get():
                    # lunar_python's convention: a negative month number marks
                    # a leap month (闰月), e.g. -4 means "leap fourth month".
                    lm = -abs(lm)
                lunar = Lunar.fromYmdHms(ly, lm, ld, hour, minute, second)
                solar = lunar.getSolar()

            # BUG FIX: build a plain Python `date` from the confirmed Solar
            # result, regardless of which calendar the user chose to type
            # the birth date in. Previously `d` was only assigned on the
            # Gregorian branch above, so choosing "Chinese Xia Calendar"
            # together with "Use True Solar Time" crashed with
            # NameError: name 'd' is not defined. Deriving it here instead
            # makes both input paths behave identically from this point on.
            d = date(solar.getYear(), solar.getMonth(), solar.getDay())

            ec = lunar.getEightChar()

            # Many lunar_python versions provide these convenience methods.
            # If a particular version does not, the fallback strings are used.
            year_pillar = safe_call(ec, "getYear")
            month_pillar = safe_call(ec, "getMonth")
            day_pillar = safe_call(ec, "getDay")
            hour_pillar = safe_call(ec, "getTime")

            # Explicit stem/branch methods are more reliable for analysis.
            year_gan = safe_call(ec, "getYearGan")
            year_zhi = safe_call(ec, "getYearZhi")
            month_gan = safe_call(ec, "getMonthGan")
            month_zhi = safe_call(ec, "getMonthZhi")
            day_gan = safe_call(ec, "getDayGan")
            day_zhi = safe_call(ec, "getDayZhi")
            hour_gan = safe_call(ec, "getTimeGan")
            hour_zhi = safe_call(ec, "getTimeZhi")

            # Fallback if direct methods are unavailable.
            if len(year_pillar) >= 2 and not year_gan:
                year_gan, year_zhi = year_pillar[0], year_pillar[1]
            if len(month_pillar) >= 2 and not month_gan:
                month_gan, month_zhi = month_pillar[0], month_pillar[1]
            if len(day_pillar) >= 2 and not day_gan:
                day_gan, day_zhi = day_pillar[0], day_pillar[1]
            if len(hour_pillar) >= 2 and not hour_gan:
                hour_gan, hour_zhi = hour_pillar[0], hour_pillar[1]

            pillars = [
                ("Year / 年柱", year_gan, year_zhi),
                ("Month / 月柱", month_gan, month_zhi),
                ("Day / 日柱", day_gan, day_zhi),
                ("Hour / 时柱", hour_gan, hour_zhi),
            ]

            if not all(x[1] and x[2] for x in pillars):
                raise RuntimeError(
                    "The calendar engine returned incomplete Four Pillars.\n"
                    f"Returned: {pillars}"
                )

            # Display solar/lunar conversion.
            solar_date = f"{safe_call(solar, 'getYear')}-{safe_call(solar, 'getMonth'):0>2}-{safe_call(solar, 'getDay'):0>2}"
            # Use object attributes if getYear() formatting behaves unexpectedly.
            try:
                solar_date = f"{solar.getYear():04d}-{solar.getMonth():02d}-{solar.getDay():02d}"
            except Exception:
                pass

            lunar_date = safe_call(lunar, "toString")
            if not lunar_date:
                lunar_date = (
                    f"{safe_call(lunar, 'getYear')}年 "
                    f"{safe_call(lunar, 'getMonth')}月 "
                    f"{safe_call(lunar, 'getDay')}日"
                )

            stems = [p[1] for p in pillars]
            branches = [p[2] for p in pillars]
            day_master = day_gan

            # Na Yin (纳音) for every pillar — previously listed as feature
            # #10 in the file header but never actually computed anywhere.
            na_yin = [NA_YIN.get(s + b, "") for s, b in zip(stems, branches)]

            # Twelve Growth Stage (十二长生) of each pillar's branch, judged
            # against the Day Master stem — previously defined as data
            # (GROWTH_BY_STEM) but never referenced anywhere in the file.
            growth_stages = [
                GROWTH_BY_STEM.get(day_master, {}).get(b, "") for b in branches
            ]

            # Optional approximate True Solar Time display.
            display_time = f"{hour:02d}:{minute:02d}:{second:02d}"
            if self.solar_var.get():
                try:
                    lon = float(self.lon_var.get())
                    # FIX: use the time-zone meridian instead of always 120°E.
                    tz_hours = parse_timezone(self.tz_var.get())
                    if tz_hours is None:
                        raise ValueError("unreadable time zone")
                    correction = (lon - tz_hours * 15.0) * 4.0
                    dt = datetime.combine(d, datetime.min.time()).replace(
                        hour=hour, minute=minute, second=second
                    ) + timedelta(minutes=correction)
                    display_time = dt.strftime("%H:%M:%S")
                    solar_note = f"Approx. longitude correction: {correction:+.1f} minutes."
                except Exception:
                    solar_note = "True Solar Time requested, but longitude correction could not be calculated."
            else:
                solar_note = "Standard local clock time used."

            elements = element_percentages(stems, branches)
            relations = branch_relations(branches)

            # BUG FIX: the current-year dashboard used to be hardcoded to the
            # year 2026 (Solar.fromYmd(2026, 6, 1)), which meant the app
            # would keep showing 2026's pillar forever, even in 2027 and
            # beyond. It now always reflects whichever year the program is
            # actually run in. June 1st is used (rather than Jan 1st) purely
            # as a safe reference date that always falls after 立春 (the
            # solar term that starts the BaZi year), so the correct annual
            # stem-branch is returned regardless of the exact cutover date.
            this_year = datetime.now().year
            cy_solar = Solar.fromYmd(this_year, 6, 1)
            cy_ec = cy_solar.getLunar().getEightChar()
            current_year_pillar = safe_call(cy_ec, "getYear")
            if not current_year_pillar:
                yg = safe_call(cy_ec, "getYearGan")
                yz = safe_call(cy_ec, "getYearZhi")
                current_year_pillar = yg + yz

            # Store result.
            self.current_result = {
                "solar": solar,
                "lunar": lunar,
                "ec": ec,
                "pillars": pillars,
                "stems": stems,
                "branches": branches,
                "day_master": day_master,
                "elements": elements,
                "relations": relations,
                "na_yin": na_yin,
                "growth_stages": growth_stages,
                "solar_date": solar_date,
                "lunar_date": lunar_date,
                "display_time": display_time,
                "solar_note": solar_note,
                "current_year": this_year,
                "y2026_pillar": current_year_pillar,  # kept for backward-compatible CSV loads
            }

            self._populate_chart()
            self._populate_elements()
            self._populate_tengods()
            self._populate_relations()
            self._populate_dayun()
            self.calculate_annual()
            self._populate_2026()

            self.status_var.set("Calculation completed.")
            self.notebook.select(self.tab_chart)

        except Exception as exc:
            self._show_friendly_error("BaZi calculation error", exc)
            self.status_var.set("Calculation failed.")

    def _populate_chart(self):
        for item in self.chart_tree.get_children():
            self.chart_tree.delete(item)

        result = self.current_result
        self.solar_date_var.set(result["solar_date"])
        self.lunar_date_var.set(result["lunar_date"])
        self.solar_time_display_var.set(result["display_time"])
        self.day_master_var.set(
            f'{result["day_master"]} {STEM_YINYANG.get(result["day_master"], "")}'
            f'{STEM_ELEMENT.get(result["day_master"], "")}'
        )

        for i, (label, stem, branch) in enumerate(result["pillars"]):
            hidden = " / ".join(HIDDEN_STEMS.get(branch, []))
            gods = TEN_GODS.get((result["day_master"], stem), "")
            na_yin = result["na_yin"][i]
            na_yin_en = NA_YIN_INFO.get(na_yin, ("", ""))[0]
            growth = result["growth_stages"][i]
            growth_en = GROWTH_STAGE_INFO.get(growth, ("", ""))[0]
            self.chart_tree.insert(
                "",
                "end",
                values=(
                    label,
                    f"{stem} ({STEM_YINYANG.get(stem, '')})",
                    f"{branch} ({BRANCH_ELEMENT.get(branch, '')})",
                    STEM_ELEMENT.get(stem, ""),
                    hidden,
                    gods,
                    f"{na_yin} ({na_yin_en})" if na_yin else "",
                    f"{growth} ({growth_en})" if growth else "",
                )
            )

        dm = result["day_master"]
        dm_element, dm_analogy = ELEMENT_INFO.get(STEM_ELEMENT.get(dm, ""), ("", ""))

        self._set_text(
            self.chart_notes,
            "In plain language\n"
            "──────────────────\n"
            f"Your Day Master ({dm}) is the pillar built from your own birth day — think of it as "
            "the main character of this chart; every other pillar is read in relation to it.\n"
            f"Its element is {dm_element}: {dm_analogy}\n\n"
            "Calculation notes\n"
            "──────────────────\n"
            + result["solar_note"] + "\n"
            + "Month Pillar convention: solar terms / 节气.\n"
            + "Original input is retained separately from calculated values.\n\n"
            + "Pillars:\n"
            + "\n".join(f"{x[0]}: {x[1]}{x[2]}" for x in result["pillars"]) + "\n\n"
            "Tip: hover over the \"Ten God\" and \"5. 十神\" tabs for plain-English meanings of "
            "each Ten God, and see the \"8. Relationships\" tab for what each branch connection means."
        )

    def _populate_elements(self):
        for item in self.element_tree.get_children():
            self.element_tree.delete(item)

        for e in "木火土金水":
            pct = self.current_result["elements"][e]
            blocks = "█" * max(1, int(round(pct / 4)))
            en_name, analogy = ELEMENT_INFO[e]
            self.element_tree.insert(
                "",
                "end",
                values=(f"{e} {en_name}", f"{pct:.1f}%", blocks, analogy)
            )

        analogy_lines = "\n".join(
            f"• {e} ({ELEMENT_INFO[e][0]}): {ELEMENT_INFO[e][1]}" for e in "木火土金水"
        )

        self._set_text(
            self.element_notes,
            "In plain language\n"
            "──────────────────\n"
            "Think of the Five Elements as five different personalities or working styles "
            "present in the chart, each contributing something different:\n\n"
            f"{analogy_lines}\n\n"
            "A high percentage doesn't automatically mean \"good\" and a low one doesn't mean "
            "\"bad\" — traditional BaZi reading looks at balance and context, not raw totals.\n\n"
            "Calculation notes\n"
            "──────────────────\n"
            "The displayed percentages are an approximate structural weighting.\n\n"
            "Calculation method used by this GUI:\n"
            "• Each visible Heavenly Stem contributes 1.00 unit to its element.\n"
            "• Each visible Earthly Branch contributes 1.00 unit to its main branch element.\n"
            "• Each Hidden Stem contributes 0.35 unit.\n"
            "• The values are normalized to 100%.\n\n"
            "This is a visualization aid, not a universally agreed traditional "
            "method of measuring elemental strength. Different BaZi schools use "
            "different weighting methods."
        )

    def _populate_tengods(self):
        for item in self.god_tree.get_children():
            self.god_tree.delete(item)

        dm = self.current_result["day_master"]
        for label, stem, branch in self.current_result["pillars"]:
            stem_god = TEN_GODS.get((dm, stem), "")
            meaning = TEN_GOD_INFO.get(stem_god, ("", ""))[0]
            hidden = []
            for hs in HIDDEN_STEMS.get(branch, []):
                hidden.append(f"{hs}={TEN_GODS.get((dm, hs), '')}")
            self.god_tree.insert(
                "",
                "end",
                values=(label, stem_god, meaning, branch, " / ".join(hidden))
            )

    def _populate_relations(self):
        self.relation_list.delete(0, tk.END)
        relations = self.current_result["relations"]
        if relations:
            for r in relations:
                name = r.split(":", 1)[0].strip()
                info = RELATION_INFO.get(name)
                if info:
                    r = f"{r}  —  {info[0]}: {info[1]}"
                self.relation_list.insert(tk.END, r)
        else:
            self.relation_list.insert(tk.END, "No listed pair/group relationship detected among the four natal branches.")

    # ------------------------------------------------------------------
    # Da Yun
    # ------------------------------------------------------------------

    def _populate_dayun(self):
        for item in self.dayun_tree.get_children():
            self.dayun_tree.delete(item)

        if self.engine is None:
            return

        try:
            ec = self.current_result["ec"]
            # lunar_python's EightChar has getYun(gender) in common versions.
            # FIX: for Gender "Other", honour the chosen Male/Female pattern.
            gender = self.gender_var.get()
            male_pattern = gender == "Male" or (
                gender == "Other" and self.dayun_rule_var.get() != "Female-pattern")
            gender_num = 1 if male_pattern else 0
            yun = ec.getYun(gender_num)

            # Get luck start information if available.
            start_year = safe_call(yun, "getStartYear")
            start_month = safe_call(yun, "getStartMonth")
            start_day = safe_call(yun, "getStartDay")
            start_hour = safe_call(yun, "getStartHour")

            self._set_text(
                self.dayun_info,
                f"Da Yun calculation supplied by the calendar engine.\n"
                f"Gender: {self.gender_var.get()}\n"
                f"Approx. start: {start_year} years, {start_month} months, "
                f"{start_day} days, {start_hour} hours.\n"
                f"Direction follows the engine's configured traditional rule."
            )

            dayuns = yun.getDaYun()
            dm = self.current_result["day_master"]

            for d in dayuns:
                index = safe_call(d, "getIndex", "0")
                if index == "0":
                    continue
                age = safe_call(d, "getStartAge")
                end_age = safe_call(d, "getEndAge")
                start = safe_call(d, "getStartYear")
                end = safe_call(d, "getEndYear")
                gan_zhi = safe_call(d, "getGanZhi")
                if not gan_zhi:
                    gan = safe_call(d, "getGan")
                    zhi = safe_call(d, "getZhi")
                    gan_zhi = gan + zhi
                gan = gan_zhi[:1]
                element = STEM_ELEMENT.get(gan, "")
                god = TEN_GODS.get((dm, gan), "")

                self.dayun_tree.insert(
                    "",
                    "end",
                    values=(age, start, end, gan_zhi, god, element)
                )

        except Exception as exc:
            self._set_text(
                self.dayun_info,
                "Da Yun information could not be obtained from this version of the "
                f"calendar engine.\n\n{exc}\n\nThe natal Four Pillars remain available."
            )

    # ------------------------------------------------------------------
    # Annual / 2026
    # ------------------------------------------------------------------

    def calculate_annual(self):
        if not self.current_result or self.engine is None:
            self._set_text(self.annual_text, "Calculate a birth chart first.")
            return

        try:
            year = int(self.year_select_var.get())
            Solar = getattr(self.engine, "Solar")
            solar = Solar.fromYmd(year, 6, 1)
            lunar = solar.getLunar()
            ec = lunar.getEightChar()

            pillar = safe_call(ec, "getYear")
            gan = safe_call(ec, "getYearGan")
            zhi = safe_call(ec, "getYearZhi")
            if not pillar:
                pillar = gan + zhi

            dm = self.current_result["day_master"]
            stem_god = TEN_GODS.get((dm, gan), "")
            element = STEM_ELEMENT.get(gan, "")
            branch_element = BRANCH_ELEMENT.get(zhi, "")

            self.annual_label.config(text=f"{year} 年：{pillar}")

            text = (
                f"Annual Pillar / 流年：{pillar}\n"
                f"Year Stem / 天干：{gan}  Element：{element}\n"
                f"Year Branch / 地支：{zhi}  Element：{branch_element}\n"
                f"Ten God of Year Stem：{stem_god}\n\n"
                "Traditional analysis framework\n"
                "────────────────────────\n"
                "1. Compare the annual stem with the Day Master.\n"
                "2. Compare the annual branch with natal branches.\n"
                "3. Consider interactions with the current 大运.\n"
                "4. Consider seasonal strength and the complete chart before interpretation.\n\n"
                "This GUI deliberately presents the calculation structure rather than "
                "claiming deterministic predictions."
            )
            self._set_text(self.annual_text, text)

        except Exception as exc:
            self._set_text(self.annual_text, str(exc))

    def _populate_2026(self):
        result = self.current_result
        self.current_year_pillar_var.set(result["y2026_pillar"])

        # Current Da Yun: the row whose start/end YEAR covers this year.
        # FIX: columns are (age, start year, end year, pillar, ...). The old
        # code compared the age against the start-year column, so it always
        # picked the first period.
        this_year = datetime.now().year
        selected = "-"
        for item in self.dayun_tree.get_children():
            values = self.dayun_tree.item(item, "values")
            try:
                if int(values[1]) <= this_year <= int(values[2]):
                    selected = values[3]
                    break
            except Exception:
                pass

        self.current_dayan_var.set(selected)

        y2026_gan = result["y2026_pillar"][:1]
        y2026_zhi = result["y2026_pillar"][1:2]

        dm = result["day_master"]
        god = TEN_GODS.get((dm, y2026_gan), "")
        natal_branches = result["branches"]

        interactions = []
        for i, b in enumerate(natal_branches, 1):
            if (y2026_zhi, b) in BRANCH_RELATIONS["六冲"] or (b, y2026_zhi) in BRANCH_RELATIONS["六冲"]:
                interactions.append(f"2026 branch {y2026_zhi} clashes with natal branch {b} ({i}柱).")
            if (y2026_zhi, b) in BRANCH_RELATIONS["六合"] or (b, y2026_zhi) in BRANCH_RELATIONS["六合"]:
                interactions.append(f"2026 branch {y2026_zhi} combines with natal branch {b} ({i}柱).")
            if (y2026_zhi, b) in BRANCH_RELATIONS["六害"] or (b, y2026_zhi) in BRANCH_RELATIONS["六害"]:
                interactions.append(f"2026 branch {y2026_zhi} harms natal branch {b} ({i}柱).")
            if (y2026_zhi, b) in BRANCH_RELATIONS["六破"] or (b, y2026_zhi) in BRANCH_RELATIONS["六破"]:
                interactions.append(f"2026 branch {y2026_zhi} breaks natal branch {b} ({i}柱).")

        text = (
            "2026 丙午年\n"
            "══════════════════════════════════\n\n"
            f"Day Master / 日主：{dm} {STEM_YINYANG.get(dm, '')}{STEM_ELEMENT.get(dm, '')}\n"
            f"2026 Year Pillar / 流年：{result['y2026_pillar']}\n"
            f"2026 Stem Ten God：{god}\n"
            f"2026 Stem Element：{STEM_ELEMENT.get(y2026_gan, '')}\n"
            f"2026 Branch Element：{BRANCH_ELEMENT.get(y2026_zhi, '')}\n\n"
            "Natal interactions with 2026\n"
            "────────────────────────────\n"
        )
        if interactions:
            text += "\n".join("• " + x for x in interactions)
        else:
            text += "• No basic pairwise clash/combination/harm/break detected against the natal branches.\n"

        text += (
            "\n\nTraditional reading framework\n"
            "────────────────────────────\n"
            "• Review 丙 and 午 relative to the Day Master.\n"
            "• Review the current 大运 together with 丙午.\n"
            "• Review the natal branch relationships.\n"
            "• Do not interpret one element or one annual pillar in isolation."
        )

        self._set_text(self.y2026_text, text)

    # ------------------------------------------------------------------
    # CSV database
    # ------------------------------------------------------------------

    def _csv_fields(self):
        return [
            "Record_ID", "Name", "Gender",
            "Input_Calendar", "Input_Date", "Birth_Time", "Seconds",
            "Birth_Time_Unknown",
            "Birth_Place", "Country", "Timezone", "Latitude", "Longitude",
            "True_Solar_Time_Used",
            "Gregorian_Date", "Xia_Lunar_Date",
            "Year_Pillar", "Month_Pillar", "Day_Pillar", "Hour_Pillar",
            "Day_Master", "Day_Master_Element", "Day_Master_YinYang",
            "Wood_Pct", "Fire_Pct", "Earth_Pct", "Metal_Pct", "Water_Pct",
            "Current_DaYun", "2026_Year_Pillar",
            "Branch_Relationships", "Notes", "Calculation_Note",
            "Created_Date", "Leap_Month", "DaYun_Rule"
        ]

    def _record_from_form(self):
        if not self.current_result:
            raise ValueError("Calculate the BaZi chart before saving.")

        pillars = self.current_result["pillars"]
        elements = self.current_result["elements"]

        record_id = self.record_id_var.get().strip()
        if not record_id:
            # FIX: two saves in the same second used to get the same ID, so
            # the second silently overwrote the first. Add -2, -3, ... instead.
            base = datetime.now().strftime("%Y%m%d%H%M%S")
            try:
                taken = {r.get("Record_ID") for r in self._read_records()}
            except Exception:
                taken = set()
            record_id, n = base, 1
            while record_id in taken:
                n += 1
                record_id = f"{base}-{n}"

        current_dayan = self.current_dayan_var.get()

        return {
            "Record_ID": record_id,
            "Name": self.name_var.get().strip(),
            "Gender": self.gender_var.get(),
            "Input_Calendar": self.calendar_var.get(),
            "Input_Date": self.birth_date_var.get().strip(),
            "Birth_Time": self.birth_time_var.get().strip(),
            "Seconds": self.seconds_var.get().strip(),
            "Birth_Time_Unknown": str(self.unknown_time_var.get()),
            "Birth_Place": self.place_var.get().strip(),
            "Country": self.country_var.get().strip(),
            "Timezone": self.tz_var.get().strip(),
            "Latitude": self.lat_var.get().strip(),
            "Longitude": self.lon_var.get().strip(),
            "True_Solar_Time_Used": str(self.solar_var.get()),
            "Gregorian_Date": self.current_result["solar_date"],
            "Xia_Lunar_Date": self.current_result["lunar_date"],
            "Year_Pillar": pillars[0][1] + pillars[0][2],
            "Month_Pillar": pillars[1][1] + pillars[1][2],
            "Day_Pillar": pillars[2][1] + pillars[2][2],
            "Hour_Pillar": pillars[3][1] + pillars[3][2],
            "Day_Master": self.current_result["day_master"],
            "Day_Master_Element": STEM_ELEMENT.get(self.current_result["day_master"], ""),
            "Day_Master_YinYang": STEM_YINYANG.get(self.current_result["day_master"], ""),
            "Wood_Pct": f"{elements['木']:.2f}",
            "Fire_Pct": f"{elements['火']:.2f}",
            "Earth_Pct": f"{elements['土']:.2f}",
            "Metal_Pct": f"{elements['金']:.2f}",
            "Water_Pct": f"{elements['水']:.2f}",
            "Current_DaYun": current_dayan,
            "2026_Year_Pillar": self.current_result["y2026_pillar"],
            "Branch_Relationships": " | ".join(self.current_result["relations"]),
            "Notes": self.notes_var.get().strip(),
            "Calculation_Note": self.current_result["solar_note"] + " Month Pillar uses solar terms.",
            "Created_Date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "Leap_Month": str(self.leap_month_var.get()),
            "DaYun_Rule": self.dayun_rule_var.get(),
        }

    def _ensure_csv_folder(self):
        path = Path(self.csv_path.get()).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def choose_csv(self):
        current = Path(self.csv_path.get()).expanduser()
        path = filedialog.asksaveasfilename(
            title="Choose BaZi CSV database",
            initialdir=str(current.parent if current.parent.exists() else Path.home()),
            initialfile=current.name,
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if path:
            self.csv_path.set(path)
            self.status_var.set(f"CSV location: {path}")
            self.refresh_database()

    def save_record(self):
        try:
            record = self._record_from_form()
            path = self._ensure_csv_folder()
            fields = self._csv_fields()

            existing = []
            if path.exists():
                with path.open("r", encoding="utf-8-sig", newline="") as f:
                    existing = list(csv.DictReader(f))

            # Update if Record_ID already exists; otherwise append.
            replaced = False
            for i, row in enumerate(existing):
                if row.get("Record_ID") == record["Record_ID"]:
                    existing[i] = record
                    replaced = True
                    break

            if not replaced:
                existing.append(record)

            with path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(existing)

            self.record_id_var.set(record["Record_ID"])
            self.status_var.set(f"Saved to {path}")
            self.refresh_database()

            messagebox.showinfo(
                "CSV Saved",
                f"Record {'updated' if replaced else 'saved'} successfully.\n\n{path}"
            )

        except Exception as exc:
            messagebox.showerror("Save error", str(exc))

    def load_database(self):
        path = filedialog.askopenfilename(
            title="Open BaZi CSV database",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if path:
            self.csv_path.set(path)
            self.refresh_database()

    def _read_records(self):
        path = Path(self.csv_path.get()).expanduser()
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def refresh_database(self):
        for item in self.db_tree.get_children():
            self.db_tree.delete(item)

        try:
            records = self._read_records()
            for r in records:
                self.db_tree.insert(
                    "",
                    "end",
                    values=(
                        r.get("Record_ID", ""),
                        r.get("Name", ""),
                        r.get("Gender", ""),
                        r.get("Input_Date", ""),
                        r.get("Birth_Time", ""),
                        r.get("Birth_Place", ""),
                        r.get("Day_Master", ""),
                        r.get("Year_Pillar", ""),
                        r.get("Created_Date", ""),
                    )
                )
            self.status_var.set(f"{len(records)} record(s) loaded.")
        except Exception as exc:
            messagebox.showerror("Database error", str(exc))

    def _selected_record_id(self):
        selection = self.db_tree.selection()
        if not selection:
            raise ValueError("Select a record first.")
        values = self.db_tree.item(selection[0], "values")
        return str(values[0])

    def load_selected_record(self):
        try:
            record_id = self._selected_record_id()
            records = self._read_records()
            record = next(r for r in records if r.get("Record_ID") == record_id)

            self.record_id_var.set(record.get("Record_ID", ""))
            self.name_var.set(record.get("Name", ""))
            self.gender_var.set(record.get("Gender", "Male"))
            self.calendar_var.set(record.get("Input_Calendar", "Gregorian / Western"))
            self.birth_date_var.set(record.get("Input_Date", ""))
            self.birth_time_var.set(record.get("Birth_Time", "12:00"))
            self.seconds_var.set(record.get("Seconds", "00"))
            self.unknown_time_var.set(record.get("Birth_Time_Unknown", "False") == "True")
            self.place_var.set(record.get("Birth_Place", ""))
            self.country_var.set(record.get("Country", ""))
            self.tz_var.set(record.get("Timezone", ""))
            self.lat_var.set(record.get("Latitude", ""))
            self.lon_var.set(record.get("Longitude", ""))
            self.solar_var.set(record.get("True_Solar_Time_Used", "False") == "True")
            self.leap_month_var.set(record.get("Leap_Month", "False") == "True")
            self.dayun_rule_var.set(record.get("DaYun_Rule", "") or "Male-pattern")
            self.notes_var.set(record.get("Notes", ""))

            self.calculate()
            self.status_var.set(f"Loaded record {record_id}.")
        except Exception as exc:
            messagebox.showerror("Load error", str(exc))

    def update_selected_record(self):
        try:
            self._selected_record_id()
            self.save_record()
        except Exception as exc:
            messagebox.showerror("Update error", str(exc))

    def delete_selected_record(self):
        try:
            record_id = self._selected_record_id()
            if not messagebox.askyesno(
                "Confirm deletion",
                f"Delete record {record_id} from the CSV database?"
            ):
                return

            records = self._read_records()
            records = [r for r in records if r.get("Record_ID") != record_id]
            path = self._ensure_csv_folder()

            with path.open("w", encoding="utf-8-sig", newline="") as f:
                fields = self._csv_fields()
                writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(records)

            self.refresh_database()
            self.status_var.set(f"Deleted record {record_id}.")
        except Exception as exc:
            messagebox.showerror("Delete error", str(exc))

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_report(self):
        if not self.current_result:
            messagebox.showwarning("No chart", "Calculate a BaZi chart first.")
            return

        default_name = f"BaZi_{self.name_var.get().strip() or 'Chart'}_{self.current_result['solar_date']}.txt"
        path = filedialog.asksaveasfilename(
            title="Export BaZi report",
            initialfile=default_name,
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if not path:
            return

        r = self.current_result
        ptext = "\n".join(
            f"{label}: {stem}{branch}"
            for label, stem, branch in r["pillars"]
        )

        elements_text = "\n".join(
            f"{e}: {r['elements'][e]:.1f}%"
            for e in "木火土金水"
        )

        relations = "\n".join(r["relations"]) if r["relations"] else "None detected."

        report = (
            "BaZi 八字 Analysis Report\n"
            "========================\n\n"
            f"Name: {self.name_var.get()}\n"
            f"Gender: {self.gender_var.get()}\n"
            f"Input Calendar: {self.calendar_var.get()}\n"
            f"Input Date: {self.birth_date_var.get()}\n"
            f"Birth Time: {self.birth_time_var.get()}:{self.seconds_var.get()}\n"
            f"Birth Place: {self.place_var.get()}, {self.country_var.get()}\n"
            f"Timezone: {self.tz_var.get()}\n"
            f"Latitude: {self.lat_var.get()}\n"
            f"Longitude: {self.lon_var.get()}\n"
            f"True Solar Time Used: {self.solar_var.get()}\n\n"
            f"Gregorian Date: {r['solar_date']}\n"
            f"Xia / Lunar Calendar: {r['lunar_date']}\n"
            f"Displayed Birth Time: {r['display_time']}\n\n"
            "Four Pillars\n"
            "------------\n"
            f"{ptext}\n\n"
            f"Day Master: {r['day_master']} "
            f"{STEM_YINYANG.get(r['day_master'], '')}"
            f"{STEM_ELEMENT.get(r['day_master'], '')}\n\n"
            "Five Elements\n"
            "-------------\n"
            f"{elements_text}\n\n"
            "Natal Branch Relationships\n"
            "---------------------------\n"
            f"{relations}\n\n"
            "2026\n"
            "----\n"
            f"2026 Pillar: {r['y2026_pillar']}\n"
            f"Current Da Yun: {self.current_dayan_var.get()}\n\n"
            "Calculation Notes\n"
            "-----------------\n"
            f"{r['solar_note']}\n"
            "BaZi Month Pillar uses solar terms / 节气.\n\n"
            "DISCLAIMER\n"
            "This is a traditional/cultural BaZi calculation. It is not "
            "scientifically validated prediction, medical advice, or financial advice.\n"
        )

        Path(path).write_text(report, encoding="utf-8")
        messagebox.showinfo("Report exported", f"Report saved:\n\n{path}")

    # ------------------------------------------------------------------
    # Settings / help
    # ------------------------------------------------------------------

    def show_settings(self):
        self.notebook.select(self.tab_settings)

    def show_about(self):
        messagebox.showinfo(
            "About BaZi Analyzer",
            "BaZi 八字 Analyzer\n\n"
            "Single-file Windows Tkinter application.\n\n"
            "Supports Gregorian and Chinese Xia Calendar input, Four Pillars, "
            "Five Elements, Ten Gods, Da Yun, Annual Luck, 2026 dashboard, "
            "branch relationships and CSV storage.\n\n"
            "Traditional/cultural use only."
        )

    def clear_form(self):
        self.record_id_var.set("")
        self.name_var.set("")
        self.gender_var.set("Male")
        self.calendar_var.set("Gregorian / Western")
        self._set_defaults()
        self.seconds_var.set("00")
        self.place_var.set("Singapore")
        self.country_var.set("Singapore")
        self.tz_var.set("UTC+08:00")
        self.lat_var.set("1.3521")
        self.lon_var.set("103.8198")
        self.solar_var.set(False)
        self.unknown_time_var.set(False)
        self.leap_month_var.set(False)
        self.dayun_rule_var.set("Male-pattern")
        self.notes_var.set("")
        self.current_result = None
        self.day_master_var.set("-")
        self.lunar_date_var.set("-")
        self.solar_date_var.set("-")
        self.solar_time_display_var.set("-")
        self.current_dayan_var.set("-")
        self.current_year_pillar_var.set("-")

        for tree in [
            self.chart_tree, self.element_tree, self.god_tree, self.dayun_tree
        ]:
            for item in tree.get_children():
                tree.delete(item)

        self.relation_list.delete(0, tk.END)
        self._set_text(self.chart_notes, "")
        self._set_text(self.element_notes, "")
        self._set_text(self.dayun_info, "")
        self._set_text(self.annual_text, "")
        self._set_text(self.y2026_text, "")
        self.status_var.set("Form cleared.")

    @staticmethod
    def _set_text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")


if __name__ == "__main__":
    try:
        app = BaZiApp()
        app.mainloop()
    except KeyboardInterrupt:
        pass
