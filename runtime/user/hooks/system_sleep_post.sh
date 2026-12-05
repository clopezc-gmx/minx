#!/usr/bin/env bash
# shellcheck disable=SC1091 # path is resolved at runtime.
# sleep_post.sh
# Post-suspend / post-hibernate hook

set -euo pipefail

if ((EUID == 0)); then
	printf '%s\n' "=> Run $0 as a user." >&2
	exit 1
fi

#=================================================================================
# Configuration
#=================================================================================

source "/etc/profile.d/minx_profile.sh"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../lib/hooks_helper.sh"

LOGS_DIR="$HOME/.local/state/minx/logs"
mkdir -p "$LOGS_DIR"

LOGFILE="$LOGS_DIR/sleep_post.log"

#=================================================================================
# Helpers
#=================================================================================

_actions() {
	ssync.sh mail &
	ssync.sh taskwarrior &
	ssync.sh passwords &
}

#=================================================================================
# Main
#=================================================================================

main() {
	local action="${1:-unknown}"

	hh_printmsg "=> Run actions post $action"

	_actions

	hh_printmsg "=> Done"
}

hh_run_and_log "$LOGFILE" main "$@"
