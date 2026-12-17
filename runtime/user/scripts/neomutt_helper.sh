#!/usr/bin/env bash
#
# neomutt_helper.sh - helpers called from the NeoMutt configuration.
#
# Design notes:
#   * State paths follow ssync.sh exactly (same expression, same layout), so
#     the sync stamps ssync.sh writes are the ones the status bar reads.
#   * Anything started from a NeoMutt macro must detach and must not touch
#     the terminal, or NeoMutt freezes or its screen gets corrupted.
#   * Never enable `set -x`: paths and message contents may be sensitive.
set -euo pipefail

readonly SCRIPT_NAME="${0##*/}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly LIB_DIR="$SCRIPT_DIR/../lib"

# Same expression as ssync.sh. Do NOT let an environment variable override
# it, or the helper and ssync.sh could disagree about where stamps live.
readonly STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/minx"

help() {
	cat <<EOF
Usage: $SCRIPT_NAME [OPTION]

Options:
	--open-html                     Open HTML email content
	--open-file FILE                Open a PDF file or base64-encoded PDF
	--mail-to-task                  Create a task from an email
	--mail-to-event                 Create a khal event from an email
	--open-mail-from-task ID        Open the corresponding email from a task
	--khard-query TERM              Query khard (for NeoMutt query_command)
	--khard-compose                 Pick or type a recipient in rofi, write the compose command file
	--setup-mail                    Set up mail directories, then sync and index all accounts
	--ensure-dirs                   Create the NeoMutt temp and cache directories (run before neomutt)
	--get-mail-sync-status [STATUS] Show the last mail synchronization result
	-h, --help                      Show this help message
EOF
}

# ---------------------------------------------------------------------------
# Generic helpers (same behaviour and message style as ssync.sh)
# ---------------------------------------------------------------------------

_err() { # {{{
	printf '%s: %s\n' "$SCRIPT_NAME" "$*" >&2
} # }}}

_require_commands() { # {{{
	local command
	local missing=0

	for command in "$@"; do
		if ! command -v "$command" >/dev/null 2>&1; then
			_err "required command not found: $command"
			missing=1
		fi
	done

	return "$missing"
} # }}}

# ---------------------------------------------------------------------------
# Viewers
# ---------------------------------------------------------------------------

_open_html() {
	local html_file

	_require_commands qb.sh setsid || return 1

	if ! html_file=$(python3 "$LIB_DIR/mail_open_html.py"); then
		_err "could not retrieve HTML email content"
		return 1
	fi

	if [[ -z "$html_file" || ! -f "$html_file" || ! -r "$html_file" ]]; then
		_err "HTML file is missing or unreadable: $html_file"
		return 1
	fi

	# Detach completely: new session, no stdin/stdout/stderr. Otherwise
	# NeoMutt waits for the browser to exit (or the browser writes to the
	# terminal NeoMutt is drawing on).
	setsid -f qb.sh -f "$html_file" </dev/null >/dev/null 2>&1
}

_open_pdf() {
	local pdf="${1:?Usage: $SCRIPT_NAME --open-file FILE}"
	local workdir
	local tmpfile

	_require_commands zathura || return 1

	workdir=$(mktemp -d "${TMPDIR:-/tmp}/neomutt-helper.XXXXXXXX") || {
		_err "could not create temporary directory"
		return 1
	}

	tmpfile="$workdir/document.pdf"

	if [[ -f "$pdf" && -r "$pdf" ]]; then
		if ! cp -- "$pdf" "$tmpfile"; then
			rm -rf -- "$workdir"
			_err "could not copy PDF: $pdf"
			return 1
		fi
	else
		# Preserve support for base64-encoded PDF input.
		if ! printf '%s' "$pdf" | base64 --decode >"$tmpfile"; then
			rm -rf -- "$workdir"
			_err "input is neither a readable file nor valid base64 data"
			return 1
		fi
	fi

	# Confirm the decoded/copied content is a PDF. (Command substitution
	# instead of `head | grep -q`, which can fail under pipefail via SIGPIPE.)
	if [[ "$(head -c 5 "$tmpfile")" != "%PDF-" ]]; then
		rm -rf -- "$workdir"
		_err "input does not appear to be a PDF"
		return 1
	fi

	# Keep the temporary directory alive while the viewer uses the file,
	# then remove it. The viewer must NOT be started with `exec`: exec
	# replaces the subshell, so its cleanup would never run.
	(
		zathura "$tmpfile" || true
		rm -rf -- "$workdir"
	) </dev/null >/dev/null 2>&1 &

	disown "$!" 2>/dev/null || true
}

# ---------------------------------------------------------------------------
# Contacts (khard)
# ---------------------------------------------------------------------------

# For NeoMutt's query_command. Output format: a header line (ignored by
# NeoMutt), then "email<TAB>name<TAB>info" per match.
# `khard email --parsable` prints: email<TAB>name<TAB>type
_khard_query() {
	local query="${1:?Usage: $SCRIPT_NAME --khard-query TERM}"

	_require_commands khard || return 1

	printf 'khard results\n'
	khard email --parsable --remove-first-line "$query" 2>/dev/null |
		awk -F'\t' 'NF >= 2 { printf "%s\t%s\t%s\n", $1, $2, $3 }'
}

# Rofi picker over all addressbooks. Prints "Name <email>" on stdout and
# fails if nothing was chosen (rofi cancelled).
_khard_pick() {
	local choice

	_require_commands khard rofi || return 1

	choice=$(
		khard email --parsable --remove-first-line 2>/dev/null |
			awk -F'\t' 'NF >= 2 { printf "%s <%s>\n", $2, $1 }' |
			rofi -dmenu -i -p "To" 2>/dev/null
	) || return 1

	[[ -n "$choice" ]] || return 1
	printf '%s' "$choice"
}

# Reduce rofi's answer to one bare, validated address, or fail.
# The answer is either a stored contact ("Name <email>") or text typed
# in rofi that matched nothing. Both go through the same strict check, because
# the address ends up inside a double-quoted NeoMutt string where $, `, \ and "
# would be interpreted: the character set below excludes all of them.
_khard_extract_email() {
	local input="${1:-}"
	local email
	local angle='<([^<>]*)>[[:space:]]*$'
	local valid="^[[:alnum:]._%+'-]+@[[:alnum:].-]+\.[[:alpha:]]{2,}\$"

	if [[ "$input" =~ $angle ]]; then
		email="${BASH_REMATCH[1]}"
	else
		email="${input#"${input%%[![:space:]]*}"}"
		email="${email%"${email##*[![:space:]]}"}"
	fi

	[[ "$email" =~ $valid ]] || return 1
	printf '%s' "$email"
}

# Pick a recipient and write a small NeoMutt command file that composes a
# mail to it. The macro sources that file right after this returns.
# Cancelled, empty or invalid input leaves the file empty, so nothing happens.
# Only the bare address is pushed: "<...>" inside a pushed string would be
# read by NeoMutt as a key name.
_khard_compose() {
	local pick
	local email
	local out_dir="/tmp/$USER/neomutt"
	local out="$out_dir/khard-compose.cmd"

	mkdir -p -- "$out_dir" || return 1
	: >"$out"

	pick=$(_khard_pick) || return 0
	[[ -n "$pick" ]] || return 0

	if email=$(_khard_extract_email "$pick"); then
		printf 'push "<mail>%s<enter>"\n' "$email" >"$out"
	else
		# rofi window instead of the terminal, which NeoMutt is drawing on
		rofi -e "Not a valid address: $pick" >/dev/null 2>&1 || true
	fi
}

# ---------------------------------------------------------------------------
# Mail setup (idempotent, safe to re-run)
# ---------------------------------------------------------------------------

# neomutt does not create tmpdir or cache dirs, and /tmp is wiped on reboot.
# Run it before every neomutt start (neomutt_helper.sh --ensure-dirs), not only
# from setup. It is idempotent and fast.
_ensure_neomutt_dirs() { # {{{
	local base="/tmp/$USER/neomutt"
	local cache="$HOME/.cache/neomutt"
	local account

	for account in gmail gmx unified; do
		mkdir -p -- "$base/$account" "$cache/$account" || return 1
	done

	# mkdir -p applies the umask to every directory it creates, so set the
	# mode explicitly on each level instead of relying on -m.
	# Temporary HTML files of ,h (pruned after 24 h by mail_open_html.py)
	mkdir -p -- "$cache/html" || return 1
	chmod 700 -- "/tmp/$USER" "$base" "$cache" "$cache/html" || return 1

	for account in gmail gmx unified; do
		chmod 700 -- "$base/$account" "$cache/$account" || return 1
	done
} # }}}

_setup_mail() { # {{{
	local mailroot="$HOME/.mail"
	local nm_dir="$HOME/.config/neomutt"
	local account
	local box
	local file
	local tag
	local hook_dir
	local count
	local out
	local err
	local errfile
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
		"$nm_dir/neomuttrc-notmuch.rc"
		"$nm_dir/dracula.muttrc"
		"$nm_dir/accounts/gmail-notmuch.rc"
		"$nm_dir/accounts/gmx-notmuch.rc"
		"$nm_dir/accounts/unified-notmuch.rc"
		"$nm_dir/accounts/views.rc"
		"$nm_dir/identities/gmail.rc"
		"$nm_dir/identities/gmx.rc"
		"$HOME/.mbsyncrc"
		"$HOME/.msmtprc"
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
	if [[ "$(stat -c %a "$HOME/.msmtprc")" != 600 ]]; then
		_err "warning: ~/.msmtprc should be mode 600 (msmtp refuses to run otherwise)"
	fi

	errfile=$(mktemp) || return 1
	# neomutt's exit code is unreliable for -Q: some versions return 0 although
	# the config has errors (printed on stderr), others return nonzero on
	# success. So check the output: the variable must print and stderr must
	# stay empty.
	for account in gmail gmx unified; do
		out=$(MAIL_ACCOUNT="$account-notmuch" neomutt -F "$nm_dir/neomuttrc-notmuch.rc" \
			-Q nm_db_limit 2>"$errfile" </dev/null) || true
		err=$(<"$errfile")
		if [[ "$out" != *nm_db_limit* || -n "$err" ]]; then
			_err "neomutt config does not parse for $account"
			if [[ -n "$err" ]]; then printf '%s\n' "$err" >&2; fi
			failed=1
		fi
	done
	rm -f -- "$errfile"

	((failed == 0)) || return 1

	printf '\n==> Checking notmuch\n'
	hook_dir=$(notmuch config get database.hook_dir)
	if [[ -z "$hook_dir" ]]; then
		_err "database.hook_dir is not set"
		return 1
	fi
	if [[ ! -x "$hook_dir/post-new" ]]; then
		_err "$hook_dir/post-new is missing or not executable"
		return 1
	fi
	printf 'hook    %s/post-new\n' "$hook_dir"
	printf 'path    %s\n' "$(notmuch config get database.path)"

	if [[ "$(notmuch config get database.path)" != "$mailroot" ]]; then
		_err "warning: database.path is not $mailroot (muchsync needs the Maildir root)"
	fi

	printf '\n==> Creating Maildir folders\n'
	for box in "${mailboxes[@]}"; do
		mkdir -p -- "$box/cur" "$box/new" "$box/tmp" || {
			_err "could not create Maildir: $box"
			return 1
		}
	done
	printf '%d folders ready under %s\n' "${#mailboxes[@]}" "$mailroot"

	# Same layout ssync.sh uses: $STATE_DIR/mail (stamps, locks) and logs.
	printf '\n==> Creating state, log, cache and temp directories\n'
	mkdir -p -- "$STATE_DIR/mail/locks" "$STATE_DIR/logs" || return 1
	chmod 700 -- "$STATE_DIR" "$STATE_DIR/mail" "$STATE_DIR/mail/locks" \
		"$STATE_DIR/logs" || return 1
	_ensure_neomutt_dirs || return 1
	printf 'ok\n'

	for account in gmail gmx; do
		printf '\n==> mbsync %s\n' "$account"
		if ! mbsync -V "$account"; then
			_err "mbsync failed for $account"
			failed=1
		fi
	done

	printf '\n==> notmuch new (runs post-new)\n'
	if ! notmuch new; then
		_err "notmuch new failed"
		return 1
	fi

	printf '\n==> Verification\n'
	for tag in tag:gmail tag:gmx tag:all tag:new; do
		count=$(notmuch count "$tag")
		printf '%-20s %s\n' "$tag" "$count"
	done
	printf '(tag:new must be 0; the other counts must be above 0)\n'

	if ((failed != 0)); then
		printf '\nSetup finished with errors\n' >&2
		return 1
	fi

	printf '\nDone. Start with: MAIL_ACCOUNT=gmx-notmuch neomutt -F %s/neomuttrc-notmuch.rc\n' \
		"$nm_dir"
} # }}}

# ---------------------------------------------------------------------------
# Status bar
# ---------------------------------------------------------------------------

# Called from status_format on every redraw: keep it cheap (file reads only,
# no network, no notmuch).
_get_mail_sync_status() {
	local status="${1:-}"
	local state_dir="$STATE_DIR/mail"
	local stale_minutes=60
	local account
	local sync="Sync: Unknown"
	local oldest=""
	local stamp
	local file
	local ts
	local epoch
	local symbol
	local -a files=()

	# status looks like "Gmail | <mailbox> | 3 new": the first word names the
	# view. Match case-insensitively, as the neomutt config capitalises it.
	account="${status%% *}"
	account="${account,,}"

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

# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

_mail_to_task() {
	python3 "$LIB_DIR/mail_to_task.py" "$@"
}

_mail_to_event() {
	python3 "$LIB_DIR/mail_to_event.py" "$@"
}

_open_mail_from_task() {
	local taskid="${1:?--open-mail-from-task <taskid> : taskid not set}"
	"$LIB_DIR/open_mail_from_task.sh" "$taskid"
}

# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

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

	--ensure-dirs)
		_ensure_neomutt_dirs
		;;

	--mail-to-task)
		_mail_to_task "$@"
		;;

	--mail-to-event)
		_mail_to_event "$@"
		;;

	--open-mail-from-task)
		_open_mail_from_task "$@"
		;;

	--khard-query)
		_khard_query "$@"
		;;

	--khard-compose)
		_khard_compose
		;;

	-h | --help)
		help
		;;

	*)
		_err "unknown option: $action"
		printf '\n' >&2
		help >&2
		return 2
		;;
	esac
}

main "$@"
