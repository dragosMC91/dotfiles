#!/bin/bash
# tokenmaxx-loop.sh
# Runs the tokenmaxx cycle on a random 30min-1h cadence, measured in WALL-CLOCK time.
# Because the deadline is real-clock based and we poll every 5min, the cycle fires
# within 5min after the mac wakes if the interval elapsed while it was asleep.
# Managed by ~/Library/LaunchAgents/com.dragos.tokenmaxx.plist

# The pings run in a Rex terminal labelled "tokenmaxx" that sits in no tab. It lives in
# the "maple" session, and the script creates it once that session exists.
# `rex do tokenmaxx` from a pane in that session shows it in a split, or hides it again.
# make sure to update the two directories to your own before running the script
SESSION="maple"
LABEL="tokenmaxx"
TERMINAL_DIR="$HOME/claude-dump"
DUMP_DIR="~/.claude/projects/-Users-dragoscampean-claude-dump/"

# prompts are built as random template + random topic; keep them short-answer and
# tool-free so the pings stay cheap (%s in a template is replaced by the topic)
TEMPLATES=(
  "Share one surprising fact about %s."
  "Explain %s in a single sentence."
  "Write a haiku about %s."
  "What is a common misconception about %s? One sentence."
  "Give a one-line tip for someone curious about %s."
  "Describe %s to a five year old in one sentence."
  "Name three words you associate with %s."
  "Write a one-sentence story involving %s."
  "Rate %s from 1 to 10. Reply with the number only."
  "Give %s a one-word nickname."
  "In five words or fewer, why does %s matter?"
  "Which color best matches %s? One word."
  "Name one emoji that fits %s. Reply with the emoji only."
)
TOPICS=(
  "octopuses" "sourdough bread" "Roman aqueducts" "TCP handshakes" "Jupiter's moons"
  "bonsai trees" "the Fibonacci sequence" "jazz improvisation" "coral reefs" "chess openings"
  "volcanoes" "honeybees" "the printing press" "black holes" "espresso"
  "the Danube" "origami" "lighthouses" "glaciers" "mechanical watches"
  "the Carpathians" "hash tables" "tardigrades" "medieval castles" "solar eclipses"
  "vinyl records" "migrating birds" "the Rubik's cube" "fermentation" "northern lights"
  "sea otters" "the Silk Road" "bicycles" "thunderstorms" "the Eiffel Tower"
  "mushrooms" "Morse code" "penguins" "the Moon landing" "compound interest"
)

# prints a shell-escaped random prompt, safe to type into the Rex terminal
random_prompt() {
  local template="${TEMPLATES[RANDOM % ${#TEMPLATES[@]}]}"
  local topic="${TOPICS[RANDOM % ${#TOPICS[@]}]}"
  printf '%q' "$(printf "$template" "$topic")"
}

# --autostart=false: wait for Rex to be started instead of starting its server from here
rex_session() { rex --autostart=false api call -s "$SESSION" "$@"; }
rex_terminal() { rex --autostart=false "$@" -b "$BLOCK"; }

# prints the terminal's block ID, creating the terminal if the session has none;
# fails while the session doesn't exist
find_or_create_terminal() {
  local blocks
  blocks=$(rex_session session.list_blocks '{}' 2>/dev/null) || return
  jq -er --arg label "$LABEL" 'first(.blocks[] | select(.label == $label) | .block_id)' <<<"$blocks" && return
  rex_session session.new_block "$(jq -nc --arg label "$LABEL" --arg cwd "$TERMINAL_DIR" \
    '{flavor: "com.superlogical.terminal.shell", label: $label, options: {cwd: $cwd}}')" |
    jq -er '.block_id' || return
  # a ctrl+c that lands while the new shell reads its startup files cuts them short
  sleep 5
}

# types a command into the terminal and presses Enter (ctrl+u clears the prompt line first)
run_in_terminal() {
  rex_terminal send-key ctrl+u
  rex_terminal send --submit "$1"
}

run_cycle() {
  # just for manual debugging purposes
  rex_terminal send-key ctrl+c ctrl+c ctrl+c
  run_in_terminal 'date'

  # 1. start claude
  run_in_terminal "claude --model claude-haiku-5-5 --effort low $(random_prompt)"


  # 2. ~1 minute later, interrupt twice
  sleep 60
  rex_terminal send-key ctrl+c ctrl+c

  # 3. soon after, clean up the dump
  sleep 5
  run_in_terminal "rm -rf $DUMP_DIR"

  # 4. ping codex non-interactively; exits on its own, --ephemeral leaves no session files
  run_in_terminal "codex exec --ephemeral --skip-git-repo-check -s read-only -m gpt-6-luna -c model_reasoning_effort=low $(random_prompt)"
}

next=0  # 0 => run immediately on first start
while true; do
  now=$(date +%s)
  # wait for the Rex session (e.g. at login, before Rex is started) instead of
  # firing into nothing and then sleeping 30min-1h
  if [ "$now" -ge "$next" ] && BLOCK=$(find_or_create_terminal); then
    run_cycle
    # schedule the next run a random 30min (1800s) to 1h (3600s) from now
    next=$(( $(date +%s) + 1800 + RANDOM % 1801 ))
  fi
  sleep 300
done
