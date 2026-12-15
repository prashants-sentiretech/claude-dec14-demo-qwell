"""Writes the files the pack's scorers read, and runs the scorers."""
import subprocess
import sys

from .config import PACK, ROOT, to_csv
from .db import all_
from .impact import survey_view

OUT = ROOT / "exports"


def export_dedupe():
    OUT.mkdir(exist_ok=True)
    rows = all_("SELECT platform, platform_id, file_line FROM platform_rows WHERE status = 'duplicate' ORDER BY platform, file_line")
    path = OUT / "duplicates.csv"
    path.write_text(to_csv(rows, ["platform", "platform_id", "file_line"]), encoding="utf-8")
    return path


def export_survey(audience="public"):
    OUT.mkdir(exist_ok=True)
    v = survey_view(audience)
    path = OUT / "external_survey_view.csv"
    path.write_text(to_csv(v["rows"] + v["withheld"], ["period", "area", "segment", "measure", "n", "value"]), encoding="utf-8")
    return path


def score(kind):
    path = export_dedupe() if kind == "dedupe" else export_survey()
    script = PACK / "tools" / ("score_dedupe.py" if kind == "dedupe" else "score_disclosure.py")
    r = subprocess.run([sys.executable, str(script), str(path)], capture_output=True, text=True, timeout=60)
    return {"scorer": script.name, "file": str(path.relative_to(ROOT)), "exit_code": r.returncode, "pass": r.returncode == 0,
            "output": (r.stdout or r.stderr).strip()}
