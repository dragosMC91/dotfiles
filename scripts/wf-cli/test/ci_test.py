# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml==6.0.3", "textual==8.2.8"]
# ///
"""Drives wf-ci headless with a fake gh. Run from any git checkout."""

import asyncio
import contextlib
import io
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from textual.widgets import Input, OptionList

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ci_tui

T0 = datetime(2026, 10, 18, 8, 0, tzinfo=UTC)


def run(i: int, workflow: str, status: str, conclusion: str = "", minutes_ago: int = 10) -> dict:
    created = (T0 - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")
    return {
        "databaseId": i,
        "workflowName": workflow,
        "displayTitle": f"title {i}",
        "status": status,
        "conclusion": conclusion,
        "event": "workflow_dispatch",
        "createdAt": created,
        "startedAt": "0001-01-01T00:00:00Z" if status == "queued" else created,
        "updatedAt": T0.isoformat().replace("+00:00", "Z"),
        "url": f"https://github.com/example/repo/actions/runs/{i}",
    }


RUNS = [
    run(1, "Lint and format", "in_progress"),
    run(2, "Build images", "completed", "success"),
    run(3, "Publish docs", "completed", "failure"),
    run(4, "Deploy", "queued"),
]
extra: list[dict] = []  # newer runs the test adds on top
calls: list[tuple[str, ...]] = []
opened: list[str] = []


def fake_gh(*args: str) -> list[dict]:
    calls.append(args)
    if args[0] == "workflow":
        return [{"name": "Lint and format"}, {"name": "Build images"}, {"name": "[ci] Oops"}]
    return [*extra, *RUNS]


ci_tui.gh_json = fake_gh
ci_tui.webbrowser.open = opened.append
ci_tui.now = lambda: T0
ci_tui.POLL_SECONDS = 3600


async def main() -> None:
    app = ci_tui.CiApp("feature")
    async with app.run_test(size=(120, 30)) as pilot:
        await pilot.pause(0.5)
        runs = app.query_one("#runs", OptionList)
        assert app.focused is runs and runs.highlighted == 0, (app.focused, runs.highlighted)
        assert app.query_one("#branch").region.width > 20 < app.query_one("#workflow").region.width, (
            "filters off-screen"
        )
        assert calls[1][:4] == ("run", "list", "-b", "feature") and "-w" not in calls[1], calls
        lines = [str(runs.get_option_at_index(i).prompt) for i in range(runs.option_count)]
        assert lines[0][0] in ci_tui.SPINNER and "Lint and format" in lines[0] and "10m00s" in lines[0], lines[0]
        assert lines[1].startswith("✓ Build images") and "dispatch" in lines[1], lines[1]
        assert lines[2].startswith("✗ Publish") and lines[3].startswith("◌ Deploy"), lines[2:]
        assert runs.virtual_size.height == runs.option_count, (runs.virtual_size, "a row wrapped")
        await pilot.pause(0.35)
        assert str(runs.get_option_at_index(0).prompt)[0] != lines[0][0], "the spinner animates"
        assert str(runs.get_option_at_index(1).prompt) == lines[1], "completed rows stay put"
        assert "4 runs, 2 running" in str(app.query_one("#status").render()), app.query_one("#status").render()
        print("ok   ci: icons for running, success, failure and queued; the spinner animates; rows fit the width")

        await pilot.press("down", "down", "enter")
        assert opened == ["https://github.com/example/repo/actions/runs/3"], opened
        print("ok   ci: enter opens the highlighted run in the browser")

        workflow = app.query_one("#workflow", ci_tui.Picker)
        assert workflow.options == ["all", "Build images", "Lint and format", "[ci] Oops"], workflow.options
        await pilot.click("#workflow Input")
        assert workflow.query_one(Input).selected_text == "all", "a click selects the whole text"
        await pilot.press(*"buil")
        matches = workflow.query_one(OptionList)
        assert workflow.open and matches.option_count == 1, (workflow.open, matches.option_count)
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert workflow.value == "Build images" and not workflow.open, (workflow.value, workflow.open)
        assert ("-w", "Build images") in zip(calls[-1], calls[-1][1:]), calls[-1]
        print("ok   ci: a click selects the text, typing searches the workflows, enter picks the match, gh gets -w")

        extra.append(run(5, "Lint and format", "in_progress", minutes_ago=0))
        await pilot.press("enter")  # enter on the closed field lists everything, highlighting the current value
        assert matches.option_count == 4 and matches.highlighted == 1, (matches.option_count, matches.highlighted)
        assert str(matches.get_option_at_index(3).prompt) == "[ci] Oops", "a name with brackets isn't read as markup"
        await pilot.press("down", "enter")
        await pilot.pause(0.3)
        assert workflow.value == "Lint and format" and ("-w", "Lint and format") in zip(calls[-1], calls[-1][1:])
        assert runs.option_count == 5 and runs.highlighted == 0, (runs.option_count, runs.highlighted)
        await pilot.press(*"zzz")
        assert workflow.open and matches.option_count == 0
        await pilot.press("escape")
        assert not workflow.open and workflow.query_one(Input).value == "Lint and format", "esc restores the value"
        await pilot.press("escape")
        assert app.focused is runs, "esc on a closed filter goes back to the runs"
        print("ok   ci: arrows pick from the full list, esc restores the value then leaves the filter")

        await pilot.press("down", "down")
        assert app.focused is runs and runs.highlighted == 2, (app.focused, runs.highlighted)
        extra.insert(0, run(6, "Lint and format", "queued", minutes_ago=0))
        await pilot.press("r")
        await pilot.pause(0.3)
        assert runs.option_count == 6 and runs.highlighted == 3, (runs.option_count, runs.highlighted)
        print("ok   ci: r refreshes, a new run on top keeps the highlight on the same run")

        await pilot.resize_terminal(80, 30)
        await pilot.pause(0.3)
        assert runs.virtual_size.height == runs.option_count, "rows are laid out again for the narrower terminal"
        extra.extend(run(10 + i, "Build images", "completed", "success") for i in range(40))
        await pilot.press("r")
        await pilot.pause(0.5)
        assert runs.option_count > 30 and runs.virtual_size.height == runs.option_count, (
            "rows fit next to the scrollbar"
        )
        print("ok   ci: rows are re-laid out after a resize and when the scrollbar appears")

        app.workflow, app.branch = "Build images", "feature"
        calls.clear()
        assert ci_tui.fetch("feature", "Build images", []) and ("-w", "Build images") in zip(calls[0], calls[0][1:])
        print("ok   ci: fetch, the piped mode's call, sends the branch and workflow")

        await pilot.press("escape")
    assert app.return_code == 0 or app.return_code is None, app.return_code



def wait_test() -> None:
    """Run 1 finishes on the second poll. Run 2 hits a gh error on the second poll and finishes on the third."""
    polls = {1: ["in_progress", "completed"], 2: ["in_progress", "error", "completed"]}

    def gh(*args: str) -> dict:
        i = int(args[2])
        status = polls[i].pop(0)
        if status == "error":
            raise ci_tui.wf.Error("HTTP 502")
        return run(i, f"wf {i}", status, "success" if status == "completed" else "")

    ci_tui.gh_json, ci_tui.WAIT_SECONDS = gh, 0
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
        ci_tui.wait([1, 2], [])
    lines = out.getvalue().splitlines()
    assert [line.split()[:3] for line in lines] == [["success", "wf", "1"], ["success", "wf", "2"]], lines
    assert "run 2: HTTP 502, retrying" in err.getvalue(), err.getvalue()
    print("ok   ci: --wait prints each run once it finishes and retries a gh error mid-wait")

asyncio.run(main())
wait_test()
