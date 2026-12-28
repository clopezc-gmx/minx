#!/usr/bin/env bash
# Usage: plan [todo-file]
set -euo pipefail

cal=planning
todos="${1:-$HOME/today.txt}"

die() {
	echo "Error: $*" >&2
	exit 1
}
for cmd in khal vdirsyncer; do
	command -v "$cmd" >/dev/null || die "$cmd not found"
done
khal printcalendars | grep -qx "$cal" || die "no calendar named '$cal'"

if ! vdirsyncer sync; then
	read -rp "Sync failed. Continue with local data? [y/N] " a
	[[ $a == y ]] || exit 1
fi

plan=$(mktemp)
busy=$(mktemp)
done_ok=0
cleanup() {
	rm -f "$busy"
	if ((done_ok)); then rm -f "$plan"; else echo "Your plan is saved in $plan"; fi
}
trap cleanup EXIT

{
	echo "# Format: HH:MM DURATION|END TITLE   (e.g. 09:00 1h30m Report)"
	echo "# Already booked today:"
	khal list today 1d | sed 's/^/# /'
	echo
	if [[ -f $todos ]]; then sed 's/^/# /' "$todos"; else echo "# No file: $todos"; fi
	if command -v task >/dev/null; then
		echo "# --- Taskwarrior ---"
		task rc.verbose=nothing rc.report.next.columns=description.desc \
			rc.report.next.labels=Task next limit:15 | sed 's/^/# /' || true
	fi
} >"$plan"

check() {
	khal list today 1d --day-format "" --format "{start-time}-{end-time} {title}" >"$busy"
	awk -v now="$(date +%H:%M)" '
    function mins(t,  a) { split(t, a, ":"); return a[1]*60 + a[2] }
    function add() { n++; S[n]=s; E[n]=e; L[n]=$0; seen[tolower(title)]=1 }
    function err(m) { print "ERROR " m ": " $0; errors=1 }
    function warn(m) { print "Warning, " m ": " $0; warnings=1 }
    BEGIN { T = "^([01]?[0-9]|2[0-3]):[0-5][0-9]$" }
    FILENAME == ARGV[1] {
      if ($1 ~ /^[0-9][0-9]:[0-9][0-9]-[0-9][0-9]:[0-9][0-9]$/) {
        split($1, t, "-"); s = mins(t[1]); e = mins(t[2]); if (e <= s) e = 1440
        title = $0; sub(/^[^ ]+ /, "", title); add()
      }
      next
    }
    /^[ \t]*(#|$)/ { next }
    {
      blocks++
      if (NF < 3 || $1 !~ T) { err("bad format or start time"); next }
      s = mins($1)
      if ($2 ~ T) e = mins($2)
      else if ($2 ~ /^([0-9]+h)?([0-9]+m)?$/) {
        d = 0
        if (match($2, /[0-9]+h/)) d += substr($2, RSTART, RLENGTH-1) * 60
        if (match($2, /[0-9]+m/)) d += substr($2, RSTART, RLENGTH-1)
        e = s + d
      } else { err("bad duration or end time"); next }
      if (e <= s || e > 1440) { err("empty block or past midnight"); next }
      title = $0; sub(/^[ \t]*[^ \t]+[ \t]+[^ \t]+[ \t]+/, "", title)
      if (s < mins(now)) warn("starts in the past")
      if (tolower(title) in seen) warn("title already scheduled")
      for (i = 1; i <= n; i++)
        if (s < E[i] && e > S[i]) warn("overlaps [" L[i] "]")
      add()
    }
    END { exit !blocks ? 3 : errors ? 2 : warnings ? 1 : 0 }
  ' "$busy" "$plan"
}

while true; do
	${EDITOR:-vim} "$plan"
	rc=0
	check || rc=$?
	case $rc in
	3)
		echo "Nothing to schedule."
		done_ok=1
		exit 0
		;;
	2) read -rp "[e]dit or [q]uit? " a ;;
	*)
		grep -Ev '^[[:space:]]*(#|$)' "$plan"
		read -rp "[c]reate, [e]dit or [q]uit? " a
		;;
	esac
	[[ $a == q ]] && exit 0
	[[ $a == c && $rc -lt 2 ]] && break
done

while read -r start dur title || [[ -n $start ]]; do
	[[ -z $start || $start == \#* ]] && continue
	khal new -a "$cal" today "$start" "$dur" "$title" </dev/null ||
		die "could not create '$title' (earlier blocks were created)"
done <"$plan"

done_ok=1
vdirsyncer sync || echo "Events saved locally, but sync failed. Run vdirsyncer sync later."
khal list -a "$cal" today 1d
