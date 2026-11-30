#!/usr/bin/env bash
#
# file:
# neomutt_helper.sh

set -euo pipefail
# set -x

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LIB_DIR="$SCRIPT_DIR/../lib"

help() {
	cat <<EOF
Usage: $(basename "$0") [OPTION]

Options:
	--open-html                     Open HTML email content
	--open-file FILE                Open a PDF file or base64-encoded PDF
	--mail-to-task                  Create a task from an email
	--open-mail-from-task ID        Open the corresponding email from a task
	--setup-mail                    Set up mail directories, then sync and index all accounts
	--get-mail-sync-status [STATUS] Show the last mail synchronization result
	-h, --help                      Show this help message
EOF
}

_open_html() {
	local html_file

	if ! html_file=$(python3 "$LIB_DIR/mail_open_html.py"); then
		printf 'Error: could not retrieve HTML email content\n' >&2
		return 1
	fi

	if [[ -z "$html_file" || ! -f "$html_file" || ! -r "$html_file" ]]; then
		printf 'Error: HTML file is missing or unreadable: %s\n' "$html_file" >&2
		return 1
	fi

	if ! command -v qb.sh >/dev/null 2>&1; then
		printf 'Error: qb.sh is not installed or not in PATH\n' >&2
		return 1
	fi

	qb.sh -f "$html_file"
}

_open_pdf() {
	local pdf="${1:?Usage: neomutt_helper.sh --open-file FILE}"
	local tmpdir
	local tmpfile

	if ! command -v zathura >/dev/null 2>&1; then
		printf 'Error: zathura is not installed or not in PATH\n' >&2
		return 1
	fi

	tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/neomutt-helper.XXXXXXXX") || {
		printf 'Error: could not create temporary directory\n' >&2
		return 1
	}

	tmpfile="$tmpdir/document.pdf"

	if [[ -f "$pdf" && -r "$pdf" ]]; then
		if ! cp -- "$pdf" "$tmpfile"; then
			rm -rf -- "$tmpdir"
			printf 'Error: could not copy PDF: %s\n' "$pdf" >&2
			return 1
		fi
	else
		# Preserve support for base64-encoded PDF input.
		if ! printf '%s' "$pdf" | base64 --decode >"$tmpfile"; then
			rm -rf -- "$tmpdir"
			printf 'Error: input is neither a readable file nor valid base64 data\n' >&2
			return 1
		fi
	fi

	# Confirm the decoded/copied content is a PDF.
	if ! head -c 5 "$tmpfile" | grep -q '^%PDF-'; then
		rm -rf -- "$tmpdir"
		printf 'Error: input does not appear to be a PDF\n' >&2
		return 1
	fi

	# Keep the temporary directory alive while the viewer uses the file.
	# The viewer process owns the cleanup operation.
	(
		trap 'rm -rf -- "$tmpdir"' EXIT
		exec zathura "$tmpfile"
	) >/dev/null 2>&1 &

	local viewer_pid=$!
	disown "$viewer_pid" 2>/dev/null || true
}

# ---------------------------------------------------------------------------
# Mail setup (idempotent, safe to re-run)
# ---------------------------------------------------------------------------

# neomutt does not create tmpdir or cache dirs, and /tmp is wiped on reboot.
# Call this from the neomutt launcher too, not only from setup.
_ensure_neomutt_dirs() { # {{{
	local base="/tmp/$USER/neomutt"
	local cache="$HOME/.cache/neomutt"
	local account

	for account in gmail gmx unified; do
		mkdir -p -- "$base/$account" "$cache/$account" || return 1
	done

	# mkdir -p applies the umask to every directory it creates, so set the
	# mode explicitly on each level instead of relying on -m.
	chmod 700 -- "/tmp/$USER" "$base" "$cache" || return 1

	for account in gmail gmx unified; do
		chmod 700 -- "$base/$account" "$cache/$account" || return 1
	done
} # }}}

_setup_mail() { # {{{
	local mailroot="$HOME/.mail"
	local nm_dir="$HOME/.config/neomutt"
	local state_dir="${STATE_DIR:-$HOME/.local/state/minx}"
	local account
	local box
	local file
	local hook_dir
	local count
	local failed=0
	local -a mailboxes=(
		"$mailroot/gmail/[Gmail]/All Mail"
		"$mailroot/gmail/[Gmail]/Bin"
		"$mailroot/gmail/[Gmail]/Drafts"
		"$mailroot/gmail/[Gmail]/Sent Mail"
		"$mailroot/gmail/[Gmail]/Spam"
		"$mailroot/gmx/Entwürfe"
		"$mailroot/gmx/Gelöscht"
		"$mailroot/gmx/Gesendet"
		"$mailroot/gmx/INBOX"
		"$mailroot/gmx/Spamverdacht"
	)
	local -a config_files=(
		"$nm_dir/neomuttrc-notmuch"
		"$nm_dir/accounts/gmail-notmuch.rc"
		"$nm_dir/accounts/gmx-notmuch.rc"
		"$nm_dir/accounts/unified-notmuch.rc"
		"$nm_dir/identities/gmail.rc"
		"$nm_dir/identities/gmx.rc"
		"$HOME/.mbsyncrc"
	)

	_require_commands mbsync notmuch muchsync flock msmtp neomutt || return 1

	printf '==> Checking configuration files\n'
	for file in "${config_files[@]}"; do
		if [[ -r "$file" ]]; then
			printf 'ok      %s\n' "$file"
		else
			printf 'MISSING %s\n' "$file" >&2
			failed=1
		fi
	done
	((failed == 0)) || return 1

	printf '\n==> Checking notmuch\n'
	hook_dir=$(notmuch config get database.hook_dir)
	if [[ -z "$hook_dir" ]]; then
		printf 'Error: database.hook_dir is not set\n' >&2
		return 1
	fi
	if [[ ! -x "$hook_dir/post-new" ]]; then
		printf 'Error: %s/post-new is missing or not executable\n' "$hook_dir" >&2
		return 1
	fi
	printf 'hook    %s/post-new\n' "$hook_dir"
	printf 'path    %s\n' "$(notmuch config get database.path)"

	if [[ "$(notmuch config get database.path)" != "$mailroot" ]]; then
		printf 'Warning: database.path is not %s (muchsync needs the Maildir root)\n' \
			"$mailroot" >&2
	fi

	printf '\n==> Creating Maildir folders\n'
	for box in "${mailboxes[@]}"; do
		mkdir -p -- "$box/cur" "$box/new" "$box/tmp" || {
			printf 'Error: could not create Maildir: %s\n' "$box" >&2
			return 1
		}
	done
	printf '%d folders ready under %s\n' "${#mailboxes[@]}" "$mailroot"

	printf '\n==> Creating state, log, cache and temp directories\n'
	mkdir -p -- "$state_dir/mail/locks" "$state_dir/logs" || return 1
	chmod 700 -- "$state_dir/mail" "$state_dir/mail/locks" || return 1
	_ensure_neomutt_dirs || return 1
	printf 'ok\n'

	for account in gmail gmx; do
		printf '\n==> mbsync %s\n' "$account"
		if ! mbsync -V "$account"; then
			printf 'Error: mbsync failed for %s\n' "$account" >&2
			failed=1
		fi
	done

	printf '\n==> notmuch new (runs post-new)\n'
	if ! notmuch new; then
		printf 'Error: notmuch new failed\n' >&2
		return 1
	fi

	printf '\n==> Verification\n'
	for file in tag:gmail-all-mail tag:gmx-inbox tag:u-all tag:new; do
		count=$(notmuch count "$file")
		printf '%-20s %s\n' "$file" "$count"
	done
	printf '(tag:new must be 0; the other counts must be above 0)\n'

	if ((failed != 0)); then
		printf '\nSetup finished with errors\n' >&2
		return 1
	fi

	printf '\nDone. Start with: MAIL_ACCOUNT=gmx-notmuch neomutt -F %s/neomuttrc-notmuch\n' \
		"$nm_dir"
} # }}}

_get_mail_sync_status() {
	local status="${1:-}"
	local state_dir="${STATE_DIR:-$HOME/.local/state/minx}/mail"
	local stale_minutes=60
	local account="${status%% *}"
	local sync="Sync: Unknown"
	local oldest=""
	local stamp
	local file
	local ts
	local epoch
	local symbol
	local -a files=()

	case "$account" in
	gmail | gmx) files=("$state_dir/last-sync-$account") ;;
	unified) files=("$state_dir/last-sync-gmail" "$state_dir/last-sync-gmx") ;;
	*) files=("$state_dir/last-sync") ;;
	esac

	# The oldest stamp wins; a missing or malformed stamp means unknown.
	for file in "${files[@]}"; do
		if [[ ! -r "$file" ]]; then
			oldest=""
			break
		fi

		stamp=$(<"$file")

		if [[ ! "$stamp" =~ ^[0-9]{8}T[0-9]{4}$ ]]; then
			oldest=""
			break
		fi

		if [[ -z "$oldest" || "$stamp" < "$oldest" ]]; then
			oldest="$stamp"
		fi
	done

	if [[ -n "$oldest" ]]; then
		ts="${oldest:0:4}-${oldest:4:2}-${oldest:6:2} ${oldest:9:2}:${oldest:11:2}"

		if epoch=$(date -d "$ts" +%s 2>/dev/null); then
			if (($(date +%s) - epoch > stale_minutes * 60)); then
				symbol="!"
			else
				symbol="✓"
			fi

			if [[ "${oldest:0:8}" == "$(date +%Y%m%d)" ]]; then
				sync="$(date -d "@$epoch" '+%H:%M') $symbol "
			else
				sync="$(date -d "@$epoch" '+%d %b %H:%M') $symbol "
			fi
		fi
	fi

	if [[ -n "$status" ]]; then
		printf '%s | %s\n' "$status" "$sync"
	else
		printf '%s\n' "$sync"
	fi
}

_mail_to_task() {
	python3 "$LIB_DIR/mail_to_task.py" "$@"
}

_open_mail_from_task() {
	local taskid="${1:?--open-mail-from-task <taskid> : taskid not set}"
	"$LIB_DIR/open_mail_from_task.sh" "$taskid"
}

main() {
	local action="--help"

	if (($# > 0)); then
		action="$1"
		shift
	fi

	case "$action" in
	--open-html)
		_open_html "$@"
		;;

	--open-file)
		_open_pdf "$@"
		;;

	--get-mail-sync-status)
		_get_mail_sync_status "$@"
		;;

	--setup-mail)
		_setup_mail
		;;

	--mail-to-task)
		_mail_to_task "$@"
		;;

	--open-mail-from-task)
		_open_mail_from_task "$@"
		;;

	-h | --help)
		help
		;;

	*)
		printf 'Error: unknown option: %s\n\n' "$action" >&2
		help >&2
		return 2
		;;
	esac
}

main "$@"
