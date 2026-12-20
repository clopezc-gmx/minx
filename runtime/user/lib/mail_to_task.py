#!/usr/bin/env python3
"""
mail_to_task.py - turn an email (stdin) into a Taskwarrior task:
project:<project-name>, +email, +ma-<acct>.

Skipped if a pending task with the same <hash> token already exists.

Description:  <hash> | <subject>        (emoji removed; --keep-emoji keeps them)
Annotations:  mid:<message-id>, from:<sender>
Tags:         DEFAULT_TAGS (+email) and +ma-<acct>; never shown in the editor

The task is created in ONE "task import" call; the stored description is read
back and any difference is reported on stderr.

Editor ($VISUAL / $EDITOR / vim, attached to /dev/tty):
  <hash> | <subject> | +<++>:
Replace <++> with the project, as the last word:
  +name:             one level, trailing ":"
  +main:sub[:sub2]  several levels, no trailing ":"
Levels may contain letters, numbers, "-" and "_"; the project is stored as
typed (name, main:sub). Tag deleted: default project. Invalid tag or untouched
<++>: the editor reopens with the error on top ("# " lines are ignored).
"""

from __future__ import annotations

import argparse
import base64
import email
import email.policy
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
from email.message import Message

# Project used when the editor text has no project tag.
DEFAULT_PROJECT = "email"

# Taskwarrior tags added to every new task (not shown in the editor).
DEFAULT_TAGS: list[str] = ["email"]

# Project tag in the editor: placeholder to fill in, and the allowed level syntax.
PROJECT_PLACEHOLDER = "<++>"
PROJECT_TAG_TEMPLATE = f"+{PROJECT_PLACEHOLDER}:"
PROJECT_LEVEL_RE = re.compile(r"[A-Za-z0-9_-]+")


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# Emoji and friends: everything above U+FFFF, the misc-symbols/dingbats blocks,
# variation selector-16 and the zero-width joiner.
EMOJI_RE = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]")


def remove_emoji(text: str) -> str:
    """Remove emoji, then tidy whitespace."""
    return collapse_whitespace(EMOJI_RE.sub("", text))


def strip_trailing_separator(text: str) -> str:
    """Remove whitespace and one trailing '|' left over from the project tag."""
    return re.sub(r"\s*\|?\s*$", "", text)


def parse_project_tag(tag: str) -> tuple[str | None, str | None]:
    """Validate a project tag; return (project, error).

    One level:   '+name:'      (trailing ':' required)  -> 'name'
    Two or more: '+a:b:c'      (NO trailing ':')        -> 'a:b:c'
    The ':' between levels is kept in the stored project.
    """
    body = tag[1:]
    has_trailing_colon = body.endswith(":")
    levels = (body[:-1] if has_trailing_colon else body).split(":")

    if len(levels) > 1 and has_trailing_colon:
        return None, (
            f"multi-level project tag {tag!r} must not end with ':' "
            "(use +a:b, not +a:b:)"
        )
    if len(levels) == 1 and not has_trailing_colon:
        return None, (
            f"project tag {tag!r} must end with ':' for a single level (+name:), "
            "or have several levels without a trailing ':' (+a:b)"
        )

    for level in levels:
        if not PROJECT_LEVEL_RE.fullmatch(level):
            return None, (
                f"invalid project name {level!r} in {tag!r}: "
                "only letters, numbers, '-' and '_' are allowed"
            )
    return ":".join(levels), None


def split_project_tag(text: str) -> tuple[str, str | None, str | None]:
    """Split the editor text into (description, project, error).

    The project tag is whatever follows the last '|' if that starts with '+'
    (so '+bad name:' is caught), otherwise the last word if it starts with '+'.
    - No tag: project is None, no error (the default project is used).
    - Invalid tag, including the untouched placeholder: error is set.
    """
    head, sep, tail = text.rpartition("|")
    tail = tail.strip()
    if sep and tail.startswith("+"):
        tag, description = tail, head.strip()
    else:
        head, _, last = text.rpartition(" ")
        if not last.startswith("+"):
            return strip_trailing_separator(text), None, None
        tag, description = last, strip_trailing_separator(head)

    if PROJECT_PLACEHOLDER in tag:
        return (
            description,
            None,
            (
                f"project tag {tag!r} still contains the placeholder "
                f"{PROJECT_PLACEHOLDER}: replace it with a project name"
            ),
        )

    if re.search(r"\s", tag):
        return description, None, f"project tag {tag!r} must not contain spaces"

    project, error = parse_project_tag(tag)
    return description, project, error


def truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def run_command(
    arguments: list[str], stdin_text: str | None = None
) -> subprocess.CompletedProcess[str]:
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
    return b32[:length]


def build_account_tag(account: str) -> str:
    """Return the Taskwarrior tag for the mail account: 'gmx' -> 'ma-gmx'."""
    safe = re.sub(r"[^A-Za-z0-9]+", "-", account or "").strip("-").lower()
    return f"ma-{safe}" if safe else ""


def task_base_args() -> list[str]:
    return ["task", "rc.verbose:nothing", "rc.color:off", "rc.context="]


def pending_task_ids(lookup_token: str) -> list[str]:
    result = run_command(
        task_base_args() + ["status:pending", f"description.has:{lookup_token}", "ids"]
    )

    # Taskwarrior exits 1 when the filter matches nothing.
    if result.returncode not in (0, 1):
        exit_with_message(
            f"Taskwarrior query failed: {result.stderr.strip() or result.stdout.strip()}"
        )

    return result.stdout.strip().split()


def create_task_with_annotations(
    description: str,
    annotations: list[str],
    project: str | None = None,
    tags: list[str] | None = None,
) -> None:
    """Create the task and its annotations in a single "task import" call."""
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    task: dict = {
        "uuid": str(uuid.uuid4()),
        "status": "pending",
        "entry": now,
        "description": description,
        "tags": list(dict.fromkeys([*DEFAULT_TAGS, *(tags or [])])),
    }
    if project:
        task["project"] = project

    task["annotations"] = [{"entry": now, "description": a} for a in annotations]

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
    result = run_command(
        task_base_args()
        + ["status:pending", f"description.has:{lookup_token}", "export"]
    )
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


def edit_in_editor(initial_text: str, header: str | None = None) -> str:
    """Edit text in $VISUAL/$EDITOR. Lines starting with '# ' are ignored."""
    editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vim")

    fd, path = tempfile.mkstemp(prefix="mail_to_task_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            if header:
                f.write(f"# {header}\n# Lines starting with '# ' are ignored.\n")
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

        lines = [ln for ln in edited.splitlines() if not ln.startswith("# ")]
        return collapse_whitespace(" ".join(lines))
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
        "--keep-emoji",
        action="store_true",
        help="do not remove emoji from the subject and sender",
    )
    p.add_argument("--hash-len", type=int, default=10)
    p.add_argument("--subject-len", type=int, default=130)
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)

    account = args.account or args.account_positional or ""
    account_tag = build_account_tag(account)

    email_message = email.message_from_binary_file(
        sys.stdin.buffer, policy=email.policy.default
    )

    subject = collapse_whitespace(str(email_message.get("Subject") or ""))
    sender = collapse_whitespace(str(email_message.get("From") or ""))
    if not args.keep_emoji:
        subject, sender = remove_emoji(subject), remove_emoji(sender)
    subject = subject or "(no subject)"
    sender = sender or "(no sender)"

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
    description = f"{lookup_token} | {subject_short}"

    annotations = [
        f"mid:{message_id}",
        f"from:{sender}",
    ]

    project = DEFAULT_PROJECT

    if not args.no_edit:
        # The project tag goes at the end, after the mail title.
        text = f"{description} | {PROJECT_TAG_TEMPLATE}"
        header = None

        # Re-open the editor until the project tag is valid.
        while True:
            edited = edit_in_editor(text, header)
            description, edited_project, error = split_project_tag(edited)
            if not error:
                break
            text = edited
            header = f"{error}. Fix it, or delete the tag to use the default project."

        if edited_project:
            project = edited_project

        if not description:
            print(
                "Empty description after editor; no task created.",
                file=sys.stderr,
            )
            return 1

        # The lookup token (hash) finds the task for the duplicate check and
        # verification. Restore it if it was edited away.
        if lookup_token not in description:
            description = f"{lookup_token} {description}"

    create_task_with_annotations(
        description, annotations, project, [account_tag] if account_tag else []
    )
    verify_stored_description(lookup_token, description)

    print("Created Taskwarrior task.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
