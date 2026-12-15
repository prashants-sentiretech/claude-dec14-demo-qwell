"""Scenario clock. Starts the morning Alex signs up, moves forward only, ends 2027-01-15."""
from datetime import datetime, timedelta, timezone

from .config import read_json
from .db import setting

_CLOCK = read_json("story/clock.json")
START = _CLOCK["start"]
END = _CLOCK["end"]
# The pack's jumps plus one for the Track 2 minimum demo (PN14 arrives at 9:40 on event day).
JUMPS = sorted(
    _CLOCK["suggested_jumps"] + [{"name": "juniper_replies", "to": "2026-12-14T10:00:00-06:00", "what_you_see": "Juniper Co-op has asked for a one-page sponsorship overview by Friday."}],
    key=lambda j: datetime.fromisoformat(j["to"]),
)


class HttpError(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def parse(iso):
    """ISO time (with offset) or a bare date (noon, Chicago) -> aware datetime."""
    if len(iso) == 10:
        iso = f"{iso}T12:00:00-06:00"
    return datetime.fromisoformat(iso)


def ms(iso):
    return int(parse(iso).timestamp() * 1000)


def now():
    return setting("clock") or START


def now_ms():
    return ms(now())


def today():
    # The clock string carries its local (America/Chicago) offset, so its date part is the local date.
    return now()[:10]


def _fmt(dt):
    # Scenario dates from Nov 1 to mid-March are CST (-06:00); earlier ones are CDT. Keep the pack's convention.
    utc = dt.astimezone(timezone.utc)
    cst = datetime(2026, 11, 1, 7, tzinfo=timezone.utc) <= utc < datetime(2027, 3, 14, 8, tzinfo=timezone.utc)
    off = timedelta(hours=-6 if cst else -5)
    return utc.astimezone(timezone(off)).replace(tzinfo=None).isoformat(timespec="seconds") + ("-06:00" if cst else "-05:00")


def advance(days=None, hours=None, to=None):
    given = [v for v in (days, hours, to) if v not in (None, "")]
    if len(given) != 1:
        raise HttpError(400, "Give exactly one of days, hours or to.")
    current = parse(now())
    if to:
        jump = next((j for j in JUMPS if j["name"] == to), None)
        try:
            target = parse(jump["to"] if jump else to)
        except ValueError:
            raise HttpError(400, f"Unknown time or jump name: {to}")
    else:
        n = float(days if days is not None else hours)
        if n <= 0:
            raise HttpError(400, "days or hours must be a positive number.")
        target = current + (timedelta(days=n) if days is not None else timedelta(hours=n))
    if target < current:
        raise HttpError(409, "The clock only moves forward. Start over to go back.")
    target = min(target, parse(END))
    setting("clock", _fmt(target))
    return now()


def reset():
    setting("clock", START)
    return now()
