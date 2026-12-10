#!/usr/bin/env python3
"""
mail_open_html.py

Extract the HTML part of an email and print the path of a file holding it.

The raw message is read from stdin (NeoMutt's <pipe-message>) or from the
file given as the first argument. The caller (neomutt_helper.sh) opens the
printed path in the browser; this script never starts a browser itself.

Files are written to ~/.cache/neomutt/html (mode 0700, files 0600) and
files older than a day are removed on every run, so they do not pile up.
"""

from __future__ import annotations

import email
import os
import sys
import tempfile
import time
from email import policy
from email.message import EmailMessage
from pathlib import Path

MAX_AGE_SECONDS = 24 * 60 * 60


def cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    directory = base / "neomutt" / "html"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    return directory


def prune(directory: Path) -> None:
    """Remove old files; the browser has long since loaded them."""
    cutoff = time.time() - MAX_AGE_SECONDS
    for path in directory.glob("*.html"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def decode_part(part: EmailMessage) -> str:
    """Return the text of a part, surviving unknown or broken charsets."""
    try:
        return part.get_content()
    except (LookupError, UnicodeError, KeyError):
        payload = part.get_payload(decode=True) or b""
        return payload.decode("utf-8", errors="replace")


def find_html(msg: EmailMessage, allow_attachments: bool) -> str | None:
    """Return the first text/html part, depth first."""
    for part in msg.walk():
        if part.get_content_type() != "text/html":
            continue
        if not allow_attachments and part.get_content_disposition() == "attachment":
            continue
        return decode_part(part)
    return None


def main() -> int:
    if len(sys.argv) > 1:
        with open(sys.argv[1], "rb") as f:
            msg = email.message_from_binary_file(f, policy=policy.default)
    else:
        msg = email.message_from_binary_file(sys.stdin.buffer, policy=policy.default)

    # Prefer the message body; fall back to an attached .html file.
    html_content = find_html(msg, allow_attachments=False) or find_html(
        msg, allow_attachments=True
    )

    if not html_content:
        print("No HTML content found in this email.", file=sys.stderr)
        return 1

    directory = cache_dir()
    prune(directory)

    # "utf-8-sig" writes a BOM. The text was decoded from the original
    # charset, so a stale <meta charset=...> in the HTML would otherwise make
    # the browser misread it; a BOM takes precedence over the meta tag.
    with tempfile.NamedTemporaryFile(
        "w",
        suffix=".html",
        dir=directory,
        delete=False,
        encoding="utf-8-sig",
    ) as tmpfile:
        tmpfile.write(html_content)
        tmpname = tmpfile.name

    # Print the file path so the calling script can open it.
    print(tmpname)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
