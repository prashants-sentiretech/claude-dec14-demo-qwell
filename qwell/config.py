"""Paths, .env loading and readers for the starter pack's data files."""
import csv
import io
import json
import os
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Minimal .env loader: KEY=value lines. Variables already in the environment win.
_env = ROOT / ".env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

PACK = (ROOT / os.environ.get("QWELL_PACK_DIR", "../claudeimpactlabATX")).resolve()
DATA = PACK / "data"
DB_PATH = Path(os.environ.get("QWELL_DB") or ROOT / "data" / "qwell.db")


def _guard(rel):
    # The pack's answer keys are for its scorers only.
    if "answer-keys" in Path(rel).parts:
        raise PermissionError(f"refusing to read answer key: {rel}")
    return DATA / rel


def read_text(rel):
    return _guard(rel).read_text(encoding="utf-8")


def read_json(rel):
    return json.loads(read_text(rel))


def read_jsonl(rel):
    return [json.loads(l) for l in read_text(rel).splitlines() if l.strip()]


def read_csv(rel):
    """Rows as dicts, each with `_line` (the file line number, header = 1)."""
    rows = []
    for i, row in enumerate(csv.DictReader(io.StringIO(read_text(rel))), start=2):
        row["_line"] = i
        rows.append(row)
    return rows


def to_csv(rows, cols):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})
    return out.getvalue()


def rng(seed):
    """Seeded generator so demo data is the same on every seed."""
    return random.Random(seed)


def round2(n):
    return round(float(n) * 100) / 100
