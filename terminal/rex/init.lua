-- Migrated from tmux, Herdr and Ghostty.

-- Opens lazygit in a new tab, in the focused pane's directory.
rex.action{
  name  = "lazygit",
  title = "Open lazygit",
  run   = function(ctx)
    local terminal = "com.superlogical.terminal"
    local process = rex.block.call(terminal, "process", { block_id = ctx.block_id })
    local _, err = rex.session.new_window{
      window_label = "lazygit",
      layout = rex.layout.block{
        flavor  = terminal .. ".shell",
        options = {
          command = { "lazygit" },
          cwd     = process and process.foreground and process.foreground.cwd,
        },
      },
    }
    if err ~= nil then error(err, 0) end
    -- The server creates the tab; the app only switches to it when asked. The
    -- app runs the queued action as soon as this function returns, usually
    -- before it has learned about the new tab, so wait for it to catch up.
    rex.exec({ "sleep", "0.3" })
    -- session.select fails when the session is on a remote host, so go to
    -- the last tab instead: new tabs are appended at the end of the session.
    rex.client.queue("client.tab.goto", { index = -1 })
  end,
}

-- Pastes the clipboard into the pane as a Markdown quote. Copy the text first.
rex.action{
  name  = "quote_clipboard",
  title = "Paste Clipboard as Quote",
  run   = function(ctx)
    -- Without a UTF-8 locale, pbpaste mangles non-ASCII text.
    local copied, paste_error = rex.exec({ "pbpaste" }, { env = { LC_ALL = "en_US.UTF-8" } })
    if copied == nil then error(paste_error, 0) end

    local lines = {}
    for line in (copied.stdout .. "\n"):gmatch("(.-)\r?\n") do
      local trimmed = line:gsub("%s+$", "")
      lines[#lines + 1] = trimmed
    end
    while lines[1] == "" do table.remove(lines, 1) end
    while lines[#lines] == "" do table.remove(lines) end
    if #lines == 0 then error("the clipboard has no text", 0) end

    local shared_indent = math.huge
    for _, line in ipairs(lines) do
      local indent = line:match("^(%s*)%S")
      if indent then shared_indent = math.min(shared_indent, #indent) end
    end
    for index, line in ipairs(lines) do
      lines[index] = line:sub(shared_indent + 1)
    end

    local function paste(text)
      local _, event_error = rex.call("block.event", {
        session_id = ctx.session_id,
        block_id   = ctx.block_id,
        event      = { type = "paste", payload = { text = text } },
      })
      if event_error ~= nil then error(event_error, 0) end
    end

    -- Start the quote on its own line, below anything already typed.
    paste("\n")
    -- One paste per line: agents collapse a larger paste into a placeholder.
    for _, line in ipairs(lines) do
      paste("> " .. line .. "\n")
    end
  end,
}
rex.bind("ctrl+q", "quote_clipboard")

-- Creates the sessions listed below that don't exist yet, adds back any of
-- their tabs that were closed, then goes to the first one. A generic example,
-- edit it for your own sessions.
rex.action{
  name  = "autogen_workspace",
  title = "Open AutoGen Workspace",
  run   = function()
    local home = os.getenv("HOME")

    -- input is typed into the shell, so the tab keeps a prompt afterwards.
    local function tab(tab_label, cwd, input)
      return {
        window_label = tab_label,
        layout = rex.layout.block{
          flavor  = "com.superlogical.terminal.shell",
          options = { cwd = cwd, initial_input = input },
        },
      }
    end

    local autogen = home .. "/Documents/AutoGen-Experiments"
    local venv    = "source .venv/bin/activate\n"
    local sessions = {
      { label = "autogen", tabs = {
        tab("LiteLLM", autogen, venv),
        tab("chat",    autogen, venv),
        tab("chat",    autogen, venv),
      } },
    }

    local listed, list_error = rex.call("session.list")
    if listed == nil then error(list_error, 0) end
    local existing = {}
    for _, session in ipairs(listed.sessions) do
      existing[session.label] = session.session_id
    end

    -- Where to go afterwards: the first session, on its first tab if new.
    local target = { session_id = existing[sessions[1].label] }
    local created_any = false
    for index, session in ipairs(sessions) do
      local session_id = existing[session.label]
      if session_id == nil then
        local created, create_error = rex.call("session.create", {
          label = session.label,
          initial_windows = session.tabs,
        })
        if created == nil then error(create_error, 0) end
        created_any = true
        if index == 1 then
          -- session.create leaves the last tab active; show the first one.
          target = {
            session_id = created.session_id,
            window_id  = created.initial_windows[1].window_id,
          }
        end
      else
        -- The session exists: add the tabs it no longer has, without switching
        -- to them, then put the tabs back in the order listed above.
        -- session.view only answers for a session this connection is attached
        -- to, which it isn't when run with "rex do" or from another session.
        local view = rex.call("session.view", { session_id = session_id })
        if view == nil then
          local attached, attach_error = rex.call("session.attach", { session_id = session_id })
          if attached == nil then error(attach_error, 0) end
          view = attached.view
        end
        -- Tabs are matched by label, in tab order, because two can share one.
        local open = {}
        for _, window in ipairs(view.windows or {}) do
          open[window.label] = open[window.label] or {}
          table.insert(open[window.label], window.window_id)
        end
        local ordered = {}
        for _, wanted in ipairs(session.tabs) do
          local label = wanted.window_label
          local window_id = table.remove(open[label] or {}, 1)
          if window_id == nil then
            local added, add_error = rex.call("session.new_window", {
              session_id   = session_id,
              window_label = label,
              layout       = wanted.layout,
              focus        = false,
            })
            if added == nil then error(add_error, 0) end
            window_id = added.window_id
            created_any = true
          end
          table.insert(ordered, window_id)
        end
        -- Walk the list backwards, putting each tab in front of the current
        -- first one, so the listed tabs lead in list order and unlisted tabs
        -- follow them.
        local first = view.windows[1].window_id
        for i = #ordered, 1, -1 do
          if ordered[i] ~= first then
            local moved, move_error = rex.call("session.move_window", {
              session_id       = session_id,
              window_id        = ordered[i],
              before_window_id = first,
            })
            if moved == nil then error(move_error, 0) end
            first = ordered[i]
          end
        end
      end
    end
    -- As in lazygit, give the app time to learn about what was just created.
    if created_any then rex.exec({ "sleep", "0.3" }) end
    rex.client.queue("session.select", target)
  end,
}
rex.bind("ctrl+b>a", "autogen_workspace")

-- scripts/tokenmaxx-loop.sh runs its pings in a terminal that sits in no tab
-- of the maple session. This shows that terminal in a split beside the focused
-- pane, or hides it again. Closing the pane ends the terminal, so this also
-- starts a new one when there is none.
rex.action{
  name  = "tokenmaxx",
  title = "Show or Hide tokenmaxx",
  run   = function(ctx)
    local function call(method, params)
      local result, call_error = rex.call(method, params)
      if result == nil then error(call_error, 0) end
      return result
    end

    local in_maple = false
    for _, session in ipairs(call("session.list").sessions) do
      if session.session_id == ctx.session_id then in_maple = session.label == "maple" end
    end
    if not in_maple then error("the tokenmaxx terminal lives in the maple session", 0) end

    local terminal
    for _, block in ipairs(call("session.list_blocks", { session_id = ctx.session_id }).blocks) do
      if block.label == "tokenmaxx" then terminal = block end
    end
    if terminal == nil then
      terminal = call("session.new_block", {
        session_id = ctx.session_id,
        flavor     = "com.superlogical.terminal.shell",
        label      = "tokenmaxx",
        options    = { cwd = os.getenv("HOME") .. "/claude-dump" },
      })
    end

    if terminal.placement == "placed" then
      call("session.detach_block", { session_id = ctx.session_id, block_id = terminal.block_id })
    else
      call("session.move_block", {
        session_id      = ctx.session_id,
        block_id        = terminal.block_id,
        anchor_block_id = ctx.block_id,
      })
    end
  end,
}

-- tmux (prefix ctrl+b)
rex.bind("shift+left", "client.tab.previous")
rex.bind("shift+right", "client.tab.next")
rex.bind("ctrl+b>g", "lazygit")
rex.bind("ctrl+b>r", "client.config.reload")
rex.bind("ctrl+b>c", "client.tab.new")
-- ctrl+b now starts a sequence; press it twice to send ctrl+b to the program.
rex.bind("ctrl+b>ctrl+b", "pane.send_key", { key = "ctrl+b" })

-- Herdr (shift+left / shift+right are bound above; tmux's lines won)
rex.bind("shift+up", "session.previous")
rex.bind("shift+down", "session.next")

-- Ghostty
rex.bind("alt+cmd+left", "client.tab.previous")
rex.bind("alt+cmd+right", "client.tab.next")
rex.bind("shift+cmd+r", "client.config.reload")
