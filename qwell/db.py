"""SQLite store. Personal fields are encrypted at rest with AES-256-GCM; emails also get an
HMAC-SHA256 blind index so records can be matched without decrypting."""
import base64
import hashlib
import hmac
import os
import sqlite3
import threading

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import DB_PATH

_raw = os.environ.get("QWELL_DATA_KEY")
if not _raw:
    raise SystemExit("QWELL_DATA_KEY is missing. Run `python app.py setup` first.")
_MASTER = base64.b64decode(_raw)
if len(_MASTER) != 32:
    raise SystemExit("QWELL_DATA_KEY must be 32 bytes, base64-encoded.")


def _subkey(label):
    # Separate keys: the index key can't decrypt, the encryption key can't rebuild the index.
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=label).derive(_MASTER)


_AES = AESGCM(_subkey(b"qwell-hub/enc"))
_IDX = _subkey(b"qwell-hub/idx")


def encrypt(value):
    if value is None or value == "":
        return value if value is not None else None
    iv = os.urandom(12)
    return "enc:" + base64.b64encode(iv + _AES.encrypt(iv, str(value).encode("utf-8"), None)).decode()


def decrypt(value):
    if not isinstance(value, str) or not value.startswith("enc:"):
        return value
    buf = base64.b64decode(value[4:])
    return _AES.decrypt(buf[:12], buf[12:], None).decode("utf-8")


def blind_index(email):
    if not email:
        return None
    return hmac.new(_IDX, email.strip().lower().encode(), hashlib.sha256).hexdigest()[:32]


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS relationships (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL,
  name_enc TEXT, email_enc TEXT, email_idx TEXT, phone_enc TEXT, zip_enc TEXT,
  display_name TEXT, org_type TEXT, city TEXT, neighborhood TEXT, stage TEXT, source TEXT, owner_role TEXT,
  tier TEXT, annual_usd REAL, renewal_date TEXT, website TEXT,
  donor_type TEXT, recurring_monthly_usd REAL, also_volunteers INTEGER,
  first_gift_date TEXT, merged_into TEXT, notes_enc TEXT
);
CREATE INDEX IF NOT EXISTS rel_email ON relationships(email_idx);
CREATE TABLE IF NOT EXISTS gifts (
  id TEXT PRIMARY KEY, donor_id TEXT, date TEXT, amount REAL, campaign TEXT, method TEXT,
  recurring INTEGER, program_id TEXT, source TEXT, platform TEXT, platform_id TEXT
);
CREATE INDEX IF NOT EXISTS gifts_donor ON gifts(donor_id);
CREATE TABLE IF NOT EXISTS platform_rows (
  platform TEXT, platform_id TEXT, file_line INTEGER, at TEXT, amount REAL, email_idx TEXT,
  designation TEXT, reference TEXT, recurring TEXT, payout_date TEXT, receipt_status TEXT,
  status TEXT, matched_gift TEXT, duplicate_of TEXT, note TEXT, PRIMARY KEY (platform, file_line)
);
CREATE TABLE IF NOT EXISTS prefs_history (
  id TEXT PRIMARY KEY, entity_id TEXT, email_idx TEXT, purpose TEXT, old_status TEXT, new_status TEXT,
  channel TEXT, effective_at TEXT, ts INTEGER, source TEXT, note TEXT
);
CREATE INDEX IF NOT EXISTS prefs_email ON prefs_history(email_idx, purpose);
CREATE TABLE IF NOT EXISTS dnc (entity_id TEXT, email_idx TEXT, reason TEXT, added_at TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY, entity_id TEXT, at TEXT, kind TEXT, direction TEXT, channel TEXT,
  from_role TEXT, subject TEXT, body_enc TEXT, source_ref TEXT, origin TEXT, ts INTEGER
);
CREATE INDEX IF NOT EXISTS msg_entity ON messages(entity_id, ts);
CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY, business_id TEXT, source_type TEXT, title TEXT, published TEXT, url TEXT,
  decision_maker_role TEXT, contact_route TEXT, signal TEXT, confidence TEXT, notes TEXT, page_md TEXT
);
CREATE TABLE IF NOT EXISTS capacity (donor_id TEXT, evidence_type TEXT, detail TEXT, date TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS campaigns (
  id TEXT PRIMARY KEY, name TEXT, start TEXT, "end" TEXT, goal TEXT, goal_usd REAL, audience TEXT,
  channels TEXT, story_angle TEXT, owner_role TEXT, status TEXT, purpose TEXT,
  spend_usd REAL, sends INTEGER, opens INTEGER, gifts INTEGER, raised_usd REAL
);
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY, date TEXT, type TEXT, neighborhood TEXT, headcount INTEGER, volunteers INTEGER,
  sponsor_ids TEXT, rsvps INTEGER, expenses_json TEXT, expenses_usd REAL, raised_usd REAL, inkind_usd REAL
);
CREATE TABLE IF NOT EXISTS programs (id TEXT PRIMARY KEY, name TEXT, description TEXT, owner_role TEXT);
CREATE TABLE IF NOT EXISTS ledger (program_id TEXT, month TEXT, category TEXT, amount REAL);
CREATE TABLE IF NOT EXISTS program_updates (
  id TEXT PRIMARY KEY, date TEXT, program_id TEXT, title TEXT, body TEXT, numbers_json TEXT, status TEXT, verified_by TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY, created_at TEXT, agent TEXT, run_id TEXT, entity_id TEXT, channel TEXT, purpose TEXT,
  subject TEXT, body_enc TEXT, facts_json TEXT, checks_json TEXT, status TEXT, generated_by TEXT,
  decided_at TEXT, decided_by TEXT, outbox_json TEXT, reason TEXT, related_id TEXT, next_json TEXT
);
CREATE TABLE IF NOT EXISTS handoffs (
  id TEXT PRIMARY KEY, created_at TEXT, entity_id TEXT, reason TEXT, to_role TEXT, source_ref TEXT,
  summary TEXT, status TEXT, run_id TEXT, prep_json TEXT, decision TEXT
);
CREATE TABLE IF NOT EXISTS prospects (
  business_id TEXT PRIMARY KEY, verdict TEXT, score INTEGER, reasons_json TEXT, evidence_json TEXT,
  next_action_json TEXT, run_id TEXT, as_of TEXT
);
CREATE TABLE IF NOT EXISTS agent_runs (
  run_id TEXT PRIMARY KEY, agent TEXT, at TEXT, as_of TEXT, status TEXT, envelope_json TEXT,
  model TEXT, input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL
);
CREATE TABLE IF NOT EXISTS impact_rows (tbl TEXT, week_start TEXT, key TEXT, row_json TEXT, provenance TEXT);
CREATE INDEX IF NOT EXISTS impact_tbl ON impact_rows(tbl, week_start);
CREATE TABLE IF NOT EXISTS impact_meta (tbl TEXT PRIMARY KEY, rows_json TEXT);
CREATE TABLE IF NOT EXISTS ingests (week_start TEXT PRIMARY KEY, at TEXT, summary_json TEXT);
CREATE TABLE IF NOT EXISTS sponsor_view (period_start TEXT PRIMARY KEY, received INTEGER, fulfilled INTEGER, added_at TEXT);
CREATE TABLE IF NOT EXISTS usage_log (at TEXT, day TEXT, service TEXT, feature TEXT, units_in INTEGER, units_out INTEGER, cost_usd REAL, cached INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, at TEXT, draft_id TEXT, to_ref TEXT, channel TEXT, purpose TEXT, status TEXT, detail_json TEXT);
"""

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
# One connection shared by the threaded server; LOCK serialises access.
conn = sqlite3.connect(str(DB_PATH), check_same_thread=False, isolation_level=None)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA journal_mode = WAL")
conn.executescript(SCHEMA)
LOCK = threading.RLock()
# Older databases: add columns introduced later.
for _tbl, _col in (("handoffs", "prep_json"), ("handoffs", "decision"), ("drafts", "next_json")):
    try:
        conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN {_col} TEXT")
    except sqlite3.OperationalError:
        pass


def all_(sql, *p):
    with LOCK:
        return [dict(r) for r in conn.execute(sql, p).fetchall()]


def get(sql, *p):
    with LOCK:
        r = conn.execute(sql, p).fetchone()
        return dict(r) if r else None


def run(sql, *p):
    with LOCK:
        return conn.execute(sql, p)


class tx:
    """with tx(): ... runs the block in one transaction."""

    def __enter__(self):
        LOCK.acquire()
        conn.execute("BEGIN")

    def __exit__(self, exc_type, *_):
        try:
            conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            LOCK.release()
        return False


def setting(key, value=None):
    if value is None:
        r = get("SELECT value FROM settings WHERE key = ?", key)
        return r["value"] if r else None
    run("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", key, str(value))
    return value


def next_id(prefix):
    with LOCK:
        n = int(setting("id_seq") or 0) + 1
        setting("id_seq", n)
    return f"{prefix}-{n:04d}"


def reset_schema():
    with LOCK:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
            conn.execute(f'DROP TABLE IF EXISTS "{t}"')
        conn.executescript(SCHEMA)


def name_of(r):
    return r.get("display_name") or decrypt(r.get("name_enc")) or r["id"]
