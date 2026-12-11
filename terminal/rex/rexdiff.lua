-- "rexdiff install" wrote this file. To remove it, run "rexdiff uninstall".
--
-- These are your settings of rexdiff. For help, see the user guide:
-- https://github.com/rednafi/rexdiff/blob/master/.doc/user.md#12-change-the-settings
-- To change a setting, edit it, then run "rex config reload".
-- rexdiff does not change this file. The action is in rexdiff_toggle.lua.
local settings = {
  -- key = "shift+cmd+r", -- the key of the toggle, or false for none
  -- placement = "split", -- split, zoomed, tab, or overlay
  -- direction = "right", -- of the split: right or down
  -- layout = "unified", -- or split
}

-- rexdiff overwrites rexdiff_toggle.lua, so the split is sized here. The Rex
-- app sets a new split to half and half when it first draws it, so this waits
-- and then resizes. ratio is the share the agent's pane keeps.
local new_split = rex.session.new_split
rex.session.new_split = function(params)
  local split, split_error = new_split(params)
  local block = params.layout and params.layout.block
  if split and block and block.label == "rexdiff" then
    rex.exec({ "sleep", "0.3" })
    rex.session.resize_pane{
      direction       = params.direction,
      before_block_id = params.anchor_id,
      after_block_id  = split.block_ids[1],
      ratio           = 0.25,
    }
  end
  return split, split_error
end

-- rexdiff_toggle.lua has the toggle action, and rexdiff writes it. If it
-- fails, the rest of Rex's config still loads, and the key shows why.
local ok, err = pcall(function() require("rexdiff_toggle")(settings) end)
if not ok then
  rex.action{ name = "rexdiff_toggle", title = "Toggle rexdiff",
    run = function() error("rexdiff: " .. tostring(err), 0) end }
  local key = type(settings) == "table" and settings.key
  if key == nil then key = "shift+cmd+r" end
  if key then rex.bind(key, "rexdiff_toggle") end
end
