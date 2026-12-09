#!/bin/bash
# Applies the Rex app settings that live in macOS preferences and not in
# init.lua: theme, font, cursor and interface options.
#
# To add a setting: change it in Rex Settings, find its key with
# `defaults read com.superlogical.rex`, and add a line here.

set -euo pipefail

DOMAIN="com.superlogical.rex"
THEME_FILE="$(dirname "$0")/themes/Dracula Ghostty.rex.json"

write_setting() { defaults write "$DOMAIN" "$@"; }

# Rex keeps imported themes as one JSON array. Replace this theme in it and
# keep any other imported theme.
stored_themes=$(defaults export "$DOMAIN" - | plutil -extract 'Workspace\.customThemes' raw -o - - 2>/dev/null | base64 -d || echo '[]')
merged_themes=$(jq -c --slurpfile theme "$THEME_FILE" 'map(select(.id != $theme[0].id)) + $theme' <<<"$stored_themes")
write_setting Workspace.customThemes -data "$(printf '%s' "$merged_themes" | xxd -p | tr -d '\n')"
write_setting Workspace.darkThemeID -string "$(jq -r '.id' "$THEME_FILE")"
write_setting Workspace.lightThemeID -string merino-light
write_setting Workspace.appearance -string dark

# Terminal
write_setting Workspace.terminalFontName -string "MesloLGS NF"
write_setting Workspace.terminalFontPointSize -float 19
write_setting Workspace.terminalCursorStyle -string bar
write_setting Workspace.terminalCursorStyleForced -bool true
write_setting Workspace.terminalUseThemePalette -bool false

# Interface
write_setting Workspace.interfaceStyle -string useTheme
write_setting Workspace.appIcon -string shell
write_setting Workspace.tabStyle -string horizontal
write_setting Workspace.tabBarEdge -string top
write_setting Workspace.tabIconTintMode -string off
write_setting Workspace.inactivePaneFadeMode -string both
write_setting Workspace.usesStandardInactiveWindowPaneStyles -bool true
write_setting Workspace.activityGrouping -string priority

# Agents
write_setting rex.agents.names-sessions -bool false

if pgrep -x Rex >/dev/null; then
  echo "Applied. Restart Rex to pick up the new settings."
else
  echo "Applied."
fi
