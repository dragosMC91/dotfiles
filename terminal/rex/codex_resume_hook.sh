#!/bin/bash
# Codex SessionStart hook. Tells Rex which command resumes this Codex session,
# so Rex can restart it when it restores the pane. Uses the Program Resume
# Protocol: https://www.superlogical.com/rex/docs/build/program-resume

set -euo pipefail

# Rex sets the token in every pane. Without it there is nothing to report to.
[ -n "${OSC7577_TOKEN:-}" ] || exit 0

session_id=$(jq -r '.session_id')
codex_pid=$PPID

encode() { printf '%s' "$1" | base64; }

report="pid=$codex_pid:time=$(date +%s):argv=$(encode codex),$(encode resume),$(encode "$session_id")"
signature=$(printf '%s:%s' "$report" "$OSC7577_TOKEN" | shasum -a 256 | cut -d' ' -f1)
# Codex runs hooks without a terminal and adds their stdout to the model's
# context, so write to the terminal Codex itself runs in.
printf '\033]7577;%s:mac=%s\033\\' "$report" "$signature" > "/dev/$(ps -o tty= -p "$codex_pid" | tr -d ' ')"
