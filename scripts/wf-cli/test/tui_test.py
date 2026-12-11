# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml==6.0.3", "textual==8.2.8"]
# ///
"""Drives the TUI headless with the keyboard only. Run from the fixture checkout, where origin's default is main."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wf_tui import Form, WfApp, value_of  # noqa: E402


async def e2e() -> None:
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"browser tests", "enter")
        form = app.screen
        assert isinstance(form, Form) and form.workflow.file == "e2e.yml", form
        f = form.fields
        assert app.focused is f["runner"], app.focused
        # An Input selects all on focus, so typing replaces the value.
        await pilot.press(*"big-runner", "down")
        select = f["target"]
        assert app.focused is select and not select.expanded, "down moves focus, doesn't open the select"
        await pilot.press("enter", "up", "enter")  # open, arrows pick "browser" inside the overlay, close
        await pilot.press("down")
        assert app.focused is f["run_options"]["path_filter"], app.focused
        await pilot.press(*"src/gallery/", "down", "down")
        await pilot.press(*"CI NIGHTLY", "down")
        assert app.focused is f["save_timings"], app.focused
        await pilot.press("space", "up", "tab")
        assert app.focused is f["save_timings"], "up and tab move back and forth"
        await pilot.press("ctrl+r")
    command = app.return_value
    assert command, "ctrl+r exits with the command"
    for expected in (
        "gh workflow run e2e.yml \\\n  --ref main \\\n",
        "-f runner=big-runner",
        "-f target=browser",
        "-f save_timings=true",
    ):
        assert expected in command, f"{expected!r} missing:\n{command}"
    extra = json.loads(command.split("run_options='")[1].split("'")[0])
    assert extra["path_filter"] == "src/gallery/" and extra["labels"] == "CI NIGHTLY", extra
    print("ok   tui: keyboard-only edit of runner, choice, json keys, boolean; ctrl+r returns the command")


async def typed_json() -> None:
    """JSON keys keep their types: untouched ones round-trip, an edited number stays a number."""
    for keys, retries in (((), 3), (("7",), 7)):
        app = WfApp()
        async with app.run_test(size=(180, 50)) as pilot:
            await pilot.press(*"typed", "enter", *keys, "ctrl+r")
        params = json.loads(app.return_value.split("params='")[1].split("'")[0])
        assert params == {"retries": retries, "debug": False, "tags": ["a"], "label": "x"}, params
    print("ok   tui: JSON keys keep numbers, booleans and lists, untouched or edited")


async def long_value() -> None:
    """A value wider than its field scrolls, so the cursor stays visible at the end of the text."""
    app = WfApp()
    async with app.run_test(size=(100, 40)) as pilot:
        await pilot.press(*"browser tests", "enter", "down", "down", "down", "down")
        field = app.screen.fields["run_options"]["labels"]
        assert app.focused is field, app.focused
        await pilot.press(*"A_VERY_LONG_FLAG_VALUE_TO_TAG " * 3, "end")
        await pilot.pause()
        row, shown = field.parent.region, field.render_line(0).text
        assert field.region.right <= row.right, f"field {field.region} overflows its row {row}"
        assert shown.rstrip().endswith("VALUE_TO_TAG"), f"the end of the text isn't shown: {shown!r}"
    print("ok   tui: a long value scrolls and keeps the cursor in view")


async def invalid_blocks_exit() -> None:
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"publish", "enter")
        form = app.screen
        await pilot.press("ctrl+r")
        assert "version is required" in str(form.query_one("#status").render()) and app.is_running
        await pilot.press(*"1.2.3", "ctrl+r")
    assert app.return_value and app.return_value.endswith("-f version=1.2.3"), app.return_value
    print("ok   tui: required input blocks ctrl+r until filled")


async def escape_backs_out() -> None:
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"stale", "enter", "escape", "escape")
    assert app.return_value is None
    print("ok   tui: esc backs out without output")


async def local_branch() -> None:
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"stale-prs", "enter")
        assert "wt_only" in app.screen.fields, list(app.screen.fields)
    print(f"ok   tui: an unpushed current branch reads {app.rev}")


async def branch_switch() -> None:
    """origin/next has: runner default large-runner, labels "X", new_flag, no retry_run_id, no browser."""
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"browser tests", "enter")
        form = app.screen
        await pilot.press("down", "enter", "up", "enter")  # target: browser
        await pilot.press("down", *"src/**", *["down"] * 3, "space")  # path_filter, save_timings=true
        await pilot.press(*["up"] * 6)
        branch, options = form.query_one("#branch"), form.query_one("#branches")
        assert app.focused is branch and not options.display, app.focused
        await pilot.press("enter")  # opens the list: local branches by latest commit, then origin's
        listed = [str(o.prompt) for o in options.options]
        assert options.display and options.highlighted == 0, "enter opens the list on the current branch"
        assert "feature" not in listed, "local-only branches can't be dispatched, so they aren't offered"
        assert listed == ["main", "next"], listed
        await pilot.press("escape")
        assert not options.display and branch.value == "main" and app.screen is form, "esc closes the list"
        await pilot.press("enter", "down", "enter")
        await pilot.pause()
        f, status = form.fields, str(form.query_one("#status").render())
        assert app.rev == "origin/next" and "@ origin/next" in str(form.query_one("#title").render())
        assert "new_flag" in f and "retry_run_id" not in f, list(f)
        assert value_of(f["runner"]) == "large-runner", "untouched follows the branch"
        assert value_of(f["save_timings"]) == "true", "changed value is kept"
        keys = {k: i.value for k, i in f["run_options"].items()}
        assert keys["path_filter"] == "src/**" and keys["labels"] == "X", keys
        assert value_of(f["target"]) == "all" and "back to the default" in status, status
        preview = str(form.query_one("#preview").render())
        assert "--ref next" in preview and "-f new_flag=false" in preview, preview
        await pilot.press(*"mai", "escape")
        assert branch.value == "next" and not options.display and app.screen is form, "esc cancels the search"
    print(
        "ok   tui: branch switch adds/removes inputs, keeps changed values, untouched ones follow, bad ones reset"
    )


async def missing_workflow() -> None:
    app = WfApp()
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(
            *"stale-prs", "enter", "up", "enter", *"next", "enter"
        )  # typing after enter replaces
        await pilot.pause()
        form = app.screen
        assert "stale-prs.yml isn't dispatchable on next" in str(form.query_one("#status").render())
        assert (
            app.rev == "origin/main"
            and form.query_one("#branch").value == "main"
            and "dry-run" in form.fields
        )
    print("ok   tui: a branch without the workflow shows an error and stays")


async def detached() -> None:
    app = WfApp()
    assert app.ref == "main" and app.rev == "origin/main", (app.ref, app.rev)
    print("ok   tui: on a detached HEAD it opens origin's default branch")


scenarios = {
    "main": [e2e, typed_json, long_value, invalid_blocks_exit, escape_backs_out],
    "local-branch": [local_branch],
    "switch": [branch_switch, missing_workflow],
    "detached": [detached],
}
for scenario in scenarios[sys.argv[1] if sys.argv[1:] else "main"]:
    asyncio.run(scenario())
