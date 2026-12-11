#!/usr/bin/env python3
"""
test_mail_to_event.py - check the guesses of mail_to_event.py on sample mails.

  python3 test_mail_to_event.py              run the checks
  python3 test_mail_to_event.py --write DIR  also write the mails as .eml files,
                                             to try the editor flow by hand:
      python3 ../lib/mail_to_event.py < DIR/01_academic_talk_en.eml

CASES must pass. LIMITS only print what the parser finds, next to what a
person would want; they document what is not handled yet.
"""

from __future__ import annotations

import argparse
import email
import itertools
import sys
from datetime import date, timedelta
from email import policy
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import mail_to_event as m  # noqa: E402

TODAY = date.today()
EN_MONTH = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
DE_MONTH = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]
EN_DAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DE_DAY = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
]
_counter = itertools.count(1)


def day(n: int) -> date:
    return TODAY + timedelta(days=n)


def iso(d: date) -> str:
    return f"{d:%Y-%m-%d}"


def dmy(d: date) -> str:
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def mail(subject: str, body: str, html: bool = False) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Sender <sender@example.org>"
    msg["To"] = "carlos@example.org"
    msg["Subject"] = subject
    msg["Message-ID"] = f"<sample{next(_counter)}@example.org>"
    if html:
        msg.set_content(body, subtype="html")
    else:
        msg.set_content(body)
    return msg


def cases() -> list[dict]:
    a, b, c, e, f, g, h, i = (
        day(9),
        day(11),
        day(13),
        day(15),
        day(17),
        day(19),
        day(21),
        day(23),
    )
    deadline, event = day(5), day(40)
    zoom = "https://us02web.zoom.us/j/81234567890?pwd=abc123"
    teams = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_ABC%40thread.v2/0"
    return [
        dict(
            name="academic_talk_en",
            subject="Seminar: Differentiable plasma simulation",
            body=f"""Dear colleagues,

the Institute for Computational Physics invites you to a seminar talk.

Title: Differentiable simulation of plasma turbulence
Speaker: Dr. Jane Doe (ETH Zurich)
Date: {EN_DAY[a.weekday()]}, {EN_MONTH[a.month - 1]} {a.day}, {a.year}
Time: 4:00 PM CET
Zoom: {zoom}

Abstract
Turbulence in magnetised plasmas is hard to simulate. We show how
automatic differentiation helps to tune closures against reference data.
The talk lasts about 45 minutes, followed by questions.
""",
            expect=dict(when=f"{iso(a)} 16:00", link=zoom, duration="45m"),
        ),
        dict(
            name="colloquium_de",
            subject="Physikalisches Kolloquium",
            body=f"""Sehr geehrte Damen und Herren,

zum Physikalischen Kolloquium laden wir herzlich ein:

Referent: Prof. Dr. Max Mustermann (TU München)
Titel: Quantensimulation mit neutralen Atomen
Termin: {DE_DAY[b.weekday()]}, {b.day}. {DE_MONTH[b.month - 1]} {b.year}, 16:15 Uhr
Ort: Hörsaal 3, Hauptgebäude
Online: https://bbb.example-uni.de/b/abc-def-ghi

Zusammenfassung: Neutrale Atome in optischen Gittern erlauben es,
Vielteilchenmodelle experimentell zu untersuchen.
Dauer: 45 Minuten plus Diskussion.
""",
            expect=dict(
                when=f"{iso(b)} 16:15",
                link="https://bbb.example-uni.de/b/abc-def-ghi",
                duration="45m",
            ),
        ),
        dict(
            name="interview_de_lrz",
            subject="Einladung Zweitgespräch",
            body=f"""Hallo Carlos Enrique Lopez Cruz,

wie soeben telefonisch besprochen, möchten wir Sie sehr gerne am {DE_DAY[c.weekday()]},
{dmy(c)} um 11:45 Uhr zu einem Zweitgespräch mit unserer Leitung einladen.
Das Zweitgespräch wird ca. 20 Minuten dauern.

Sie können sich unter folgendem Link einwählen (am besten über einen
Chrome-basierten Browser):

https://meet.lrz.de/Interview1_2026-54
""",
            expect=dict(
                when=f"{iso(c)} 11:45",
                link="https://meet.lrz.de/Interview1_2026-54",
                duration="20m",
            ),
        ),
        dict(
            name="interview_en_teams",
            subject="Technical interview",
            body=f"""Hi Carlos,

thanks for your time on the phone. We would like to invite you to a technical
interview on {e.day} {EN_MONTH[e.month - 1]} {e.year} at 14:00 (CET). It lasts 1 hour.

Join: {teams}
""",
            expect=dict(when=f"{iso(e)} 14:00", link=teams, duration="1h"),
        ),
        dict(
            name="webinar_iso_meet",
            subject="Webinar: reproducible builds",
            body=f"""Webinar: Introduction to reproducible builds
When: {iso(f)} 9am
Join with Google Meet: https://meet.google.com/abc-defg-hij
""",
            expect=dict(
                when=f"{iso(f)} 09:00",
                link="https://meet.google.com/abc-defg-hij",
                duration="",
            ),
        ),
        dict(
            name="html_only_jitsi",
            subject="Meetup",
            body=f"""<html><body><p>Hello,</p>
<p>our next meetup is on <b>{EN_DAY[g.weekday()]}, {dmy(g)} · 18:30</b>.</p>
<p><a href="https://meet.jit.si/MeetupRoom">Join meeting</a></p></body></html>""",
            html=True,
            expect=dict(
                when=f"{iso(g)} 18:30",
                link="https://meet.jit.si/MeetupRoom",
                duration="",
            ),
        ),
        dict(
            name="cfp_two_dates",
            subject="Workshop: call for abstracts",
            body=f"""Call for abstracts

Submission deadline: {iso(deadline)}

The workshop will be held on {dmy(event)} from 10:00 to 17:00 in Garching.
""",
            expect=dict(when_in=f"{iso(event)} 10:00"),
        ),
        dict(
            name="time_before_date_de",
            subject="Einladung Vortragsabend",
            body=f"""Beginn: 18:30 Uhr
Datum: {DE_DAY[h.weekday()]}, {h.day}. {DE_MONTH[h.month - 1]} {h.year}
Wir freuen uns auf Sie.
""",
            expect=dict(when=f"{iso(h)} 18:30", link="", duration=""),
        ),
        dict(
            name="all_day_no_time",
            subject="Tag der offenen Tür",
            body=f"""Liebe Gäste,

der Tag der offenen Tür findet am {DE_DAY[i.weekday()]}, {dmy(i)} statt.
""",
            expect=dict(when=iso(i), link="", duration=""),
        ),
    ]


def limits() -> list[dict]:
    d = day(12)
    return [
        dict(
            name="relative_date",
            subject="Re: call",
            body="See you next Tuesday at 3 pm.\nhttps://zoom.us/j/1\n",
            wanted="date of next Tuesday, 15:00",
        ),
        dict(
            name="no_year",
            subject="Einladung",
            body=f"Wir treffen uns am {d.day}. {DE_MONTH[d.month - 1]} um 14 Uhr.\n",
            wanted=f"{iso(d)} 14:00",
        ),
        dict(
            name="time_range",
            subject="Workshop",
            body=f"Termin: {dmy(d)}, von 14:00 bis 15:30 Uhr.\n",
            wanted=f"{iso(d)} 14:00, duration 1h30m",
        ),
        dict(
            name="slash_date_uk",
            subject="Meeting",
            body=f"The meeting is on {d.day:02d}/{d.month:02d}/{d.year} at 10:00.\n",
            wanted=f"{iso(d)} 10:00",
        ),
        dict(
            name="timezone_est",
            subject="Talk",
            body=f"Talk on {EN_MONTH[d.month - 1]} {d.day}, {d.year} at 4:00 PM EST.\n",
            wanted=f"{iso(d)} 22:00 (local time in Berlin)",
        ),
        dict(
            name="outlook_safelink",
            subject="Teams meeting",
            body=f"Meeting on {dmy(d)} at 10:00.\n"
            "https://eur01.safelinks.protection.outlook.com/?url="
            "https%3A%2F%2Fteams.microsoft.com%2Fl%2Fmeetup-join%2F19&data=05\n",
            wanted="location = the decoded teams.microsoft.com link",
        ),
    ]


def analyse(msg: EmailMessage) -> dict:
    parsed = email.message_from_bytes(msg.as_bytes(), policy=policy.default)
    text = m.body_text(parsed)
    return {
        "dates": m.guess_dates(text),
        "duration": m.guess_duration(text),
        "link": m.meeting_link(m.find_urls(parsed, text)),
    }


def check(expect: dict, got: dict) -> list[str]:
    problems = []
    if "when" in expect and got["dates"][:1] != [expect["when"]]:
        problems.append(f"When: want {expect['when']!r}, got {got['dates'][:1]}")
    if "when_in" in expect and expect["when_in"] not in got["dates"]:
        problems.append(f"When: want {expect['when_in']!r} among {got['dates']}")
    for key in ("link", "duration"):
        if key in expect and got[key] != expect[key]:
            problems.append(f"{key}: want {expect[key]!r}, got {got[key]!r}")
    return problems


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--write", metavar="DIR", help="write the sample mails as .eml files"
    )
    args = p.parse_args()
    out = Path(args.write) if args.write else None
    if out:
        out.mkdir(parents=True, exist_ok=True)

    failed = 0
    print("== CASES (must pass) ==")
    for n, case in enumerate(cases(), 1):
        msg = mail(case["subject"], case["body"], case.get("html", False))
        if out:
            (out / f"{n:02d}_{case['name']}.eml").write_bytes(msg.as_bytes())
        got = analyse(msg)
        problems = check(case["expect"], got)
        if problems:
            failed += 1
            print(f"FAIL  {case['name']}")
            for line in problems:
                print(f"        {line}")
        else:
            print(f"ok    {case['name']}")

    print("\n== LIMITS (not handled yet; for information) ==")
    for n, case in enumerate(limits(), 51):
        msg = mail(case["subject"], case["body"])
        if out:
            (out / f"{n:02d}_limit_{case['name']}.eml").write_bytes(msg.as_bytes())
        got = analyse(msg)
        print(f"{case['name']}")
        print(
            f"        found:  dates={got['dates']} duration={got['duration']!r} link={got['link']!r}"
        )
        print(f"        wanted: {case['wanted']}")

    print(f"\n{failed} case(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
