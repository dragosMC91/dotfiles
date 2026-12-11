"""wf-cli: dispatch GitHub Actions workflows. No subcommand opens the TUI."""

import argparse
import difflib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml


class Error(Exception):
    pass


def git(*args: str, check: bool = False) -> str:
    p = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and p.returncode:
        raise Error(f"git {args[0]} failed: {p.stderr.strip()}")
    return p.stdout.strip() if p.returncode == 0 else ""


@cache
def confirm_pattern() -> re.Pattern[str]:
    """Workflows that need --yes, matched against the file name without .yml. Set per repo with git config."""
    pattern = git("config", "--get", "wf-cli.confirm") or r".*(deploy|publish|release|dump).*"
    try:
        return re.compile(pattern)
    except re.error as e:
        raise Error(f"wf-cli.confirm {pattern!r} is not a valid regex: {e}")


@dataclass
class Input:
    name: str
    type: str
    default: str
    options: list[str]
    required: bool
    description: str
    keys: dict | None  # parsed default of a JSON-object string such as run_options


@dataclass
class Workflow:
    file: str
    name: str
    inputs: list[Input]

    @property
    def needs_confirm(self) -> bool:
        return bool(confirm_pattern().fullmatch(Path(self.file).stem))


def to_str(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return "" if value is None else str(value)


def json_object(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def typed(default: object, text: str) -> object:
    """A JSON key's value from text: as is for string keys, else parsed as JSON when it parses (5, true, [...])."""
    if isinstance(default, str):
        return text
    try:
        value = json.loads(text)
        json.dumps(value, allow_nan=False)  # Python reads NaN and Infinity, but they aren't JSON
        return value
    except ValueError:
        return text


def load(file: str, text: str) -> Workflow | None:
    if "workflow_dispatch" not in text:
        return None
    doc = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    if not isinstance(doc, dict):
        return None
    on = doc.get(True, doc.get("on")) or []  # YAML 1.1 reads the `on` key as True
    if isinstance(on, str):
        on = [on]
    if "workflow_dispatch" not in on:
        return None
    spec = on["workflow_dispatch"] if isinstance(on, dict) else None
    inputs = []
    for name, i in ((spec or {}).get("inputs") or {}).items():
        kind = i.get("type", "string")
        default = to_str(i.get("default", False if kind == "boolean" else None))
        keys = json_object(default) if kind == "string" else None
        if keys is not None:
            default = json.dumps(keys, indent=2)
        options = [to_str(o) for o in i.get("options", [])]
        description = (i.get("description") or "").strip()
        inputs.append(Input(name, kind, default, options, bool(i.get("required")), description, keys))
    return Workflow(file, doc.get("name", file), inputs)


def workflows(rev: str) -> dict[str, Workflow]:
    """Dispatchable workflows as committed at rev, which is what GitHub runs."""
    # Run from the top: in a subdirectory, git archive keeps only that subdirectory's paths.
    top = git("rev-parse", "--show-toplevel")
    p = subprocess.run(["git", "-C", top, "archive", f"{rev}:.github/workflows"], capture_output=True)
    if p.returncode:
        raise Error(f"can't read .github/workflows at {rev}: {p.stderr.decode().strip()}")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        files = {  # GitHub only runs files at the top of .github/workflows
            m.name: tar.extractfile(m).read().decode()
            for m in tar
            if m.isfile() and "/" not in m.name and m.name.endswith((".yml", ".yaml"))
        }
    found = {}
    for file, text in sorted(files.items()):  # one broken file mustn't hide the others
        try:
            if w := load(file, text):
                found[file] = w
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None)
            where = f" (line {mark.line + 1})" if mark else ""
            print(f"wf-cli: warning: skipping {file}, invalid YAML{where}", file=sys.stderr)
        except (AttributeError, TypeError):  # valid YAML, but not a workflow GitHub accepts, e.g. inputs as a list
            print(f"wf-cli: warning: skipping {file}, unexpected workflow_dispatch structure", file=sys.stderr)
    return found


def local_rev(ref: str) -> str:
    """Where to read ref's workflows offline: origin's copy as last fetched, else the tag or local branch."""
    for rev in (f"origin/{ref}", f"refs/tags/{ref}", f"refs/heads/{ref}"):
        if git("rev-parse", "-q", "--verify", f"{rev}^{{commit}}"):
            return rev
    raise Error(f"unknown ref '{ref}'. Check the name or git fetch")


def find(name: str, rev: str) -> Workflow:
    found = workflows(rev)
    name = Path(name).name  # accept .github/workflows/x.yml
    for file in (name, f"{name}.yml", f"{name}.yaml"):
        if file in found:
            return found[file]
    close = difflib.get_close_matches(name, list(found), n=3, cutoff=0.5)
    hint = f" Did you mean {', '.join(close)}?" if close else ""
    raise Error(f"no dispatchable workflow '{name}' at {rev}.{hint} List them with: wf-cli ls")


def describe(workflow: Workflow, rev: str) -> str:
    confirm = " (needs --yes)" if workflow.needs_confirm else ""
    lines = [f"{workflow.file} @ {rev}: {workflow.name}{confirm}"]
    for i in workflow.inputs:
        kind = (
            f"json, set keys as {i.name}.<key>=value"
            if i.keys is not None
            else i.type + (f" [{'|'.join(i.options)}]" if i.options else "")
        )
        default = f" = {i.default}" if i.default and i.keys is None else ""
        lines.append(f"{i.name}  {kind}{' required' if i.required else ''}{default}")
        if i.description:
            lines.append(f"  {i.description.splitlines()[0][:110]}")
        lines += [f"  .{k} = {json.dumps(v)}" for k, v in (i.keys or {}).items()]
    return "\n".join(lines if workflow.inputs else [*lines, "(no inputs)"])


def apply(workflow: Workflow, overrides: list[str]) -> dict[str, str]:
    """Defaults with name=value and name.key=value (one key of a JSON input) overrides applied."""
    inputs = {i.name: i for i in workflow.inputs}
    values = {i.name: i.default for i in workflow.inputs}
    for override in overrides:
        path, sep, value = override.partition("=")
        name, _, key = path.partition(".")
        if not sep:
            raise Error(f"'{override}' is not name=value")
        if name not in inputs:
            raise Error(f"unknown input '{name}'. Inputs: {', '.join(inputs) or 'none'}")
        if not key:
            values[name] = value
            continue
        obj = json_object(values[name])
        if inputs[name].keys is None or obj is None:
            raise Error(f"{name} is not a JSON object, set it whole with {name}=...")
        if key not in obj:
            raise Error(
                f"unknown key '{key}' in {name}. Keys: {', '.join(obj)}. Set {name}='{{...}}' for others"
            )
        obj[key] = typed(obj[key], value)
        values[name] = json.dumps(obj, indent=2)
    return values


def problem(i: Input, v: str) -> str | None:
    if i.type == "choice" and v not in i.options:
        return f"{i.name}={v!r} is not one of: {', '.join(i.options)}"
    if i.type == "boolean" and v not in ("true", "false"):
        return f"{i.name}={v!r} must be true or false"
    if i.type == "number" and v and not re.fullmatch(r"-?\d+(\.\d+)?", v):
        return f"{i.name}={v!r} must be a number"
    if i.keys is not None and json_object(v) is None:
        return f"{i.name} must stay a JSON object, got: {v[:80]}"
    if i.required and not v:
        return f"{i.name} is required"
    return None


def validate(workflow: Workflow, values: dict[str, str]) -> None:
    for i in workflow.inputs:
        if error := problem(i, values[i.name]):
            raise Error(error)


def sent(workflow: Workflow, values: dict[str, str]) -> dict[str, str]:
    # Empty values with an empty default are left out, as the GitHub UI does.
    return {i.name: values[i.name] for i in workflow.inputs if values[i.name] or i.default}


def gh_argv(file: str, ref: str, values: dict[str, str]) -> list[str]:
    flags = [arg for k, v in values.items() for arg in ("-f", f"{k}={v}")]
    return ["gh", "workflow", "run", file, "--ref", ref, *flags]


def gh_pretty(file: str, ref: str, values: dict[str, str]) -> str:
    # Quote everything that comes from the yml: the TUI puts this on the zsh prompt.
    parts = [
        f"gh workflow run {shlex.quote(file)}",
        f"--ref {shlex.quote(ref)}",
        *(f"-f {shlex.quote(k)}={shlex.quote(v)}" for k, v in values.items()),
    ]
    return " \\\n  ".join(parts)


def origin_repo() -> list[str]:
    """gh's --repo for origin, so gh dispatches to the repo the inputs were checked against. Empty for local paths."""
    url = git("config", "--get", "remote.origin.url")
    # https://host/owner/repo.git, ssh://git@host:22/owner/repo or git@host:owner/repo
    host, path = r"([\w-]+(?:\.[\w-]+)+)(?::\d+)?", r"([\w.-]+/[\w.-]+?)(?:\.git)?/?"
    m = re.fullmatch(rf"(?:[a-z+]+://)?(?:[^@/]+@)?{host}[:/]{path}", url)
    if not m:
        return []
    hostname = m[1]
    if not url.startswith(("http://", "https://")):  # an ssh host can be a ~/.ssh/config alias, as gh knows
        try:
            lines = subprocess.run(["ssh", "-G", hostname], capture_output=True, text=True).stdout.splitlines()
            hostname = next((ln.split()[1] for ln in lines if ln.startswith("hostname ")), hostname)
        except OSError:
            pass
    return ["--repo", f"{hostname}/{m[2]}"]


def current_branch() -> str:
    if branch := git("branch", "--show-current"):
        return branch
    raise Error("detached HEAD, pass --ref")


def default_branch(online: bool = False) -> str:
    """origin's default branch, which gh dispatches to without --ref.

    git sets origin/HEAD only at clone time, so online, for a real run, it asks origin first."""
    head = git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD").removeprefix("origin/")
    if head and not online:
        return head
    if m := re.search(r"^ref: refs/heads/(\S+)\tHEAD$", git("ls-remote", "--symref", "origin", "HEAD"), re.M):
        return m[1]
    if head:
        return head
    raise Error("can't tell origin's default branch. Pass --ref, or run: git remote set-head origin --auto")


def origin_commit(ref: str) -> str:
    """origin's current commit for ref, fetched when missing locally. Raises when origin lacks ref."""
    remote = git("ls-remote", "origin", f"refs/heads/{ref}", f"refs/tags/{ref}", check=True).split()
    if not remote:
        raise Error(f"'{ref}' is not on origin. Push it first: git push -u origin {ref}")
    if not git("cat-file", "-t", remote[0]):
        git("fetch", "-q", "origin", ref, check=True)
    return remote[0]


def dispatch(argv: list[str]) -> str | None:
    p = subprocess.run(argv, capture_output=True, text=True)
    if p.returncode:
        raise Error(f"gh failed: {(p.stderr or p.stdout).strip()}")
    # gh prints only the run URL when stdout is not a TTY (cli/cli pkg/cmd/workflow/run/run.go, v2.102).
    url = re.search(r"https://\S+/actions/runs/\d+", p.stdout)
    return url and url.group()


def cmd_run(args: argparse.Namespace) -> None:
    ref = args.ref or (default_branch(online=not args.dry_run) if args.gh else current_branch())
    commit = local_rev(ref) if args.dry_run else origin_commit(ref)
    workflow = find(args.workflow, commit)
    values = apply(workflow, args.overrides + args.fields)
    validate(workflow, values)
    values = sent(workflow, values)
    if args.dry_run:
        return print(gh_pretty(workflow.file, ref, values))
    if workflow.needs_confirm and not args.yes:
        if not sys.stdin.isatty():
            raise Error(f"{workflow.file} deploys or publishes. Re-run with --yes once the user confirmed.")
        # On stderr, so the prompt shows when stdout is captured, as in url=$(wf-cli run ...)
        print(f"{workflow.file} deploys or publishes. Dispatch at {ref}? [y/N] ", end="", file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() != "y":
            raise Error("cancelled")
    local = git("rev-parse", "-q", "--verify", f"refs/heads/{ref}")
    if local and (ahead := git("rev-list", "--count", f"{commit}..{local}")) != "0":
        print(
            f"wf-cli: warning: local {ref} has {ahead} commit(s) not on origin, the run won't include them.",
            file=sys.stderr,
        )
    if url := dispatch([*gh_argv(workflow.file, ref, values), *origin_repo()]):
        print(url)
    else:
        print(
            f"wf-cli: dispatched, but gh printed no run URL. Don't re-run, see: gh run list -w {workflow.file}",
            file=sys.stderr,
        )


def main() -> None:
    ref = argparse.ArgumentParser(add_help=False)
    ref.add_argument("--ref", "-r", help="branch or tag (default: current branch)")
    parser = argparse.ArgumentParser(prog="wf-cli", description=__doc__)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("ls", help="list dispatchable workflows", parents=[ref])
    sub.add_parser("show", help="describe a workflow's inputs", parents=[ref]).add_argument("workflow")
    run = sub.add_parser("run", help="dispatch a workflow, print the run URL", parents=[ref])
    run.add_argument("workflow")
    run.add_argument(
        "overrides",
        nargs="*",
        metavar="name=value",
        help="override an input; name.key=value sets one key of a JSON input",
    )
    run.add_argument(
        "-f", "--raw-field", dest="fields", action="append", default=[], help="name=value, as gh takes it"
    )
    run.add_argument("--dry-run", action="store_true", help="print the gh command, don't dispatch")
    run.add_argument("--yes", action="store_true", help="confirm a deploy or publish workflow")
    # From the zsh gh wrapper: without --ref, use origin's default branch like gh does.
    run.add_argument("--gh", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if not git("rev-parse", "--git-dir"):
            raise Error("not in a git repository")
        confirm_pattern()  # a bad wf-cli.confirm fails here, not inside the TUI
        if args.cmd == "ls":
            found = workflows(local_rev(args.ref or current_branch())).values()
            width = max((len(w.file) for w in found), default=0)
            for w in found:
                print(f"{w.file:<{width}}  {w.name}{' (needs --yes)' if w.needs_confirm else ''}")
        elif args.cmd == "show":
            rev = local_rev(args.ref or current_branch())
            print(describe(find(args.workflow, rev), rev))
        elif args.cmd == "run":
            cmd_run(args)
        elif sys.stdin.isatty() and sys.stderr.isatty():
            from wf_tui import WfApp

            app = WfApp()
            stdout = os.dup(1)
            os.dup2(
                2, 1
            )  # Textual draws on stderr but sizes the screen from stdout, which $(wf-cli) captures
            command = app.run()
            os.dup2(stdout, 1)
            if command:
                print(command)
        else:
            parser.print_help(sys.stderr)
            sys.exit(2)
    except Error as e:
        sys.exit(f"wf-cli: {e}")
