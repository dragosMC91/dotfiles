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
```

`ctrl+b r` reloads it. `rex config check` reports errors in it.

| Keys | Action | What it does |
| --- | --- | --- |
| `ctrl+b g` | `lazygit` | Opens lazygit in a new tab, in the focused pane's directory. Same as `prefix g` in tmux. Needs `lazygit` installed. |
| `ctrl+q` | `quote_clipboard` | Pastes the clipboard into the pane as a Markdown quote, `> ` on every line, starting on a new line. Copy the text with `cmd+c` first. |
| `ctrl+b a` | `autogen_workspace` | Goes to the `autogen` session. Creates it first if it doesn't exist, and adds back any of its tabs that were closed. See [Sessions](#sessions). |
| none | `tokenmaxx` | Shows the terminal that `scripts/tokenmaxx-loop.sh` runs its pings in, in a split beside the focused pane. Run it again to hide the terminal. Closing the pane ends the terminal, and the next run starts a new one. Works only in the `maple` session, which holds it. Run it with `rex do tokenmaxx`. |

All four actions are also in the command palette (`shift+cmd+p`).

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

## No Rex equivalent

- `adjust-cursor-thickness`, `adjust-cursor-height`
- `cursor-click-to-move`
- `middle-click-action = ignore`
- `window-width`, `window-height`
