#!/bin/bash
# CLI, TUI and zsh checks on the fixture workflows in a throwaway repo. origin is a local bare repo that clones
# reach as https://github.com/example/repo.git, and the fake gh is first on PATH, so nothing dispatches.
# Usage: test/run.sh
set -eu  # until the checks start: a failed setup must not run the git commands below in another repo
HERE="$(cd "$(dirname "$0")" && pwd)"
WF="$(cd "$HERE/.." && pwd)/wf-cli"
SCRATCH="$(mktemp -d)"
URL=https://github.com/example/repo.git
export PATH="$HERE/bin:$PATH" FAKE_GH_LOG="$SCRATCH/gh.log" GIT_CONFIG_GLOBAL="$SCRATCH/gitconfig" GIT_CONFIG_NOSYSTEM=1
# --file, not --global: git before 2.32 ignores GIT_CONFIG_GLOBAL and would write to ~/.gitconfig
git config --file "$GIT_CONFIG_GLOBAL" user.name t
git config --file "$GIT_CONFIG_GLOBAL" user.email t@t
git config --file "$GIT_CONFIG_GLOBAL" init.defaultBranch main
git config --file "$GIT_CONFIG_GLOBAL" advice.detachedHead false
git config --file "$GIT_CONFIG_GLOBAL" "url.file://$SCRATCH/origin.git.insteadOf" "$URL"
git config --file "$GIT_CONFIG_GLOBAL" --add "url.file://$SCRATCH/origin.git.insteadOf" git@github.com-work:example/repo.git
add_input() { perl -0pi -e "s/^    inputs:\n/    inputs:\n      $1:\n        type: string\n/m" "$2"; }
zgh() { zsh -f -c 'source "$0"; gh "$@"' "$HERE/../wf-cli.zsh" "$@"; }
# Like Claude Code's Bash tool: a child shell sources a dump of the functions, without the parent's unexported globals.
zsnap() { zsh -f -c 'source "$0"; typeset -f wf-cli gh >"$1"; zsh -f -c "source \"\$0\"; wf-cli \"\$@\"" "$@"' "$HERE/../wf-cli.zsh" "$SCRATCH/snapshot.zsh" "$@"; }
gh_argv() { tr '\0' ' ' <"$FAKE_GH_LOG"; }
mkdir "$SCRATCH/bin"
ln -s "$WF" "$SCRATCH/bin/wf-cli"  # like ~/bin/wf-cli
git init -q "$SCRATCH/src"
cp -R "$HERE/fixture/." "$SCRATCH/src"
git -C "$SCRATCH/src" add -A
git -C "$SCRATCH/src" commit -qm fixture
git clone -q --bare "$SCRATCH/src" "$SCRATCH/origin.git"
git clone -q "$URL" "$SCRATCH/repo"
cd "$SCRATCH/repo"
[[ $(git rev-parse --show-toplevel) -ef . && $(git ls-remote --get-url origin) == "file://$SCRATCH/origin.git" ]]
set +e
fails=0

# [CMD=zgh] check <name> <expected exit> <regex the combined output must match> -- <wf-cli or gh args...>
check() {
  local name=$1 code=$2 pattern=$3; shift 4
  out=$(${CMD:-$WF} "$@" 2>&1 </dev/null); got=$?
  if [[ $got == "$code" ]] && grep -Eq -- "$pattern" <<<"$out"; then echo "ok   $name"
  else echo "FAIL $name (exit $got)"; echo "$out" | sed 's/^/     /'; fails=$((fails + 1)); fi
}
# same <name> <expected> <actual>
same() {
  if [[ $3 == "$2" ]]; then echo "ok   $1"; else echo "FAIL $1: $3"; fails=$((fails + 1)); fi
}

check "ls" 0 "^e2e.yml +Run browser tests$" -- ls
same "ls skips workflow_call and push-only" 7 "$("$WF" ls | wc -l | tr -d ' ')"
check "ls marks deploys, .yaml too" 0 "^deploy-prod.yaml +Deploy production \(needs --yes\)$" -- ls
check "ls marks dumps" 0 "^db-dump.yml +Dump a snapshot \(needs --yes\)$" -- ls
git config wf-cli.confirm 'stale-prs'
check "wf-cli.confirm replaces the default" 0 "^stale-prs.yml +Close stale pull requests \(needs --yes\)$" -- ls
check "wf-cli.confirm, deploy no longer marked" 0 "^deploy-staging.yml +Deploy staging$" -- ls
git config wf-cli.confirm '('
check "bad wf-cli.confirm" 1 "wf-cli.confirm '\(' is not a valid regex" -- ls
git config --unset wf-cli.confirm
check "no args, no TTY: usage" 2 "usage:" --
check "dry run defaults" 0 "^gh workflow run e2e.yml" -- run e2e --dry-run
check "dry run current branch" 0 "--ref main" -- run e2e --dry-run
check "dry run json key" 0 '"path_filter": "src/\*\*"' -- run e2e --dry-run run_options.path_filter='src/**'
check "dry run quoting" 0 "-f run_options='\{" -- run e2e --dry-run
check "dry run skips empty" 0 "^  -f save_timings=false$" -- run e2e --dry-run
check "json number key stays a number" 0 '"retries": 5,' -- run typed params.retries=5 --dry-run
check "json boolean key stays a boolean" 0 '"debug": true,' -- run typed params.debug=true --dry-run
check "json string key stays a string" 0 '"label": "5"' -- run typed params.label=5 --dry-run
check "json NaN isn't JSON, sent as text" 0 '"retries": "NaN"' -- run typed params.retries=NaN --dry-run
check "bad choice" 1 "not one of: unit, browser, all" -- run e2e target=foo --dry-run
check "bad boolean" 1 "must be true or false" -- run e2e save_timings=yes --dry-run
check "unknown input" 1 "unknown input 'nope'" -- run e2e nope=1 --dry-run
check "unknown json key" 1 "unknown key 'labls'" -- run e2e run_options.labls=X --dry-run
check "invalid json" 1 "must stay a JSON object" -- run e2e 'run_options={"a":' --dry-run
check "key on non-json" 1 "runner is not a JSON object" -- run e2e runner.x=1 --dry-run
check "not name=value" 1 "is not name=value" -- run e2e save_timings --dry-run
check "required missing" 1 "version is required" -- run publish --dry-run
check "choice without default" 1 "source='' is not one of" -- run db-dump --dry-run
check "number" 1 "must be a number" -- run db-dump source=dev batch-size=x --dry-run
check "unknown workflow" 1 "Did you mean stale-prs.yml" -- run stale-pr --dry-run
check "workflow_call only" 1 "no dispatchable workflow 'template'" -- show template
check "deploy needs --yes" 1 "deploys or publishes. Re-run with --yes" -- run deploy-staging --ref main
(cd "$SCRATCH" && check "outside a repo" 1 "not in a git repository" -- ls)

: >"$FAKE_GH_LOG"
check "dispatch prints url" 0 "^https://github.com/example/repo/actions/runs/1$" -- run stale-prs --ref main dry-run=true
same "gh argv, --repo is origin" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
git remote set-url origin git@github.com-work:example/repo.git
check "dispatch with an ssh host alias" 0 "actions/runs/" -- run stale-prs --ref main dry-run=true
same "--repo resolves the ssh alias" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
git remote set-url origin "$URL"
url=$("$WF" run e2e --ref main save_timings=true run_options.labels=X 2>/dev/null </dev/null)
same "stdout is only the url" "https://github.com/example/repo/actions/runs/1" "$url"
python3 - "$FAKE_GH_LOG" <<'EOF' && echo "ok   run_options sent as valid JSON" || { echo "FAIL run_options"; fails=$((fails + 1)); }
import json, sys
args = open(sys.argv[1]).read().split("\0")
extra = json.loads(next(a for a in args if a.startswith("run_options=")).partition("=")[2])
assert extra["labels"] == "X" and extra["path_filter"] == "", extra
EOF
check "deploy with --yes" 0 "actions/runs/" -- run deploy-staging --ref main --yes
python3 - "$WF" <<'EOF' && echo "ok   deploy prompt on stderr, stdout stays empty" || { echo "FAIL deploy prompt"; fails=$((fails + 1)); }
import os, pty, subprocess, sys
master, slave = pty.openpty()
os.write(master, b"n\n")
p = subprocess.run([sys.argv[1], "run", "deploy-staging", "--ref", "main"], stdin=slave, capture_output=True, text=True)
assert p.stdout == "" and "Dispatch at main? [y/N]" in p.stderr and "cancelled" in p.stderr, (p.stdout, p.stderr)
EOF
FAKE_GH_MODE=fail check "gh failure" 1 "gh failed: could not create workflow dispatch event" -- run stale-prs --ref main
FAKE_GH_MODE=nourl check "gh without url" 0 "no run URL. Don't re-run" -- run stale-prs --ref main
check "ref missing on origin" 1 "not on origin. Push it first" -- run stale-prs --ref no-such-branch-wf-test
uv run --script -q "$HERE/tui_test.py" || fails=$((fails + 1))
uv run --script -q "$HERE/ci_test.py" || fails=$((fails + 1))
CMD="$HERE/../wf-ci" check "wf-ci piped: one line per run" 0 "^failure +Deploy staging +5m30s +[0-9]+[dhms][0-9a-z]* ago +https://github.com/example/repo/actions/runs/2$" --
CMD="$HERE/../wf-ci" check "wf-ci piped: a running run shows its status" 0 "^in_progress +Run browser tests" --
same "wf-ci piped: branch and -w reach gh" "run list -b next -L 50 --json $(sed -n 's/^FIELDS = "\(.*\)"$/\1/p' "$HERE/../ci_tui.py") -w Deploy staging --repo github.com/example/repo " "$("$HERE/../wf-ci" next -w "Deploy staging" >/dev/null; gh_argv)"
CMD="$HERE/../wf-ci" check "wf-ci --help" 0 "usage: wf-ci \[-h\] \[-w WORKFLOW\] \[--wait RUN \[RUN ...\]\] \[branch\]" -- --help
CMD="$HERE/../wf-ci" check "wf-ci --wait: a finished run, by id and url" 0 "^success +Run browser tests +2m00s .*runs/7$" -- --wait 7 https://github.com/example/repo/actions/runs/7/
same "wf-ci --wait: a duplicate is polled once" 1 "$("$HERE/../wf-ci" --wait 7 https://github.com/example/repo/actions/runs/7 2>&1 </dev/null | wc -l | tr -d ' ')"
CMD="$HERE/../wf-ci" check "wf-ci --wait: an unknown run fails at once" 1 "wf-ci: run 404: could not find any workflow run" -- --wait 404
python3 - "$HERE/../wf-ci" <<'EOF' && echo "ok   wf-ci, terminal stdout but /dev/null stdin: plain output, no TUI" || { echo "FAIL wf-ci with /dev/null stdin"; fails=$((fails + 1)); }
import os, pty, select, signal, subprocess, sys, time
master, slave = pty.openpty()
# Own session, so a hang can be killed as a group: uv's python child would otherwise keep spinning
p = subprocess.Popen([sys.argv[1]], stdin=subprocess.DEVNULL, stdout=slave, stderr=slave, start_new_session=True)
os.close(slave)
out, end = b"", time.time() + 20
while time.time() < end:
    if select.select([master], [], [], 0.1)[0]:
        try:
            chunk = os.read(master, 65536)
        except OSError:  # every writer closed the terminal
            break
        if not chunk:
            break
        out += chunk
if p.poll() is None:
    os.killpg(p.pid, signal.SIGKILL)
assert b"\x1b[" not in out, "the TUI started, and Textual spins at 100% CPU once stdin hits end-of-file"
assert p.returncode == 0 and b"Deploy staging" in out, out
EOF
python3 "$HERE/pty_test.py" "$SCRATCH/prompt.txt" || fails=$((fails + 1))
python3 "$HERE/pty_test.py" "$SCRATCH/prompt.txt" "$SCRATCH/bin/wf-cli" || fails=$((fails + 1))

: >"$FAKE_GH_LOG"
CMD=zgh check "zsh gh runs wf-cli run" 0 "^https://github.com/example/repo/actions/runs/1$" -- workflow run stale-prs.yml --ref main -f dry-run=true
same "zsh gh argv" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
CMD=zgh check "zsh gh validates" 1 "dry-run='maybe' must be true or false" -- workflow run stale-prs.yml --ref main -f dry-run=maybe
CMD=zgh check "zsh gh confirms deploys" 1 "Re-run with --yes" -- workflow run deploy-staging.yml --ref main
CMD=zgh check "zsh gh takes -r and --raw-field" 0 "actions/runs/" -- workflow run stale-prs.yml -r main --raw-field dry-run=true
same "zsh gh -r argv" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
for flags in "--repo other/repo" "-F dry-run=true" "--json"; do
  CMD=zgh check "zsh gh leaves $flags to gh" 0 "" -- workflow run stale-prs.yml $flags
  same "zsh gh $flags argv untouched" "workflow run stale-prs.yml $flags " "$(gh_argv)"
done
CMD=zgh check "zsh gh passes other commands" 0 "" -- pr list
same "zsh gh passthrough" "pr list " "$(gh_argv)"
CMD=zsnap check "zsh functions from a shell snapshot" 0 "stale-prs.yml" -- ls

YML=.github/workflows/stale-prs.yml
add_input wt_only $YML
check "working tree is ignored" 0 "^stale-prs.yml @ origin/main" -- show stale-prs
check "working tree input rejected" 1 "unknown input 'wt_only'" -- run stale-prs wt_only=1 --dry-run
git checkout -q -b feature && git commit -qam "local input"
check "unpushed branch: local read" 0 "^wt_only  string" -- show stale-prs
check "unpushed branch: dry run" 0 "-f wt_only=1" -- run stale-prs wt_only=1 --dry-run
check "unpushed branch: no dispatch" 1 "'feature' is not on origin. Push it first" -- run stale-prs wt_only=1
CMD=zgh check "zsh gh without --ref: origin's default branch, like gh" 0 "actions/runs/" -- workflow run stale-prs.yml -f dry-run=true
same "zsh gh without --ref argv" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
git remote set-head origin -d
CMD=zgh check "zsh gh without --ref or origin/HEAD asks origin" 0 "actions/runs/" -- workflow run stale-prs.yml -f dry-run=true
git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/renamed  # origin/HEAD from clone time, now stale
CMD=zgh check "zsh gh without --ref, stale origin/HEAD: asks origin" 0 "actions/runs/" -- workflow run stale-prs.yml -f dry-run=true
same "zsh gh stale origin/HEAD argv" "workflow run stale-prs.yml --ref main -f dry-run=true --repo github.com/example/repo " "$(gh_argv)"
git remote set-head origin main
uv run --script -q "$HERE/tui_test.py" local-branch || fails=$((fails + 1))
git checkout -q -b weird main
printf 'on: workflow_dispatch\njobs: {}\n' >'.github/workflows/odd $(name).yml'
git add -A && git commit -qm "odd name"
check "dry run quotes the file name" 0 "^gh workflow run 'odd \\\$\(name\)\.yml'" -- run 'odd $(name)' --dry-run
printf 'on: [workflow_dispatch\n' >.github/workflows/bad.yml
printf 'on:\n  workflow_dispatch:\n    inputs:\n      - name: foo\n' >.github/workflows/shape.yml
git add -A && git commit -qm "bad yml"
check "bad yml: warns" 0 "warning: skipping bad.yml, invalid YAML \(line 2\)" -- ls
check "bad shape: warns" 0 "warning: skipping shape.yml, unexpected workflow_dispatch structure" -- ls
same "bad yml: lists the rest" 8 "$("$WF" ls 2>/dev/null | wc -l | tr -d ' ')"
git checkout -q main
git clone -q "$URL" "$SCRATCH/other" && add_input remote_only "$SCRATCH/other/$YML"
git -C "$SCRATCH/other" commit -qam "remote input" && git -C "$SCRATCH/other" push -q origin main
check "stale origin/main: dry run" 1 "unknown input 'remote_only'" -- run stale-prs remote_only=1 --dry-run
check "stale origin/main: run reads origin" 0 "actions/runs/" -- run stale-prs remote_only=1
check "run fetched origin/main" 0 "^remote_only  string" -- show stale-prs
git -C "$SCRATCH/other" checkout -q -b next && git -C "$SCRATCH/other" rm -q "$YML"
python3 "$HERE/next_branch.py" "$SCRATCH/other/.github/workflows/e2e.yml"
git -C "$SCRATCH/other" commit -qam next && git -C "$SCRATCH/other" push -q origin next && git fetch -q origin
uv run --script -q "$HERE/tui_test.py" switch || fails=$((fails + 1))
git commit -q --allow-empty -m local-only
check "unpushed warning" 0 "warning: local main has 1 commit\(s\) not on origin" -- run stale-prs
(cd .github && PATH="$SCRATCH/bin:$PATH" CMD=wf-cli check "symlink on PATH, from a subdirectory" 0 "stale-prs.yml" -- ls)
git checkout -q --detach
check "detached HEAD" 1 "detached HEAD, pass --ref" -- run stale-prs
uv run --script -q "$HERE/tui_test.py" detached || fails=$((fails + 1))

rm -rf "$SCRATCH"
echo "$fails failure(s)"
exit $((fails > 0))
