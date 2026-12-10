#!/usr/bin/env bash
#
# unified-task.sh - create a Taskwarrior task from the message on stdin.
#
# Called from NeoMutt (<pipe-message>). Looks up which account the message
# belongs to, then hands it to neomutt_helper.sh --mail-to-task.
#
# Usage: unified-task.sh [gmail|gmx] < message
#   The optional account skips the lookup (useful if a macro knows it).
#
# A message delivered to BOTH accounts is one message in notmuch with both
# tags; without an explicit account it is attributed to gmail.
set -euo pipefail

readonly SCRIPT_NAME="${0##*/}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly HELPER="$SCRIPT_DIR/neomutt_helper.sh"

_err() {
	printf '%s: %s\n' "$SCRIPT_NAME" "$*" >&2
}

msg=$(mktemp)

# On any failure: show the error and wait. The NeoMutt macro cannot tell
# that this script failed and sets the todo tag regardless (clear it: ,0).
_on_exit() {
	local rc=$?
	rm -f -- "$msg"
	if ((rc != 0)); then
		printf '\n%s: failed (exit %d). NeoMutt still sets the todo tag; clear it with ,0.\nPress Enter to continue. ' \
			"$SCRIPT_NAME" "$rc" >&2
		read -r _ </dev/tty || true
	fi
}
trap _on_exit EXIT
cat >"$msg"

# Message-ID from the top-level headers only. CRs are stripped first so the
# blank line that ends the headers is found in CRLF messages too.
mid=$(tr -d '\r' <"$msg" | sed -n '1,/^$/p' | sed -e ':a;N;$!ba;s/\n[[:space:]]\+/ /g' |
	grep -m1 -i '^message-id:' |
	sed -E 's/^[^:]*:[[:space:]]*<?([^> ]*)>?.*/\1/' || true)

if [[ -z "$mid" ]]; then
	_err "no Message-ID"
	exit 1
fi

# Count messages with this ID that carry the given account tag. The ID is
# quoted (embedded quotes doubled) so unusual characters cannot break the
# notmuch query.
_count() {
	notmuch count --exclude=false -- "id:\"${mid//\"/\"\"}\" and tag:$1"
}

account="${1:-}"

if [[ -n "$account" ]]; then
	case "$account" in
	gmail | gmx) ;;
	*)
		_err "invalid account: $account"
		exit 2
		;;
	esac
else
	in_gmail=$(_count gmail)
	in_gmx=$(_count gmx)

	if ((in_gmail > 0 && in_gmx > 0)); then
		_err "message is in both accounts; using gmail"
		account=gmail
	elif ((in_gmail > 0)); then
		account=gmail
	elif ((in_gmx > 0)); then
		account=gmx
	else
		_err "unknown account"
		exit 1
	fi
fi

"$HELPER" --mail-to-task -a "$account" <"$msg"
