#!/usr/bin/env python3
"""
mail_to_event.py

Create a khal event from the email on stdin (NeoMutt <pipe-message>).

1. If the mail carries an invitation (text/calendar part or .ics
   attachment), it is passed to "khal import" on the terminal; khal asks for
   the calendar and confirms.
2. Otherwise the editor opens on a template (title, when, duration,
   calendar, location). The mail text is shown as comments, and When,
   Duration and Location are pre-filled from dates, durations and meeting
   links found in the text. These are guesses: check them before saving.
   The event is written as an .ics file and imported with
   "khal import --batch".

When: "YYYY-MM-DD HH:MM" (local time, stored as UTC) or "YYYY-MM-DD"
(all-day; Duration then counts days, e.g. 3d).

The description holds the sender, the Message-ID (mid:...) and the start of
the text. On failure the script shows the error and waits for Enter.

Every run appends the guessed and the saved values to
~/.local/state/minx/mail_to_event.log, to show which guesses need work.
"""

from __future__ import annotations

import argparse
import email
import html
import os
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

BODY_EXCERPT_CHARS = 1000
SHOWN_LINES = 60
LOG_FILE = (
    Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    / "minx"
    / "mail_to_event.log"
)

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
MEETING_HOSTS = (
    "zoom.us",
    "teams.microsoft.com",
    "teams.live.com",
    "meet.google.com",
    "webex.com",
    "gotomeeting.com",
    "whereby.com",
    "jitsi",
    "bigbluebutton",
)
CONF_PREFIXES = (
    "meet.",
    "conference.",
    "konferenz.",
    "video.",
    "webex.",
    "jitsi.",
    "bbb.",
)

MONTHS = {
    "jan": 1,
    "january": 1,
    "januar": 1,
    "feb": 2,
    "february": 2,
    "februar": 2,
    "mar": 3,
    "march": 3,
    "märz": 3,
    "maerz": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "mai": 5,
    "jun": 6,
    "june": 6,
    "juni": 6,
    "jul": 7,
    "july": 7,
    "juli": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "okt": 10,
    "oktober": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
    "dez": 12,
    "dezember": 12,
}
RE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
RE_DMY = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\b")
RE_DMONY = re.compile(r"\b(\d{1,2})\.?\s+([A-Za-zäÄ]+)\.?,?\s+(\d{4})\b")
RE_MDY = re.compile(r"\b([A-Za-zäÄ]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
RE_TIME = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|uhr)\b|\b(\d{1,2}):(\d{2})\b", re.I
)
RE_LEN = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(min\w*|stunde\w*|std\.?|hours?|hrs?|h)\b", re.I
)

INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]+")
BLOCK_TAGS = re.compile(
    r"(?i)<br\s*/?>|</?(?:p|div|tr|td|th|li|ul|ol|h[1-6]|table|blockquote)\b[^>]*>"
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------


def collapse(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fail(message: str) -> None:
    """Print the error, wait for Enter on the terminal, exit 1."""
    print(message, file=sys.stderr)
    try:
        with open("/dev/tty", "r+b", buffering=0) as tty:
            tty.write(b"Press Enter to continue. ")
            tty.readline()
    except OSError:
        pass
    sys.exit(1)


def message_id(msg: EmailMessage) -> str:
    return collapse(str(msg.get("Message-ID") or "")).strip("<>").strip()


def calendars() -> list[str]:
    result = subprocess.run(
        ["khal", "printcalendars"],
        text=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    return result.stdout.split() if result.returncode == 0 else []


def log_run(guess: str, saved: str, mid: str) -> None:
    """Append guessed vs saved values; never fail the script because of it."""
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(
                f"{datetime.now():%F %T}\tguess={guess}\tsaved={saved}\tmid={mid}\n"
            )
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Reading the mail
# ---------------------------------------------------------------------------


def invitations(msg: EmailMessage) -> list[bytes]:
    found = []
    for part in msg.walk():
        name = (part.get_filename() or "").lower()
        if part.get_content_type() == "text/calendar" or name.endswith(".ics"):
            payload = part.get_payload(decode=True)
            if payload:
                found.append(payload)
    return found


def clean(text: str) -> str:
    """Zero-width characters carry no text; treat them as line breaks."""
    return INVISIBLE.sub("\n", text)


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = BLOCK_TAGS.sub("\n", raw)
    return clean(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def body_text(msg: EmailMessage) -> str:
    """Mail text from the plain and HTML parts; the one with more lines wins.

    Some senders (e.g. Personio) ship a plain part without any line breaks,
    while the HTML part separates the paragraphs properly."""
    candidates = []
    for kind in ("plain", "html"):
        try:
            part = msg.get_body(preferencelist=(kind,))
            if part:
                raw = part.get_content()
                candidates.append(clean(raw) if kind == "plain" else html_to_text(raw))
        except (LookupError, UnicodeError, KeyError):
            pass
    if not candidates:
        return ""
    return max(candidates, key=lambda t: sum(1 for ln in t.splitlines() if ln.strip()))


def body_excerpt(msg: EmailMessage) -> str:
    return collapse(body_text(msg))[:BODY_EXCERPT_CHARS]


# ---------------------------------------------------------------------------
# Guessing: links, dates, durations
# ---------------------------------------------------------------------------


def find_urls(msg: EmailMessage, text: str) -> list[str]:
    urls = URL_RE.findall(text)
    try:
        part = msg.get_body(preferencelist=("html",))
        if part:
            urls += [
                html.unescape(u)
                for u in re.findall(r'href="(https?://[^"]+)"', part.get_content())
            ]
    except (LookupError, UnicodeError, KeyError):
        pass
    seen: dict[str, None] = {}
    for u in urls:
        seen.setdefault(u.rstrip(".,;:"), None)
    return list(seen)


def meeting_link(urls: list[str]) -> str:
    """Known conferencing hosts first, then conferencing-looking hosts
    (meet., bbb., ...), then the only link of the mail."""
    for u in urls:
        host = urlparse(u).hostname or ""
        if any(h in host for h in MEETING_HOSTS):
            return u
    for u in urls:
        host = urlparse(u).hostname or ""
        if host.startswith(CONF_PREFIXES):
            return u
    return ""


def time_near(window: str) -> str:
    m = RE_TIME.search(window)
    if not m:
        return ""
    if m.group(4):
        hour, minute, suffix = int(m.group(4)), int(m.group(5)), ""
    else:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        suffix = (m.group(3) or "").lower()
    if suffix == "pm" and hour < 12:
        hour += 12
    if suffix == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else ""


WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
    "montag": 0,
    "dienstag": 1,
    "mittwoch": 2,
    "donnerstag": 3,
    "freitag": 4,
    "samstag": 5,
    "sonntag": 6,
}
RE_RELATIVE = re.compile(
    r"\b(?:(?P<after>day after tomorrow|übermorgen)"
    r"|(?P<today>today|tonight|heute(?:\s+(?:morgen|nachmittag|abend))?)"
    r"|(?P<tomorrow>tomorrow|(?<!guten )(?<!am )(?<!jeden )morgen)"
    r"|in\s+(?P<n>\d{1,3})\s+(?P<unit>days?|weeks?|tagen?|wochen?)"
    r"|(?:(?:next|nächsten|kommenden)\s+)?(?P<weekday>"
    + "|".join(WEEKDAYS)
    + r"))\b",
    re.I,
)


def mail_date(msg: EmailMessage) -> date:
    try:
        return parsedate_to_datetime(str(msg.get("Date"))).astimezone().date()
    except (TypeError, ValueError):
        return date.today()


def expand_relative(text: str, base: date) -> str:
    """Replace "today", "Friday", "in 2 weeks" etc. with ISO dates."""

    def repl(m: re.Match) -> str:
        if m["today"]:
            days = 0
        elif m["tomorrow"]:
            days = 1
        elif m["after"]:
            days = 2
        elif m["n"]:
            weeks = m["unit"].lower().startswith("w")
            days = int(m["n"]) * (7 if weeks else 1)
        else:
            target = WEEKDAYS[m["weekday"].lower()]
            days = (target - base.weekday()) % 7 or 7
        return f"{base + timedelta(days=days):%Y-%m-%d}"

    return RE_RELATIVE.sub(repl, text)


def guess_dates(text: str) -> list[str]:
    """Future dates found in the text, in order, each with a nearby time."""
    today = date.today()
    hits: list[tuple[int, date]] = []

    def add(pos: int, y: int, mo: int, d: int) -> None:
        try:
            found = date(y, mo, d)
        except ValueError:
            return
        if found >= today:
            hits.append((pos, found))

    for m in RE_ISO.finditer(text):
        add(m.start(), int(m[1]), int(m[2]), int(m[3]))
    for m in RE_DMY.finditer(text):
        add(m.start(), int(m[3]), int(m[2]), int(m[1]))
    for m in RE_DMONY.finditer(text):
        if m[2].lower() in MONTHS:
            add(m.start(), int(m[3]), MONTHS[m[2].lower()], int(m[1]))
    for m in RE_MDY.finditer(text):
        if m[1].lower() in MONTHS:
            add(m.start(), int(m[3]), MONTHS[m[1].lower()], int(m[2]))

    result: dict[str, None] = {}
    for pos, found in sorted(hits):
        clock = time_near(text[max(0, pos - 60) : pos + 140])
        result.setdefault(f"{found:%Y-%m-%d} {clock}".strip(), None)
    return list(result)


def guess_duration(text: str) -> str:
    """Duration near a cue word ("dauern", "lasts"), as "20m" or "1h30m"."""
    for cue in re.finditer(r"dauer|lasts?|duration|takes", text, re.I):
        window = text[max(0, cue.start() - 50) : cue.end() + 50]
        m = RE_LEN.search(window)
        if not m:
            continue
        value = float(m[1].replace(",", "."))
        minutes = round(value if m[2].lower().startswith("min") else value * 60)
        if 0 < minutes <= 24 * 60:
            hours, rest = divmod(minutes, 60)
            return f"{hours}h" * bool(hours) + f"{rest}m" * bool(rest)
    return ""


# ---------------------------------------------------------------------------
# Editor template
# ---------------------------------------------------------------------------


def edit(initial: str) -> str:
    editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vim")
    fd, path = tempfile.mkstemp(prefix="mail_to_event_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(initial)
        # stdin carries the message, so the editor reads its keys from the tty.
        try:
            with open("/dev/tty", "r+b", buffering=0) as tty:
                subprocess.run([*editor, path], check=True, stdin=tty)
        except (subprocess.CalledProcessError, OSError) as exc:
            fail(f"Editor failed: {exc}")
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def parse_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip().lower()] = value.strip()
    return fields


def parse_when(text: str) -> datetime | date:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        fail(f"Cannot read When: {text!r} (use YYYY-MM-DD HH:MM or YYYY-MM-DD)")
        raise


def parse_duration(text: str, all_day: bool) -> timedelta:
    text = (text or ("1d" if all_day else "1h")).lower().replace(" ", "")
    m = re.fullmatch(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?", text)
    if not m or not any(m.groups()):
        fail(f"Cannot read Duration: {text!r} (examples: 30m, 1h30m, 2d)")
    days, hours, minutes = (int(x or 0) for x in m.groups())
    return timedelta(days=days, hours=hours, minutes=minutes)


# ---------------------------------------------------------------------------
# iCalendar output
# ---------------------------------------------------------------------------


def esc(text: str) -> str:
    return (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def fold(line: str) -> bytes:
    data = line.encode("utf-8")
    parts: list[bytes] = []
    limit = 75
    while len(data) > limit:
        cut = limit
        while data[cut] & 0xC0 == 0x80:  # never split a UTF-8 character
            cut -= 1
        parts.append(data[:cut])
        data = data[cut:]
        limit = 74
    parts.append(data)
    return b"\r\n ".join(parts)


def event_uid(mid: str) -> str:
    """Same mail, same UID. Without a Message-ID, a random one."""
    if mid:
        return f"{uuid.uuid5(uuid.NAMESPACE_URL, 'mid:' + mid)}@minx"
    return f"{uuid.uuid4()}@minx"


def build_ics(
    title: str,
    when: datetime | date,
    duration: timedelta,
    location: str,
    description: str,
    uid: str,
) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//minx//mail_to_event//EN",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
    ]
    if isinstance(when, datetime):
        start = when.astimezone(timezone.utc)  # naive = local time
        end = start + duration
        lines += [
            f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
            f"DTEND:{end:%Y%m%dT%H%M%SZ}",
        ]
    else:
        days = max(duration.days, 1)
        lines += [
            f"DTSTART;VALUE=DATE:{when:%Y%m%d}",
            f"DTEND;VALUE=DATE:{when + timedelta(days=days):%Y%m%d}",
        ]
    lines.append(f"SUMMARY:{esc(title)}")
    if location:
        lines.append(f"LOCATION:{esc(location)}")
    lines.append(f"DESCRIPTION:{esc(description)}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return b"\r\n".join(fold(line) for line in lines) + b"\r\n"


def import_invitations(blobs: list[bytes]) -> int:
    try:
        tty = open("/dev/tty", "r+b", buffering=0)
    except OSError as exc:
        fail(f"No terminal for khal import: {exc}")
        raise
    with tty:
        for blob in blobs:
            with tempfile.NamedTemporaryFile(suffix=".ics", delete=False) as f:
                f.write(blob)
                path = f.name
            try:
                result = subprocess.run(["khal", "import", path], stdin=tty)
                if result.returncode != 0:
                    fail(f"khal import failed (exit {result.returncode})")
            finally:
                os.unlink(path)
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def notice(message: str) -> None:
    """Print a message and wait for Enter on the terminal (no exit)."""
    print(message, file=sys.stderr)
    try:
        with open("/dev/tty", "r+b", buffering=0) as tty:
            tty.write(b"Press Enter to continue. ")
            tty.readline()
    except OSError:
        pass


INDEX_FILE = LOG_FILE.with_name("mail_to_event.index")


def event_exists(mid: str) -> str:
    """Summary of the event created from this mail, or "".

    Reads our own index (mid<TAB>summary), written after each successful
    import. It does not depend on khal's search. If you delete the event in
    khal, remove its line from the index or run with --force."""
    if not mid:
        return ""
    try:
        with open(INDEX_FILE, encoding="utf-8") as f:
            for line in f:
                key, _, summary = line.rstrip("\n").partition("\t")
                if key == mid:
                    return summary
    except OSError:
        pass
    return ""


def remember_event(mid: str, summary: str) -> None:
    """Record that an event exists for this mail; never fail because of it."""
    if not mid:
        return
    try:
        INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(INDEX_FILE, "a", encoding="utf-8") as f:
            f.write(f"{mid}\t{summary}\n")
    except OSError:
        pass


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--no-invite",
        action="store_true",
        help="ignore calendar parts and use the editor template",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="create the event even if one for this mail already exists "
        "(same UID, so khal updates it instead of adding a second one)",
    )
    args = p.parse_args(argv)

    msg = email.message_from_binary_file(sys.stdin.buffer, policy=policy.default)

    if (
        not msg.get("Subject")
        and not msg.get("Message-ID")
        and not body_text(msg).strip()
    ):
        fail(
            "No message on stdin. Press E in the index or the message view, "
            "not in an attachment or part view."
        )

    blobs = [] if args.no_invite else invitations(msg)
    if blobs:
        return import_invitations(blobs)

    subject = collapse(str(msg.get("Subject") or "")) or "(no subject)"
    sender = collapse(str(msg.get("From") or ""))
    mid = message_id(msg)
    existing = "" if args.force else event_exists(mid)
    if existing:
        notice(
            "An event was already created from this email:\n"
            f"  {existing}\n"
            "Nothing created (use --force to update it)."
        )
        return 0
    cals = calendars()

    text = body_text(msg)
    dates = guess_dates(expand_relative(text, mail_date(msg)))
    link = meeting_link(find_urls(msg, text))
    duration_guess = guess_duration(text)

    shown = [ln.strip()[:110] for ln in text.splitlines() if ln.strip()][:SHOWN_LINES]
    template = (
        f"Title: {subject}\n"
        f"When: {dates[0] if dates else ''}\n"
        f"Duration: {duration_guess or '1h'}\n"
        "Calendar: \n"
        f"Location: {link}\n"
        "# When: YYYY-MM-DD HH:MM (timed) or YYYY-MM-DD (all-day; Duration in days, e.g. 3d)\n"
        f"# Calendars: {' '.join(cals) or '(khal printcalendars failed)'}\n"
        "# Calendar empty = khal's default_calendar. Empty When cancels.\n"
        f"# Dates found in the text: {' | '.join(dates) or 'none'}\n"
        "# Time zones in the text are ignored. Check When before saving.\n"
        f"# From: {sender}\n"
        "# ----- mail text -----\n" + "".join(f"# | {ln}\n" for ln in shown)
    )
    fields = parse_fields(edit(template))

    log_run(
        f"{dates[:1]} {duration_guess!r} {link!r}",
        f"{fields.get('when')!r} {fields.get('duration')!r} {fields.get('location')!r}",
        mid,
    )

    if not fields.get("when"):
        print("No When given; no event created.", file=sys.stderr)
        return 1

    when = parse_when(fields["when"])
    all_day = isinstance(when, date) and not isinstance(when, datetime)
    duration = parse_duration(fields.get("duration", ""), all_day)
    title = fields.get("title") or subject
    calendar = fields.get("calendar", "")
    if calendar and cals and calendar not in cals:
        fail(f"Unknown calendar {calendar!r}; available: {' '.join(cals)}")

    description = "\n".join(
        part
        for part in (f"From: {sender}", f"mid:{mid}" if mid else "", body_excerpt(msg))
        if part
    )
    ics = build_ics(
        title, when, duration, fields.get("location", ""), description, event_uid(mid)
    )

    with tempfile.NamedTemporaryFile(suffix=".ics", delete=False) as f:
        f.write(ics)
        path = f.name
    try:
        cmd = (
            ["khal", "import", "--batch"]
            + (["-a", calendar] if calendar else [])
            + [path]
        )
        result = subprocess.run(
            cmd, text=True, capture_output=True, stdin=subprocess.DEVNULL
        )
    finally:
        os.unlink(path)

    if result.returncode != 0:
        fail(f"khal import failed: {(result.stderr or result.stdout).strip()}")

    remember_event(mid, f"{fields['when']} {title}")
    print("Created khal event.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
