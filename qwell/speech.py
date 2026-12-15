"""Voice through ElevenLabs: text-to-speech for answers and speech-to-text for what people say.
Used only when ELEVENLABS_API_KEY is set; otherwise the browser's own speech features take over."""
import json
import os
import urllib.error
import urllib.request
import hashlib
import uuid
from collections import OrderedDict
from datetime import date

from .clock import HttpError
from .config import ROOT

API = "https://api.elevenlabs.io/v1"


def _env(name, default=""):
    """Read a setting from the environment, or fresh from .env so a key added later works without a restart."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name and v.strip():
                return v.strip().strip("\"'")
    except OSError:
        pass
    return default


def enabled():
    return bool(_env("ELEVENLABS_API_KEY"))


def _post(url, data, content_type, accept):
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "xi-api-key": _env("ELEVENLABS_API_KEY"), "content-type": content_type, "accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise HttpError(502, f"The voice service said no ({e.code}). {detail}")
    except OSError as e:
        raise HttpError(502, f"Couldn't reach the voice service: {e}")


_CACHE = OrderedDict()  # the same sentence is never paid for twice in one session
MAX_SPOKEN = 300        # characters read aloud per answer


def chars_today():
    from .db import get
    r = get("SELECT COALESCE(SUM(units_in), 0) n FROM usage_log WHERE service = 'elevenlabs_tts' AND cached = 0 AND day = ?", date.today().isoformat())
    return r["n"] if r else 0


def limits():
    return {"tts_chars_per_day": int(_env("ELEVENLABS_DAILY_CHAR_LIMIT", "5000"))}


def tts(text):
    """Spoken answer as MP3 bytes. Short, cached, and capped per day."""
    from .llm import log_usage
    if not enabled():
        raise HttpError(400, "Voice service isn't set up.")
    text = (text or "").strip()[:MAX_SPOKEN]
    if not text:
        raise HttpError(400, "Nothing to say.")
    voice = _env("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
    key = hashlib.sha256(f"{voice}|{text}".encode()).hexdigest()
    if key in _CACHE:
        _CACHE.move_to_end(key)
        log_usage("elevenlabs_tts", "Reading answers aloud", len(text), 0, 0, cached=True)
        return _CACHE[key]
    lim = limits()
    if chars_today() + len(text) > lim["tts_chars_per_day"]:
        raise HttpError(429, "Today’s voice limit is used up. Answers will use the browser voice.")
    body = json.dumps({"text": text, "model_id": _env("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5"),
                       "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}).encode()
    audio = _post(f"{API}/text-to-speech/{voice}?output_format=mp3_44100_128", body, "application/json", "audio/mpeg")
    log_usage("elevenlabs_tts", "Reading answers aloud", len(text), 0, 0)
    _CACHE[key] = audio
    while len(_CACHE) > 64:
        _CACHE.popitem(last=False)
    return audio


def stt(audio, mime="audio/webm", seconds=0.0):
    """Transcript of a short recording."""
    from .llm import log_usage
    if not enabled():
        raise HttpError(400, "Voice service isn't set up.")
    if not audio:
        raise HttpError(400, "No audio received.")
    b = uuid.uuid4().hex
    ext = "webm" if "webm" in mime else "mp4" if "mp4" in mime else "ogg" if "ogg" in mime else "wav"
    parts = [
        f'--{b}\r\nContent-Disposition: form-data; name="model_id"\r\n\r\n{_env("ELEVENLABS_STT_MODEL", "scribe_v2")}\r\n'.encode(),
        f'--{b}\r\nContent-Disposition: form-data; name="language_code"\r\n\r\nen\r\n'.encode(),
        f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="speech.{ext}"\r\nContent-Type: {mime}\r\n\r\n'.encode(), audio, b"\r\n",
        f"--{b}--\r\n".encode(),
    ]
    out = json.loads(_post(f"{API}/speech-to-text", b"".join(parts), f"multipart/form-data; boundary={b}", "application/json"))
    secs = max(0.0, min(float(seconds or 0), 60.0))
    log_usage("elevenlabs_stt", "Listening", round(secs), 0, 0)
    return {"text": (out.get("text") or "").strip()}
