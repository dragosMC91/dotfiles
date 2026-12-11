# Rex

Matches the Ghostty setup in `../ghostty/config`. Rex's Ghostty migration only
copies keybinds into `~/.config/rex/init.lua`. Theme and font are app settings,
stored in macOS preferences under `com.superlogical.rex`.

## App settings

`apply_rex_settings.sh` writes them with `defaults write`. It needs `jq`.
Restart Rex afterwards.

```sh
~/Documents/dotfiles/terminal/rex/apply_rex_settings.sh
```

The two sections below list the same settings for setting them by hand. The
script skips Blink speed, Improve text contrast, Display P3 and the selection
colors. They are at Rex's defaults, so Rex stores no key for them.

The script reads the theme from `themes/Dracula Ghostty.rex.json`, which is
Rex's stored copy of the imported theme. After changing `themes/Dracula Ghostty`,
import it again by hand and regenerate the JSON from this directory:

```sh
defaults export com.superlogical.rex - \
  | plutil -extract 'Workspace\.customThemes' raw -o - - | base64 -d \
  | jq -cS '.[] | select(.name == "Dracula Ghostty")' \
  > "themes/Dracula Ghostty.rex.json"
```

## Theme

1. **Settings › Themes › Import Theme**: pick `themes/Dracula Ghostty`.
   It's Dracula with Ghostty's overrides: text `#deffff`, cursor `#50fa7b`.
2. **Settings › Themes › Dark Mode**:
   - **Dark theme**: the imported theme.
   - **Use extended theme palette**: optional. Turn it on to use the theme's
     colors 16–255.

## Terminal settings

| Where (Settings › Terminal) | Setting | Value | Why |
| --- | --- | --- | --- |
| Typography | Terminal font | MesloLGS NF | `font-family` |
| Typography | Font size | 19 | `font-size` |
| Cursor | Cursor style | Bar | `cursor-style = bar` |
| Cursor | Blink speed | Normal | `cursor-style-blink = true` |
| Colors | Force theme palette for text | Off | Ghostty doesn't remap program colors |
| Colors | Improve text contrast | Off | Ghostty doesn't adjust contrast by default |
| Colors | Use Display P3 color space | Off | Ghostty uses sRGB by default |
| Selection | Foreground / Background | Theme | Uses the theme's selection colors (`#ffffff` on `#44475a`) |

## Keys and actions

`init.lua` is the Rex config. It holds the keybinds migrated from tmux, Herdr
and Ghostty, plus four custom actions. On a new machine:

```sh
mkdir -p ~/.config/rex
ln -s ~/Documents/dotfiles/terminal/rex/init.lua ~/.config/rex/init.lua
ln -s ~/Documents/dotfiles/terminal/rex/rexdiff.lua ~/.config/rex/rexdiff.lua
```

`init.lua` ends with `require("rexdiff")`, so link `rexdiff.lua` even before
[rexdiff](#rexdiff) is installed. Until then `shift+cmd+r` reports that
`rexdiff_toggle` is missing.

`ctrl+b r` reloads it. `rex config check` reports errors in it.

| Keys | Action | What it does |
| --- | --- | --- |
| `ctrl+b g` | `lazygit` | Opens lazygit in a new tab, in the focused pane's directory. Same as `prefix g` in tmux. Needs `lazygit` installed. |
| `ctrl+q` | `quote_clipboard` | Pastes the clipboard into the pane as a Markdown quote, `> ` on every line, starting on a new line. Copy the text with `cmd+c` first. |
| `ctrl+b a` | `autogen_workspace` | Goes to the `autogen` session. Creates it first if it doesn't exist, and adds back any of its tabs that were closed. See [Sessions](#sessions). |
| none | `tokenmaxx` | Shows the terminal that `scripts/tokenmaxx-loop.sh` runs its pings in, in a split beside the focused pane. Run it again to hide the terminal. Closing the pane ends the terminal, and the next run starts a new one. Works only in the `maple` session, which holds it. Run it with `rex do tokenmaxx`. |
| `shift+cmd+r` | `rexdiff_toggle` | Opens rexdiff beside the focused agent pane, or closes it. See [rexdiff](#rexdiff). |

All five actions are also in the command palette (`shift+cmd+p`).

- `ctrl+b` starts a key sequence, so it no longer reaches programs. Press it
  twice to send one. `ctrl+q` doesn't reach programs either.
- `quote_clipboard` pastes one line at a time. Claude Code masks a paste of
  more than 3 lines or 800 characters as `[Pasted text #1 +7 lines]`. For a
  normal paste, paste the same text again to expand it.
- Rex has no way for a script to read the selection, so `quote_clipboard`
  reads the clipboard. Asking the app to copy first needs **Settings › General
  › Remote Control** on, and still gave an empty clipboard.

## Terminal type

Rex has its own terminfo entry, `xterm-rex`. Terminals get `xterm-256color`
until this runs. Run it once per account, on every machine where a Rex server
starts shells:

```sh
rex terminfo setup
```

It installs the entry in `~/.terminfo`, writes an ssh guard to
`~/.config/rex/ssh_config` and adds an `Include` for the guard at the top of
`~/.ssh/config`. A host without the entry can't run vim, tmux or htop under
`TERM=xterm-rex`, so the guard sends `xterm-256color` to every ssh host not
recorded as having it. `rex terminfo status` reports what a new terminal gets
and why. `rex terminfo remove` takes the guard out again.

To use `xterm-rex` on an ssh host, run `rex terminfo host install HOST`. That
copies the entry there and records the host. A `SetEnv TERM=xterm-256color`
under `Host *` in `~/.ssh/config` still downgrades recorded hosts, so remove
it first.

## Sessions

The `autogen_workspace` action in `init.lua` is the Rex version of
`tmux/scripts/start_tmux.sh`: the same session, tabs, working directory and
setup commands. If the session already exists, the action adds back any of its
tabs that were closed and goes to it. The one in this repo is a generic
example, edit it for your own sessions.

`rex do autogen_workspace` runs it from a shell. That creates the session, but
going to it needs **Settings › General › Remote Control** on.

## Codex resume

When Rex restores a session, it restarts Claude Code in the same conversation.
Codex comes back as a plain shell, because nothing tells Rex its session ID.
`codex_resume_hook.sh` is a Codex `SessionStart` hook that reports
`codex resume <session id>` to Rex. It needs `jq`. Register it:

```sh
jq --arg command "$HOME/Documents/dotfiles/terminal/rex/codex_resume_hook.sh" \
  '.hooks.SessionStart += [{hooks: [{type: "command", command: $command, timeout: 5}]}]' \
  ~/.codex/hooks.json > /tmp/hooks.json && cat /tmp/hooks.json > ~/.codex/hooks.json
```

Codex skips a new hook until you trust it: run `/hooks` in Codex.

Codex runs the hook at the first prompt, not at launch. A Codex that got no
prompt since it started, or since Rex resumed it, comes back as a shell.

To check, send Codex a prompt and run this from another pane with the Codex
pane's ID:

```sh
rex block call -b BLOCK program_resume_records
```

## rexdiff

[rexdiff](https://github.com/rednafi/rexdiff) shows an agent's changes in a
pane beside it and pastes review comments into the agent's input.
`shift+cmd+r` opens and closes it. `?` inside it lists its keys.

I build it from source at a commit I reviewed, and it never updates itself.
Don't install it with brew. The cask ships a prebuilt binary and strips the
quarantine flag.

The reviewed commit is `bc5640bf5a369a37a494cc35bd70ca43982f675b` (`v0.5.3`
plus a dependency bump), reviewed on 2026-12-11.

### Set up

Needs Go at the version in rexdiff's `go.mod` or newer, and `git`. Link
`rexdiff.lua` first, as in [Keys and actions](#keys-and-actions).

```sh
git clone git@github.com:rednafi/rexdiff.git ~/Documents/rexdiff
cd ~/Documents/rexdiff
export GOTOOLCHAIN=local
git checkout --detach bc5640bf5a369a37a494cc35bd70ca43982f675b &&
  go mod download && go mod verify &&
  CGO_ENABLED=0 GOPROXY=off \
    go build -trimpath -buildvcs=false -o ~/.local/bin/rexdiff ./cmd/rexdiff &&
  ~/.local/bin/rexdiff install
```

- `GOTOOLCHAIN=local` stops Go from downloading another toolchain. If a
  command asks for a newer Go, update Go by hand.
- `go mod download` checks each module against `go.sum`. `go mod verify`
  checks that the cached copies have not changed since.
- `GOPROXY=off` makes the build fail if it would fetch anything else.
- `-buildvcs=false` leaves the binary without a version. A binary without a
  version skips the GitHub release check and the `U` self-update.
  `rexdiff -version` prints `(devel)`.

`rexdiff install` writes `~/.config/rex/rexdiff_toggle.lua` and reloads the
Rex config. That file holds the binary's absolute path, so it isn't in this
repo. The command keeps the linked `rexdiff.lua` and the `require("rexdiff")`
line that `init.lua` already has.

### Settings

`rexdiff.lua` holds the settings. Run `rex config reload` after a change.

rexdiff has no setting for the size of its split. `rexdiff_toggle.lua` opens
the split, and rexdiff overwrites that file. So `rexdiff.lua` wraps
`rex.session.new_split` and resizes the split when its pane is labelled
`rexdiff`. The ratio is the share the agent's pane keeps, so `0.25` gives
rexdiff 75%.

The wrapper resizes 0.3 seconds after the split opens. The Rex app sets a new
split to half and half when it first draws it, whatever ratio the split was
made with. If the split stays at half, raise that delay.

### Update

`NEW` is the tag or commit to move to.

```sh
cd ~/Documents/rexdiff
git fetch --tags
git log --oneline HEAD..NEW
git diff HEAD..NEW -- . ':!*_test.go' ':!test' ':!.asset'
```

Read the diff before building. Start with the paths that run programs, write
files or use the network: `cmd/rexdiff/`, `update/`, `rex/`, `vcs/`,
`internal/proc/`, `internal/clipboard/`, `tui/editor.go`, `tui/resume.go`.
Read every new dependency in `go.mod`.

```sh
export GOTOOLCHAIN=local
git checkout --detach NEW &&
  go mod download && go mod verify &&
  CGO_ENABLED=0 GOPROXY=off \
    go build -trimpath -buildvcs=false -o ~/.local/bin/rexdiff ./cmd/rexdiff
```

Then update the reviewed commit and its date at the top of this section, and
the checkout line in [Set up](#set-up).

There is no need to run `rexdiff install` again. At its next start rexdiff
rewrites `rexdiff_toggle.lua` if its Lua changed. If the split is back to
about half, first raise the delay in `rexdiff.lua`. If that doesn't help, the
new `cmd/rexdiff/rexdiff_toggle.lua` no longer labels its pane `rexdiff` or no
longer calls `rex.session.new_split`, and the wrapper needs the same change.

For known vulnerabilities in the dependencies:

```sh
go run golang.org/x/vuln/cmd/govulncheck@latest ./...
```

### Known gaps at the reviewed commit

- Rendered Markdown can pass some terminal escape sequences through. Keep
  `markdown_view` at `source`, don't press `m` on a `.md` file you don't
  trust, and stay off the PR tab (`3`) on repos where strangers can comment.
- rexdiff runs `git add -A` against a private index. That stores untracked,
  non-ignored files as loose objects in `.git/objects` and keeps two refs
  under `refs/worktree/rexdiff/`. A normal push sends neither.

### Remove

```sh
rexdiff uninstall && rm ~/.local/bin/rexdiff
```

`rexdiff uninstall` deletes the `rexdiff.lua` link and `rexdiff_toggle.lua`.
It also deletes the `require("rexdiff")` line from `init.lua`, which is a
change to this repo.

## No Rex equivalent

- `adjust-cursor-thickness`, `adjust-cursor-height`
- `cursor-click-to-move`
- `middle-click-action = ignore`
- `window-width`, `window-height`
