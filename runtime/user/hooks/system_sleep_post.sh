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

_wait_for_wifi() {
	local timeout=180 # 3 min
	local interval=2
	local elapsed=0
	local wifi_state
	local network_state

	printf "Waiting for internet connection (timeout: %s seconds)...\n" "$timeout"

	while [ "$elapsed" -lt "$timeout" ]; do
		wifi_state=$(nmcli -t -f WIFI general) || return 1
		network_state=$(nmcli -t -f STATE general) || return 1

		if [ "$wifi_state" = "enabled" ] &&
			[ "$network_state" = "connected" ] &&
			ping -c 1 -W 2 1.1.1.1 >/dev/null 2>&1 &&
			getent hosts debian.org >/dev/null 2>&1; then
			printf "Internet connection is active (IP and DNS).\n"
			notify-send "Internet connected" "Network is active"
			return 0
		fi

		sleep "$interval"
		elapsed=$((elapsed + interval))
	done

	printf "Timeout: Internet unavailable after %s seconds.\n" "$timeout" >&2
	return 1
}

_actions() {
	wifi on || return 1
	_wait_for_wifi || return 1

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
