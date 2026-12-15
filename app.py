#!/usr/bin/env python3
"""QWELL Hub.

    python app.py setup     write .env with a fresh data key (first run only)
    python app.py seed      build data/qwell.db from the starter pack plus demo data
    python app.py           start the app on http://127.0.0.1:5174 (seeds first if needed)
    python app.py check     self-checks on a throwaway database (exit 0 = all pass)
    python app.py score     run the pack's dedupe and disclosure scorers on our exports
    python app.py export    write exports/relationships.csv (stage, source, permissions, next action)
"""
import base64
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def setup():
    env = ROOT / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    lines = []
    if "QWELL_DATA_KEY=" not in text:
        lines.append(f"QWELL_DATA_KEY={base64.b64encode(secrets.token_bytes(32)).decode()}")
    for k, v in [("ANTHROPIC_API_KEY", ""), ("QWELL_MODEL", "claude-haiku-5-5"), ("RESEARCH_PROVIDER", "fixtures"), ("TAVILY_API_KEY", ""),
                 ("MOCK_API_URL", "http://127.0.0.1:8787"), ("QWELL_PACK_DIR", "../claudeimpactlabATX"),
                 ("ELEVENLABS_API_KEY", ""), ("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb"), ("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5"), ("ELEVENLABS_STT_MODEL", "scribe_v2"),
                 ("QWELL_DAILY_BUDGET_USD", "2.00"), ("ELEVENLABS_DAILY_CHAR_LIMIT", "5000")]:
        if f"{k}=" not in text:
            lines.append(f"{k}={v}")
    if lines:
        with open(env, "a", encoding="utf-8") as f:
            f.write(("" if not text or text.endswith("\n") else "\n") + "\n".join(lines) + "\n")
        os.chmod(env, 0o600)
    print(f".env updated ({', '.join(l.split('=')[0] for l in lines)})" if lines else ".env already complete")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "serve"
    if cmd == "setup":
        return setup()
    if not (ROOT / ".env").exists():
        setup()
    if cmd == "check":
        os.environ["QWELL_DB"] = str(Path(tempfile.mkdtemp(prefix="qwell-check-")) / "check.db")
        os.environ["QWELL_LLM"] = "off"  # checks run on rules and templates, so they're fast and repeatable
        from qwell.selfcheck import main as check
        return check()
    if cmd == "seed":
        from qwell.seed import main as seed_main
        return seed_main()
    if cmd == "score":
        from qwell.export import score
        code = 0
        for kind in ("dedupe", "survey"):
            r = score(kind)
            print(f"{r['scorer']} on {r['file']}:\n{r['output']}\n")
            code |= r["exit_code"]
        return code
    if cmd == "export":
        from qwell.queries import export_relationships
        out = ROOT / "exports" / "relationships.csv"
        out.parent.mkdir(exist_ok=True)
        out.write_text(export_relationships(), encoding="utf-8")
        print(f"Wrote {out.relative_to(ROOT)}. It holds contact details: keep it private.")
        return 0
    if cmd == "serve":
        from qwell.db import get
        if not get("SELECT 1 FROM relationships LIMIT 1"):
            from qwell.seed import main as seed_main
            seed_main()
        from qwell.server import serve
        return serve(int(os.environ.get("PORT", 5174)))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv) or 0)
