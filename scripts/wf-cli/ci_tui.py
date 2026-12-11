"""wf-ci: live status of a branch's GitHub Actions runs, polled from `gh run list`. Enter opens a run in the browser.

Without a terminal (stdin or stdout not a TTY), it prints one line per run and exits, for scripts and agents.
--wait polls the given runs instead, prints each one as it finishes and exits once all have finished."""

import argparse
import json
import re
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.events import MouseUp
from textual.message import Message
from textual.widgets import Input, Label, OptionList, Static
from textual.widgets.option_list import Option
from textual.worker import NoActiveWorker, Worker, get_current_worker

import wf
import wf_tui

ALL = "all"
FIELDS = "databaseId,workflowName,displayTitle,status,conclusion,event,createdAt,startedAt,updatedAt,url"
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
CONCLUSIONS = {  # of a completed run: glyph, style
    "success": ("✓", "green"),
    "failure": ("✗", "red"),
    "timed_out": ("✗", "red"),
    "startup_failure": ("✗", "red"),
    "cancelled": ("⊘", "dim"),
    "skipped": ("−", "dim"),
    "action_required": ("!", "yellow"),
}
POLL_SECONDS = 5
WAIT_SECONDS = 60
EVENT_WIDTH, TOOK_WIDTH, AGE_WIDTH = 14, 8, 6


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Run:
    id: int
    workflow: str
    title: str
    status: str  # queued, waiting, pending, requested, in_progress or completed
    conclusion: str
    event: str
    started: datetime
    updated: datetime
    url: str

    @classmethod
    def parse(cls, r: dict) -> "Run":
        started = datetime.fromisoformat(r.get("startedAt") or r["createdAt"])
        if started.year < 2000:  # gh prints a zero time for runs that haven't started
            started = datetime.fromisoformat(r["createdAt"])
        return cls(
            r["databaseId"],
            r["workflowName"],
            r["displayTitle"],
            r["status"],
            r["conclusion"],
            r["event"].removeprefix("workflow_"),
            started,
            datetime.fromisoformat(r["updatedAt"]),
            r["url"],
        )

    @property
    def done(self) -> bool:
        return self.status == "completed"

    @property
    def took(self) -> timedelta:
        return (self.updated if self.done else now()) - self.started

    def icon(self, frame: int) -> tuple[str, str]:
        if self.done:
            return CONCLUSIONS.get(self.conclusion, ("·", "dim"))
        if self.status == "in_progress":
            return SPINNER[frame % len(SPINNER)], "yellow"
        return "◌", "dim"  # queued or waiting


def short(delta: timedelta) -> str:
    s = max(int(delta.total_seconds()), 0)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60:02d}s"
    if s < 86400:
        return f"{s // 3600}h{s % 3600 // 60:02d}m"
    return f"{s // 86400}d{s % 86400 // 3600}h"


def branches() -> list[str]:
    """Branches on origin: the ones checked out most recently first, then local ones by latest commit, then the rest."""
    known = wf_tui.branches()
    log = wf.git("reflog", "--format=%gs", "-n", "300")
    checkouts = re.findall(r"^checkout: moving from \S+ to (\S+)$", log, re.M)
    return list(dict.fromkeys([b for b in checkouts if b in known] + known))


def gh_json(*args: str) -> Any:
    """Runs gh. From a thread worker, kills gh once the worker is cancelled, so a filter change or quit doesn't wait."""
    try:
        worker = get_current_worker()
    except NoActiveWorker:
        worker = None
    try:
        with subprocess.Popen(["gh", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
            while True:
                try:
                    out, err = p.communicate(timeout=0.1 if worker else None)
                    break
                except subprocess.TimeoutExpired:
                    if worker.is_cancelled:
                        p.kill()
                        raise wf.Error("cancelled") from None
    except OSError as e:
        raise wf.Error(f"can't run gh: {e}")
    if p.returncode:
        raise wf.Error(err.strip() or f"gh exited {p.returncode}")
    return json.loads(out)


def fetch(branch: str, workflow: str, repo: list[str]) -> list[Run]:
    args = ["run", "list", "-b", branch, "-L", "50", "--json", FIELDS]
    if workflow != ALL:
        args += ["-w", workflow]
    return [Run.parse(r) for r in gh_json(*args, *repo)]


def plain_line(r: Run, width: int) -> str:
    return f"{r.conclusion if r.done else r.status:<12}{r.workflow:<{width}}  {short(r.took):>8}  {short(now() - r.started):>6} ago  {r.url}"


def plain(runs: list[Run]) -> str:
    width = max((len(r.workflow) for r in runs), default=8)
    header = f"{'status':<12}{'workflow':<{width}}  {'took':>8}  {'started':>10}  url"
    return "\n".join([header] + [plain_line(r, width) for r in runs])


def run_id(arg: str) -> int:
    """A run id, or its url as wf-cli run prints it."""
    return int(arg.rstrip("/").rsplit("/", 1)[-1])


def wait(ids: list[int], repo: list[str]) -> None:
    pending, first = list(dict.fromkeys(ids)), True
    while pending:
        for i in list(pending):
            try:
                run = Run.parse(gh_json("run", "view", str(i), "--json", FIELDS, *repo))
            except wf.Error as e:
                if first:  # a wrong id fails now instead of polling for hours
                    raise wf.Error(f"run {i}: {e}")
                print(f"wf-ci: run {i}: {e}, retrying", file=sys.stderr)
                continue
            if run.done:
                pending.remove(i)
                print(plain_line(run, len(run.workflow)), flush=True)
        first = False
        if pending:
            time.sleep(WAIT_SECONDS)


class SearchInput(Input):
    """A click selects the whole text, as tab does, so typing replaces it. Dragging still selects a range."""

    async def _on_mouse_up(self, event: MouseUp) -> None:
        if self._selecting and self.selection.is_empty:
            self.action_select_all()
        await super()._on_mouse_up(event)


class Picker(Vertical):
    """An editable filter: type to search the options, enter picks the highlighted match, esc restores the value."""

    BINDINGS = [
        Binding("down", "move(1)", show=False),
        Binding("up", "move(-1)", show=False),
        Binding("escape", "close", show=False),
    ]

    class Picked(Message):
        def __init__(self, picker: "Picker", value: str) -> None:
            super().__init__()
            self.picker = picker
            self.value = value

        @property
        def control(self) -> "Picker":
            return self.picker

    def __init__(self, options: list[str], value: str, id: str) -> None:
        super().__init__(id=id)
        self.options = options
        self.value = value

    def compose(self) -> ComposeResult:
        yield SearchInput(self.value, compact=True)
        options = OptionList(compact=True)
        options.can_focus = False
        options.display = False
        yield options

    @property
    def open(self) -> bool:
        return self.query_one(OptionList).display

    def show(self, query: str) -> None:
        words = query.lower().split()
        matches = [o for o in self.options if all(w in o.lower() for w in words)][:10]
        options = self.query_one(OptionList)
        options.clear_options()
        options.add_options(Text(m) for m in matches)  # Text, so "[ci] build" isn't read as markup
        options.highlighted = (
            matches.index(self.value) if not words and self.value in matches else (0 if matches else None)
        )
        options.display = True

    def close(self) -> None:
        self.query_one(Input).value = self.value
        self.query_one(OptionList).display = False

    @on(Input.Changed)
    def search(self, event: Input.Changed) -> None:
        if event.value != self.value:
            self.show(event.value)

    @on(Input.Blurred)
    def blur(self) -> None:
        self.close()

    @on(Input.Submitted)
    @on(OptionList.OptionSelected)
    def pick(self) -> None:
        options = self.query_one(OptionList)
        if not options.display:  # enter on the closed field lists everything, typing then replaces the name
            self.show("")
            self.query_one(Input).action_select_all()
        elif options.highlighted is not None:
            self.value = str(options.get_option_at_index(options.highlighted).prompt)
            self.close()
            self.post_message(self.Picked(self, self.value))

    def action_move(self, step: int) -> None:
        options = self.query_one(OptionList)
        if not options.display:
            self.show(self.query_one(Input).value)
        elif step > 0:
            options.action_cursor_down()
        else:
            options.action_cursor_up()

    def action_close(self) -> None:
        if self.open:
            self.close()
        else:
            self.app.query_one("#runs").focus()


class CiApp(App[None]):
    CSS = """
    #filters { height: auto; padding: 0 1; }
    #repo { width: auto; height: 1; padding: 0 2 0 0; }
    #filters Label { padding: 0 1; }
    Picker { width: 1fr; height: auto; }
    Picker OptionList { max-height: 10; }
    #header { padding: 0 1; color: $text-muted; }
    #runs { height: 1fr; }
    #status, .keys { padding: 0 1; }
    .keys { dock: bottom; background: $panel; }
    """
    BINDINGS = [Binding("escape", "quit", show=False), Binding("r", "refresh", show=False)]

    def __init__(self, branch: str, workflow: str = ALL) -> None:
        super().__init__()
        self.repo = wf.origin_repo()  # ["--repo", "host/owner/repo"], or [] for a local origin
        self.branch = branch
        self.branches = list(dict.fromkeys([branch, *branches()]))
        self.workflow = workflow
        self.runs: list[Run] = []
        self.frame = 0
        self.fetched: datetime | None = None
        self.error = ""
        self.polling: Worker | None = None
        self.row_width = 0  # what the rows were last laid out for

    def compose(self) -> ComposeResult:
        with Horizontal(id="filters"):
            yield Static(Text(self.repo[1].split("/", 1)[-1] if self.repo else "", "bold"), id="repo")
            yield Label("branch")
            yield Picker(self.branches, self.branch, id="branch")
            yield Label("workflow")
            yield Picker([ALL, *([self.workflow] if self.workflow != ALL else [])], self.workflow, id="workflow")
        yield Static(id="header")
        yield OptionList(id="runs", compact=True)
        yield Static(id="status")
        yield Static(
            "↑↓ move   enter open in browser   tab filters, type to search   r refresh   esc quit", classes="keys"
        )

    def on_mount(self) -> None:
        self.query_one("#runs").focus()
        self.action_refresh()
        self.set_interval(POLL_SECONDS, self.poll_if_idle)
        self.set_interval(0.1, self.tick)

    def action_refresh(self) -> None:
        self.load_workflows()
        self.polling = self.poll()

    def poll_if_idle(self) -> None:  # a slow gh keeps running instead of being restarted every interval
        if self.polling is None or self.polling.is_finished:
            self.polling = self.poll()

    @work(thread=True, exclusive=True, group="workflows")
    def load_workflows(self) -> None:
        try:
            found = gh_json("workflow", "list", "--json", "name", "--limit", "200", *self.repo)
        except wf.Error as e:
            return self.fail(e)
        self.query_one("#workflow", Picker).options = [ALL, *sorted({w["name"] for w in found})]

    @work(thread=True, exclusive=True, group="runs")
    def poll(self) -> None:
        branch, workflow = self.branch, self.workflow
        try:
            runs = fetch(branch, workflow, self.repo)
        except wf.Error as e:
            return self.fail(e)
        if not get_current_worker().is_cancelled:  # gh may finish right after a cancel
            self.call_from_thread(self.show_fetched, branch, workflow, runs)

    def fail(self, error: wf.Error) -> None:  # from a worker thread
        if get_current_worker().is_cancelled:
            return
        self.error = str(error)
        self.call_from_thread(self.show_status)

    def show_fetched(self, branch: str, workflow: str, runs: list[Run]) -> None:
        if (branch, workflow) != (self.branch, self.workflow):  # the filters changed while gh ran
            return
        self.runs, self.error, self.fetched = runs, "", now()
        self.show_runs()

    @on(Picker.Picked)
    def filter(self, event: Picker.Picked) -> None:
        if event.picker.id == "branch":
            self.branch = event.value
        else:
            self.workflow = event.value
        self.runs, self.fetched = [], None
        self.show_runs()
        self.polling = self.poll()

    @on(OptionList.OptionSelected, "#runs")
    def open_run(self, event: OptionList.OptionSelected) -> None:
        webbrowser.open(next(r.url for r in self.runs if str(r.id) == event.option.id))

    def tick(self) -> None:
        self.frame += 1
        options = self.query_one("#runs", OptionList)
        if options.scrollable_content_region.width != self.row_width:  # resized, or a scrollbar appeared
            return self.show_runs()
        for run in self.runs:
            if not run.done:
                options.replace_option_prompt(str(run.id), self.row(run))
        if self.frame % 10 == 0:
            self.show_status()

    def show_runs(self) -> None:
        options = self.query_one("#runs", OptionList)
        self.row_width = options.scrollable_content_region.width
        keep = options.highlighted_option.id if options.highlighted is not None else None
        ids = [str(r.id) for r in self.runs]
        options.clear_options()
        options.add_options(Option(self.row(r), id=i) for r, i in zip(self.runs, ids))
        options.highlighted = ids.index(keep) if keep in ids else (0 if ids else None)
        self.query_one("#header", Static).update(self.line(" ", "workflow", "title", "event", "took", "age"))
        self.show_status()

    def show_status(self) -> None:
        if self.error:
            text = Text(f"gh: {self.error}", "red")
        elif self.fetched is None:
            text = Text("loading…", "dim")
        else:
            running = sum(not r.done for r in self.runs)
            text = Text(f"{len(self.runs)} runs, {running} running   updated {short(now() - self.fetched)} ago", "dim")
        self.query_one("#status", Static).update(text)

    def line(self, icon: str | tuple[str, str], workflow: str, title: str, event: str, took: str, age: str) -> Text:
        wf_width = min(max((len(r.workflow) for r in self.runs), default=8), 40)
        title_text = Text(title, "dim")
        title_width = self.row_width - 2 - wf_width - 2 - 2 - EVENT_WIDTH - TOOK_WIDTH - 2 - AGE_WIDTH
        title_text.truncate(max(title_width, 0), overflow="ellipsis", pad=True)
        return Text.assemble(
            icon,
            " ",
            f"{workflow[:wf_width]:<{wf_width}}",
            "  ",
            title_text,
            "  ",
            (f"{event[:EVENT_WIDTH]:<{EVENT_WIDTH}}", "dim"),
            f"{took:>{TOOK_WIDTH}}",
            "  ",
            (f"{age:>{AGE_WIDTH}}", "dim"),
        )

    def row(self, run: Run) -> Text:
        return self.line(
            run.icon(self.frame), run.workflow, run.title, run.event, short(run.took), short(now() - run.started)
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="wf-ci", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("branch", nargs="?", help="branch to watch (default: the current one)")
    parser.add_argument("-w", "--workflow", default=ALL, help="only this workflow, by name (default: all)")
    parser.add_argument(
        "--wait", nargs="+", type=run_id, metavar="RUN", help="run ids or urls to wait for, ignores branch and -w"
    )
    args = parser.parse_args()
    try:
        if not wf.git("rev-parse", "--git-dir"):
            raise wf.Error("not in a git repository")
        if args.wait:
            return wait(args.wait, wf.origin_repo())
        branch = args.branch or wf.git("branch", "--show-current") or wf.default_branch()
        # Keep both checks. Agents run us with stdin on /dev/null, and Textual's input thread never stops on
        # end-of-file: it loops at 100% CPU until killed. Two such orphans ran for 31 hours before this check.
        if sys.stdin.isatty() and sys.stdout.isatty():
            CiApp(branch, args.workflow).run()
        else:
            print(plain(fetch(branch, args.workflow, wf.origin_repo())))
    except wf.Error as e:
        sys.exit(f"wf-ci: {e}")
