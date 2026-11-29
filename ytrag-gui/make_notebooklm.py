"""
make_notebooklm.py - combine a ytrag output folder into one file for NotebookLM (Gemini Notebook).

    Windows: drag a ytrag-<Channel> folder (or the folder that holds several) onto
             Make-NotebookLM-file.bat, or double-click it and choose the folder.
    Terminal: py make_notebooklm.py "C:\\path\\to\\ytrag-Channel" [--max-words 480000]

NotebookLM takes sources of up to 500,000 words and 200 MB. If the whole channel fits, you
get one file; if not, the fewest files that fit, split between videos (never inside one).
The result is written to ytrag-<Channel>\\notebooklm\\.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ytrag_core as core  # noqa: E402


def choose_folder():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except tk.TclError:
            pass
        start = core.load_settings().get("outdir") or str(Path.home())
        path = filedialog.askdirectory(initialdir=start if Path(start).is_dir() else str(Path.home()),
                                       title="Choose the ytrag output folder to combine for NotebookLM")
        root.destroy()
        return path or None
    except Exception:
        try:
            return input("Folder to combine: ").strip().strip('"') or None
        except EOFError:
            return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Combine ytrag output into NotebookLM-sized file(s).")
    ap.add_argument("folders", nargs="*", help="ytrag-<Channel> folder(s), or a folder that contains them")
    ap.add_argument("--max-words", type=int, default=480_000,
                    help="most words per file (NotebookLM's limit is 500,000; default 480,000)")
    ap.add_argument("--spanish", action="store_true", help="keep ytrag's original Spanish labels")
    ap.add_argument("--no-open", action="store_true", help="don't open the result folder")
    args = ap.parse_args(argv)

    folders = args.folders or [choose_folder()]
    folders = [f for f in folders if f]
    if not folders:
        print("No folder chosen.")
        return 1

    made, first_folder = 0, None
    for folder in folders:
        projects = core.find_projects(folder)
        if not projects:
            print(f"No ytrag output found in: {folder}")
            print("  Choose a ytrag-<Channel> folder, or the folder that contains them.")
            continue
        for proj in projects:
            res = core.make_notebooklm(proj, args.max_words, english=not args.spanish)
            print("\n".join(core.describe_notebooklm(res)))
            print()
            if res["files"]:
                made += len(res["files"])
                first_folder = first_folder or res["folder"]

    if made and first_folder and not args.no_open:
        try:
            core.open_in_file_manager(first_folder)
        except Exception:
            pass
    if made:
        print("Upload the file(s) in the notebooklm folder to NotebookLM as sources.")
    return 0 if made else 1


if __name__ == "__main__":
    sys.exit(main())
