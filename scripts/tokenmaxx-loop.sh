#!/bin/bash
# tokenmaxx-loop.sh
# Runs the tokenmaxx cycle on a random 30min-1h cadence, measured in WALL-CLOCK time.
# Because the deadline is real-clock based and we poll every 5min, the cycle fires
# within 5min after the mac wakes if the interval elapsed while it was asleep.
# Managed by ~/Library/LaunchAgents/com.dragos.tokenmaxx.plist

# script assumes a Rex session called "claude" is running with a tab called "tokenmaxx"
# if not, you can start it with `rex new claude --window tokenmaxx -c "$TARGET_DIR"`
# make sure to update the dump directory to your own before running the script
SESSION="claude"
TAB="tokenmaxx"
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

# prints a shell-escaped random prompt, safe to type into the Rex tab
random_prompt() {
  local template="${TEMPLATES[RANDOM % ${#TEMPLATES[@]}]}"
  local topic="${TOPICS[RANDOM % ${#TOPICS[@]}]}"
  printf '%q' "$(printf "$template" "$topic")"
}

# --autostart=false: wait for Rex to be started instead of starting its server from here
rex_tab() { rex --autostart=false "$@" -s "$SESSION" -w "$TAB"; }

tab_exists() {
  rex --autostart=false window ls -s "$SESSION" --json 2>/dev/null |
    jq -e --arg tab "$TAB" 'any(.windows[]; .label == $tab)' >/dev/null
}

# types a command into the tab and presses Enter (ctrl+u clears the prompt line first)
run_in_tab() {
  rex_tab send-key ctrl+u
  rex_tab send --submit "$1"
}

run_cycle() {
  # just for manual debugging purposes
  rex_tab send-key ctrl+c ctrl+c ctrl+c
  run_in_tab 'date'

  # 1. start claude
  run_in_tab "claude --model claude-haiku-5-5 --effort low $(random_prompt)"


  # 2. ~1 minute later, interrupt twice
  sleep 60
  rex_tab send-key ctrl+c ctrl+c

  # 3. soon after, clean up the dump
  sleep 5
  run_in_tab "rm -rf $DUMP_DIR"

  # 4. ping codex non-interactively; exits on its own, --ephemeral leaves no session files
  run_in_tab "codex exec --ephemeral --skip-git-repo-check -s read-only -m gpt-6-luna -c model_reasoning_effort=low $(random_prompt)"
}

next=0  # 0 => run immediately on first start
while true; do
  now=$(date +%s)
  # wait for the Rex tab (e.g. at login, before Rex is started) instead of
  # firing into nothing and then sleeping 30min-1h
  if [ "$now" -ge "$next" ] && tab_exists; then
    run_cycle
    # schedule the next run a random 30min (1800s) to 1h (3600s) from now
    next=$(( $(date +%s) + 1800 + RANDOM % 1801 ))
  fi
  sleep 300
done
