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

-- Goes to the autogen session, creating it first if it doesn't exist. A
-- generic example, edit it for your own sessions.
rex.action{
  name  = "autogen_workspace",
  title = "Open AutoGen Workspace",
  run   = function()
    local label = "autogen"
    local listed, list_error = rex.call("session.list")
    if listed == nil then error(list_error, 0) end
    for _, session in ipairs(listed.sessions) do
      if session.label == label then
        rex.client.queue("session.select", { session_id = session.session_id })
        return
      end
    end

    local function tab(tab_label)
      return {
        window_label = tab_label,
        layout = rex.layout.block{
          flavor  = "com.superlogical.terminal.shell",
          options = {
            cwd = os.getenv("HOME") .. "/Documents/AutoGen-Experiments",
            -- Typed into the shell, so the tab keeps a prompt afterwards.
            initial_input = "source .venv/bin/activate\n",
          },
        },
      }
    end
    local created, create_error = rex.call("session.create", {
      label = label,
      initial_windows = { tab("LiteLLM"), tab("chat"), tab("chat") },
    })
    if created == nil then error(create_error, 0) end
    -- As in lazygit, give the app time to learn about what was just created.
    rex.exec({ "sleep", "0.3" })
    -- session.create leaves the last tab active; show the first one.
    rex.client.queue("session.select", {
      session_id = created.session_id,
      window_id  = created.initial_windows[1].window_id,
    })
  end,
}
rex.bind("ctrl+b>a", "autogen_workspace")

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
