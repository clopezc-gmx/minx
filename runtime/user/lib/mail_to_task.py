#!/usr/bin/env python3
"""
mail_to_task.py

Reads an email from stdin and creates a Taskwarrior task (project:email)
unless a pending task for this Message-ID already exists (based on the
mh_<hashprefix> lookup token).

Normalization strategy:
- Store ONE canonical Message-ID reference as an annotation:   mid:<raw-message-id>
- Store ONE short, stable lookup token in the description:     mh_<hashprefix>

Task description (short, human-first):
  ma_<acct> mh_<hash> | <subject>

The account token is fixed-width (8 characters by default, e.g. ma_gmail):
longer names are truncated, shorter ones are padded with "_".

Task annotations:
  mid:<raw-message-id>
  from:<decoded-from>

The task and its annotations are created in ONE "task import" call, so the
description is never rewritten after it is stored. After creation the
description is read back and compared; a difference is reported on stderr.

Optionally opens $VISUAL / $EDITOR (fallback: vim) on the terminal to edit
the description. The message arrives on stdin, so the editor is attached to
/dev/tty instead.

Only PENDING tasks count as duplicates: if the earlier task for the same
mail is completed, mailing it into a task again creates a new one.
"""

from __future__ import annotations

import argparse
import base64
import email
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.message import Message

DEBUG = False

# Attributes added to every new task (JSON keys, as used by "task import").
TASK_DEFAULTS: dict[str, str] = {"project": "email"}


def debug_log(message: str) -> None:
    if DEBUG:
        print(message, file=sys.stderr)


def collapse_whitespace(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def strip_non_bmp(text: str) -> str:
    """Remove characters above U+FFFF (emoji etc.), then tidy whitespace."""
    return collapse_whitespace("".join(c for c in text if ord(c) <= 0xFFFF))


def decode_email_header(header_value: str | None) -> str:
    if not header_value:
        return ""
    try:
        return str(make_header(decode_header(header_value)))
    except Exception:
        return str(header_value)


def truncate(text: str, max_len: int) -> str:
    t = collapse_whitespace(text)
    if len(t) <= max_len:
        return t
    return t[: max_len - 1] + "…"


def run_command(
    arguments: list[str], stdin_text: str | None = None
) -> subprocess.CompletedProcess[str]:
    debug_log(f"Running: {arguments}")
    return subprocess.run(
        arguments,
        text=True,
        input=stdin_text,
        stdin=None if stdin_text is not None else subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
    )


def exit_with_message(message: str, exit_code: int = 1) -> None:
    print(message, file=sys.stderr)
    sys.exit(exit_code)


def extract_message_id(email_message: Message) -> str:
    raw = collapse_whitespace(str(email_message.get("Message-ID") or ""))
    if not raw:
        return ""
    return raw.strip("<>").strip()


def build_hash_lookup_token(message_id: str, length: int = 10) -> str:
    digest = hashlib.sha256(message_id.encode("utf-8")).digest()
    b32 = base64.b32encode(digest).decode("ascii").rstrip("=").lower()
    return f"mh_{b32[:length]}"


def build_account_token(account: str, length: int = 8) -> str:
    """Return a fixed-width token: ma_<name>, truncated/padded to `length`."""
    prefix = "ma_"
    width = max(1, length - len(prefix))
    safe = re.sub(r"[^A-Za-z0-9]+", "_", account or "").strip("_").lower()
    if not safe:
        return ""
    return prefix + safe[:width].ljust(width, "_")


def task_base_args() -> list[str]:
    return ["task", "rc.verbose:nothing", "rc.color:off"]


def pending_task_ids(lookup_token: str) -> list[str]:
    result = run_command(task_base_args() + ["status:pending", lookup_token, "ids"])

    # Taskwarrior exits 1 when the filter matches nothing.
    if result.returncode not in (0, 1):
        exit_with_message(
            f"Taskwarrior query failed: {result.stderr.strip() or result.stdout.strip()}"
        )

    return result.stdout.strip().split()


def create_task_with_annotations(description: str, annotations: list[str]) -> None:
    """Create the task and its annotations in a single "task import" call."""
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    task: dict = {
        "uuid": str(uuid.uuid4()),
        "status": "pending",
        "entry": now,
        "description": description,
        **TASK_DEFAULTS,
    }

    notes = [note for note in annotations if note]
    if notes:
        task["annotations"] = [{"entry": now, "description": n} for n in notes]

    result = run_command(
        task_base_args() + ["import"],
        stdin_text=json.dumps(task, ensure_ascii=False),
    )
    if result.returncode != 0:
        exit_with_message(
            f"Taskwarrior import failed: {result.stderr.strip() or result.stdout.strip()}"
        )


def verify_stored_description(lookup_token: str, expected: str) -> None:
    """Read the description back and warn if it is not what was sent."""
    result = run_command(task_base_args() + ["status:pending", lookup_token, "export"])
    if result.returncode != 0:
        print(
            "Warning: could not read the task back for verification.", file=sys.stderr
        )
        return

    try:
        stored = json.loads(result.stdout)[0]["description"]
    except (ValueError, IndexError, KeyError, TypeError):
        print("Warning: task not found when verifying.", file=sys.stderr)
        return

    if stored != expected:
        print(
            "Warning: the stored description differs from the one sent "
            "(characters may have been altered).\n"
            f"  sent:   {expected!r}\n"
            f"  stored: {stored!r}",
            file=sys.stderr,
        )


def edit_in_editor(initial_text: str) -> str:
    editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vim")

    fd, path = tempfile.mkstemp(prefix="mail_to_task_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(initial_text.rstrip() + "\n")

        # stdin carries the message (a pipe or a file, already at EOF), so
        # the editor must read its keys from the terminal instead. stdout and
        # stderr are inherited from NeoMutt's terminal.
        try:
            with open("/dev/tty", "r+b", buffering=0) as tty:
                subprocess.run([*editor, path], check=True, stdin=tty)
        except subprocess.CalledProcessError as exc:
            exit_with_message(
                f"Editor exited with status {exc.returncode}; no task created."
            )
        except OSError as exc:
            exit_with_message(f"Could not start the editor on the terminal: {exc}")

        with open(path, "r", encoding="utf-8", errors="replace") as f:
            edited = f.read()

        return collapse_whitespace(edited)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("account_positional", nargs="?")
    p.add_argument("-a", "--account")
    p.add_argument("--no-edit", action="store_true")
    p.add_argument(
        "--strip-non-bmp",
        action="store_true",
        help="remove characters above U+FFFF (emoji) from the description",
    )
    p.add_argument("--hash-len", type=int, default=10)
    p.add_argument("--acct-len", type=int, default=8)
    p.add_argument("--subject-len", type=int, default=130)
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)

    strip_emoji = (
        args.strip_non_bmp or os.environ.get("MAIL_TO_TASK_STRIP_NON_BMP") == "1"
    )

    account = args.account or args.account_positional or ""
    account_token = build_account_token(account, length=args.acct_len)

    email_message = email.message_from_binary_file(sys.stdin.buffer)

    subject = collapse_whitespace(
        decode_email_header(email_message.get("Subject")) or "(no subject)"
    )
    sender = collapse_whitespace(
        decode_email_header(email_message.get("From")) or "(no sender)"
    )

    message_id = extract_message_id(email_message)
    if not message_id:
        exit_with_message("No Message-ID header found; no task created.")

    lookup_token = build_hash_lookup_token(message_id, length=max(4, args.hash_len))

    if pending_task_ids(lookup_token):
        print(
            "Task already exists for this email; no new task created.",
            file=sys.stderr,
        )
        return 0

    subject_short = truncate(subject, max(10, args.subject_len))

    if account_token:
        description = f"{account_token} {lookup_token} | {subject_short}"
    else:
        description = f"{lookup_token} {subject_short}"

    if strip_emoji:
        description = strip_non_bmp(description)

    annotations = [
        f"mid:{message_id}",
        f"from:{sender}",
    ]

    if not args.no_edit:
        description = edit_in_editor(description)
        if not description:
            print(
                "Empty description after editor; no task created.",
                file=sys.stderr,
            )
            return 1

        # The lookup token (mh_) finds the task for the duplicate check and
        # verification; the account token (ma_) is needed to reopen the mail.
        # Restore either one if it was edited away.
        for token in (lookup_token, account_token):
            if token and token not in description:
                description = f"{token} {description}"

    create_task_with_annotations(description, annotations)
    verify_stored_description(lookup_token, description)

    print("Created Taskwarrior task.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
