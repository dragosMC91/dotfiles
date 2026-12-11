# Source from ~/.zshrc. `wf-cli` opens the TUI and puts its gh command on your prompt.
# The functions call `command wf-cli` (symlinked into ~/.local/bin), not a variable: Claude Code's
# Bash tool restores functions and PATH from a snapshot but not exported variables.

wf-cli() {
  if (( $# )); then
    command wf-cli "$@"
    return
  fi
  local cmd
  cmd=$(command wf-cli "$@") && print -rz -- $cmd
}

# Routes `gh workflow run <file>` through `wf-cli run`, so a prefilled, edited or recalled command gets
# the input, ref and deploy checks before the real gh dispatches it. `command gh` skips them, and so do
# the flags wf-cli doesn't model: -F/--field, -R/--repo and --json.
gh() {
  if [[ $1 == workflow && $2 == run && $3 == *.y(a|)ml ]] && (( ! ${argv[(I)(-F|--field|-R|--repo|--json)*]} )) \
    && git rev-parse --git-dir &>/dev/null; then
    wf-cli run --gh "${@:3}"
  else
    command gh "$@"
  fi
}
