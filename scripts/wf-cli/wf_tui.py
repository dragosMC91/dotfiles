"""TUI for wf-cli: pick a workflow, edit its inputs in one form, ctrl+r prints the gh command and exits."""

import json

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.events import DescendantFocus
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import Checkbox, Input, Label, OptionList, Select, Static
from textual.widgets.option_list import Option

import wf


class FormSelect(Select[str], inherit_bindings=False):
    """A Select that leaves up/down to the form, so arrows move between fields."""

    BINDINGS = [Binding("enter,space", "show_overlay", show=False)]


Field = Input | FormSelect | Checkbox


def field_for(i: wf.Input, value: str) -> Field:
    if i.type == "choice":
        return FormSelect(
            [(o, o) for o in i.options],
            value=value or Select.NULL,
            allow_blank=not i.default,
            compact=True,
        )
    if i.type == "boolean":
        return Checkbox(value, value=value == "true", compact=True)
    return Input(value, compact=True)


def value_of(field: Field) -> str:
    if isinstance(field, Checkbox):
        return "true" if field.value else "false"
    if isinstance(field, Select):
        return field.selection or ""
    return field.value


def row(label: str, field: Field, description: str) -> Horizontal:
    field.tooltip = description or None  # also shown in the help line while the field has focus
    return Horizontal(Label(label), field)


def carry(old: wf.Workflow, values: dict[str, str], new: wf.Workflow) -> tuple[dict[str, str], list[str]]:
    """new's defaults, except where the user changed old's default (per key for JSON) and new accepts it."""
    before = {i.name: i for i in old.inputs}
    result, notes = {}, []
    for i in new.inputs:
        value, prev = i.default, before.get(i.name)
        if prev and prev.keys is not None and i.keys is not None:
            mine = json.loads(values[i.name])
            changed = {k: v for k, v in mine.items() if v != prev.keys.get(k)}
            value = json.dumps({k: changed.get(k, v) for k, v in i.keys.items()}, indent=2)
        elif prev and values[i.name] != prev.default:
            value = values[i.name]
        if value != i.default and (error := wf.problem(i, value)):
            notes.append(f"{error}, so it's back to the default.")
            value = i.default
        result[i.name] = value
    return result, notes


def branches() -> list[str]:
    """origin's branches as last fetched, the ones checked out locally first by latest commit. No network."""
    local = wf.git("for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", "refs/heads").split()
    remote = wf.git("for-each-ref", "--format=%(refname:lstrip=3)", "refs/remotes/origin").split()
    on_origin = set(remote) - {"HEAD"}
    return list(dict.fromkeys([b for b in local + remote if b in on_origin]))


class Picker(Screen):
    BINDINGS = [
        Binding("down", "cursor_down", show=False),
        Binding("up", "cursor_up", show=False),
        Binding("escape", "app.quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        yield Input(placeholder="Filter workflows")
        yield OptionList()
        yield Static("type to filter   ↑↓ move   enter open   esc quit", classes="keys")

    def on_screen_resume(self) -> None:  # the form may have switched branch
        self.show(self.query_one(Input).value)

    @on(Input.Changed)
    def filter(self, event: Input.Changed) -> None:
        self.show(event.value)

    def show(self, query: str) -> None:
        words = query.lower().split()
        options = self.query_one(OptionList)
        options.clear_options()
        options.add_options(
            Option(
                Text.assemble(
                    w.file, (f"  {w.name}", "dim"), ("  deploys" if w.needs_confirm else "", "red")
                ),
                id=w.file,
            )
            for w in self.app.workflows.values()
            if all(word in f"{w.file} {w.name}".lower() for word in words)
        )
        options.highlighted = 0 if options.option_count else None

    def action_cursor_down(self) -> None:
        self.query_one(OptionList).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one(OptionList).action_cursor_up()

    @on(Input.Submitted)
    @on(OptionList.OptionSelected)
    def pick(self) -> None:
        options = self.query_one(OptionList)
        if options.highlighted is not None:
            self.app.push_screen(
                Form(self.app.workflows[options.get_option_at_index(options.highlighted).id])
            )


class Form(Screen):
    AUTO_FOCUS = "#fields *"
    BINDINGS = [
        Binding("up", "move(-1)", show=False),
        Binding("down", "move(1)", show=False),
        Binding("ctrl+r", "finish", priority=True, show=False),
        Binding("escape", "back", show=False),
    ]

    def __init__(self, workflow: wf.Workflow) -> None:
        super().__init__()
        self.workflow = workflow
        self.fields: dict[str, Field | dict[str, Input]] = {}
        self.note = ""  # what the last branch switch reset

    def compose(self) -> ComposeResult:
        yield Static(self.heading(), id="title")
        with Horizontal(id="main"):
            with Vertical(id="form"):
                yield row(
                    "branch",
                    Input(self.app.ref, id="branch", compact=True),
                    "Type to search local, then origin branches. Enter switches, esc cancels",
                )
                branches = OptionList(id="branches", compact=True)
                branches.can_focus = False
                yield branches
                with Vertical(id="fields"):
                    yield from self.rows({i.name: i.default for i in self.workflow.inputs})
            yield Static(id="preview")
        yield Static(id="help")
        yield Static(id="status")
        keys = (
            "↑↓/tab move   enter/space open or toggle   type a branch to search   ctrl+r to prompt   esc back"
        )
        yield Static(keys, classes="keys")

    def heading(self) -> Text:
        return Text.assemble((self.workflow.file, "bold"), f" @ {self.app.rev}  {self.workflow.name}")

    def rows(self, values: dict[str, str]) -> list[Widget]:
        self.fields, rows = {}, []
        for i in self.workflow.inputs:
            if i.keys is None:
                self.fields[i.name] = field_for(i, values[i.name])
                rows.append(row(i.name, self.fields[i.name], i.description))
                continue
            rows.append(Label(i.name))
            self.fields[i.name] = keys = {  # non-string values as JSON text, read back by wf.typed
                k: Input(v if isinstance(v, str) else json.dumps(v), compact=True)
                for k, v in json.loads(values[i.name]).items()
            }
            rows += [row(f"  .{k}", field, f"{i.name}.{k}. {i.description}") for k, field in keys.items()]
        return rows

    def values(self) -> dict[str, str]:
        inputs = {i.name: i for i in self.workflow.inputs}
        return {
            name: (
                json.dumps(
                    {k: wf.typed(inputs[name].keys.get(k, ""), f.value) for k, f in field.items()}, indent=2
                )
                if isinstance(field, dict)
                else value_of(field)
            )
            for name, field in self.fields.items()
        }

    def say(self, message: str, style: str = "") -> None:
        self.query_one("#status", Static).update(Text(message, style))

    def on_descendant_focus(self, event: DescendantFocus) -> None:
        self.query_one("#help", Static).update(Text(str(event.widget.tooltip or ""), "dim"))

    def on_mount(self) -> None:
        self.update_preview()

    @on(Input.Changed, "#fields Input")
    @on(Select.Changed)
    @on(Checkbox.Changed)
    def update_preview(self) -> None:
        values = self.values()
        command = wf.gh_pretty(self.workflow.file, self.app.ref, wf.sent(self.workflow, values))
        self.query_one("#preview", Static).update(Text(command))
        try:
            wf.validate(self.workflow, values)
            self.say(self.note, "yellow")
        except wf.Error as e:
            self.say(str(e), "red")

    @on(Checkbox.Changed)
    def label_checkbox(self, event: Checkbox.Changed) -> None:
        event.checkbox.label = value_of(event.checkbox)

    def action_move(self, step: int) -> None:
        branches = self.query_one("#branches", OptionList)
        if branches.display:
            branches.action_cursor_down() if step > 0 else branches.action_cursor_up()
        elif step > 0:
            self.focus_next()
        else:
            self.focus_previous()

    def action_back(self) -> None:
        if self.query_one("#branches").display:
            self.close_branches()
        else:
            self.app.pop_screen()

    def list_branches(self, query: str) -> list[str]:
        words = query.lower().split()
        matches = [b for b in self.app.branches if all(w in b.lower() for w in words)][:10]
        branches = self.query_one("#branches", OptionList)
        branches.clear_options()
        branches.add_options(matches)
        branches.highlighted = 0 if matches else None
        return matches

    @on(Input.Changed, "#branch")
    def search_branches(self, event: Input.Changed) -> None:
        self.list_branches(event.value)
        self.query_one("#branches").display = event.value != self.app.ref

    @on(Input.Blurred, "#branch")
    def close_branches(self) -> None:
        self.query_one("#branch", Input).value = self.app.ref
        self.query_one("#branches").display = False

    @on(Input.Submitted, "#branch")
    @on(OptionList.OptionSelected, "#branches")
    async def pick_branch(self) -> None:
        branch, branches = self.query_one("#branch", Input), self.query_one("#branches", OptionList)
        if not branches.display:  # enter on the closed field lists recent branches, typing replaces the name
            matches = self.list_branches("")
            if self.app.ref in matches:
                branches.highlighted = matches.index(self.app.ref)
            branches.display = True
            branch.action_select_all()
        elif branches.highlighted is not None:
            await self.switch(str(branches.get_option_at_index(branches.highlighted).prompt))

    async def switch(self, ref: str) -> None:
        """Reload the workflow from ref, keeping the values the user changed."""
        try:
            rev = wf.local_rev(ref)
            found = wf.workflows(rev)
            if self.workflow.file not in found:
                raise wf.Error(f"{self.workflow.file} isn't dispatchable on {ref}, staying on {self.app.ref}")
        except wf.Error as e:
            self.close_branches()
            return self.say(str(e), "red")
        values, notes = carry(self.workflow, self.values(), found[self.workflow.file])
        self.app.ref, self.app.rev, self.app.workflows = ref, rev, found
        self.workflow = found[self.workflow.file]
        self.close_branches()
        self.query_one("#title", Static).update(self.heading())
        fields = self.query_one("#fields")
        await fields.remove_children()
        await fields.mount_all(self.rows(values))
        self.note = " ".join(notes)
        self.update_preview()

    def action_finish(self) -> None:
        values = self.values()
        try:
            wf.validate(self.workflow, values)
        except wf.Error as e:
            return self.say(str(e), "red")
        self.app.exit(wf.gh_pretty(self.workflow.file, self.app.ref, wf.sent(self.workflow, values)))


class WfApp(App[str]):
    CSS = """
    #main { height: 1fr; }
    #form { width: 1fr; overflow-y: auto; }
    #form Horizontal { height: 1; }
    #form Label { width: 31; }
    #form Input, #form Select { width: 1fr; }  /* the rest of the row, not 100% of it next to the label */
    #fields { height: auto; }
    #branches { display: none; max-height: 10; margin-left: 31; }
    #preview { width: 1fr; padding: 0 1; border-left: solid $primary; }
    #title, #help, #status, .keys { padding: 0 1; }
    .keys { dock: bottom; background: $panel; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.ref = wf.git("branch", "--show-current") or wf.default_branch()
        self.rev = wf.local_rev(self.ref)
        self.workflows = wf.workflows(self.rev)
        self.branches = branches()

    def get_default_screen(self) -> Screen:
        return Picker()
