# wf-cli

Dispatches a repo's GitHub Actions workflows. `wf-cli` with no arguments opens a TUI. You pick a workflow and a branch, then edit every input in one form next to a live `gh workflow run` preview. ctrl+r puts the command on the zsh prompt, where you can edit it and press Enter. A `gh` wrapper then checks the command and dispatches it. Agents use `wf-cli ls | show | run`.

## Install

```
ln -s ~/Documents/dotfiles/scripts/wf-cli/wf-cli ~/bin/wf-cli
ln -s ~/Documents/dotfiles/scripts/wf-cli/wf-cli ~/.local/bin/wf-cli
ln -s ~/Documents/dotfiles/scripts/wf-cli/wf-ci ~/bin/wf-ci
echo 'source ~/Documents/dotfiles/scripts/wf-cli/wf-cli.zsh' >> ~/.zshrc
```

Needs uv, git, gh and zsh. On first run, uv caches the pinned pyyaml and textual from the `wf-cli` header.

## Use, from any directory in the repo

- `wf-cli` opens the TUI. ↑↓/tab move, enter/space open or toggle, enter or typing on the branch field searches branches, ctrl+r sends the command to the prompt, esc goes back.
- `wf-cli ls`, `wf-cli show <workflow> [--ref b]`, `wf-cli run <workflow> [name=value | name.key=value ...] [--ref b] [--dry-run] [--yes]`. `run` prints only the run URL. `name.key=value` sets one key of a JSON input and keeps its type, so `params.retries=5` sends a number when the default is one.
- In zsh, `gh workflow run <file>.yml ...` goes through `wf-cli run`. That checks the ref is on origin, warns about unpushed commits, validates inputs and asks before deploys. Without `--ref` it uses origin's default branch, as gh does. `command gh` skips all of it, and so do the flags wf-cli doesn't model: `-F/--field`, `-R/--repo` and `--json`.
- `run` passes `--repo` with origin's host/owner/repo, so gh dispatches to the repo whose yml it checked, even in a fork with `gh repo set-default upstream`. An ssh host alias from `~/.ssh/config` is resolved first.

## wf-ci: watch a branch's runs

`wf-ci [branch] [-w workflow]` lists the branch's runs from `gh run list` and polls every 5 seconds. A spinner marks a run in progress, ◌ queued, ✓ success, ✗ failure and ⊘ cancelled, with how long it took and how long ago it started. ↑↓ move, enter opens the run in the browser, tab reaches the branch and workflow filters, where typing searches and enter picks the highlighted match (enter on an untouched filter lists everything, esc restores it), r refreshes now, esc quits. The branch defaults to the current one and the list has origin's branches, the ones checked out most recently first. The workflow filter defaults to all and lists the repo's workflows from `gh workflow list`.

Piped, as from a script or an agent, it prints one line per run and exits: status, workflow, how long it took, how long ago it started, URL.

```
wf-ci my-feature-branch | cat
```

## Deploys

Workflows whose file name (without `.yml`) matches `.*(deploy|publish|release|dump).*` need `--yes`, or a y at the prompt. Set your own regex per repo, or for all repos with `--global`:

```
git config wf-cli.confirm 'deploy-.*|rotate-secrets'
```

## Which yml it reads

- Always the committed yml at a ref (via `git archive`), never the working tree. `ls`, `show`, the TUI and `--dry-run` read `origin/<branch>` as last fetched, or the local branch when origin has no copy. They stay offline, except to ask origin for its default branch when origin/HEAD isn't set. `run` gets the branch's commit from origin, fetches it if missing and validates against it.
- A yml that doesn't parse, or isn't shaped like a workflow, is skipped with a warning.
- The TUI branch list offers only branches on origin: local ones by latest commit, then the rest. Switching branch keeps the values you changed, and untouched ones take the new branch's defaults. On a detached HEAD it opens origin's default branch.

## Files and tests

`wf-cli` is the entry point with the PEP 723 deps. `wf.py` parses, validates and runs the CLI, `wf_tui.py` is the Textual form, and `wf-cli.zsh` adds the prompt prefill and the `gh` wrapper. `wf-ci` opens `ci_tui.py`, the run watcher. `test/run.sh` runs 96 checks on the workflows in `test/fixture`, in a throwaway repo with a fake gh and ssh, so nothing really dispatches.
