"""Runs `wf-cli` from wf-cli.zsh in a 150x40 pseudo-terminal, where $(...) captures stdout, and checks the prefill.

Usage: python3 test/pty_test.py <scratch file> [tool path, e.g. a symlink], from the fixture checkout on main.
"""

import fcntl
import os
import re
import select
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

WF_ZSH = Path(__file__).resolve().parent.parent / "wf-cli.zsh"
prompt_file = sys.argv[1]
master, slave = os.openpty()
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 150, 0, 0))
# `read -z` pops what `print -z` pushed, which is what an interactive prompt would show.
tool = f"_wf_cli={sys.argv[2]}; " if sys.argv[2:] else ""
script = f'source {WF_ZSH}; {tool}wf-cli && read -rz buffer && print -r -- "$buffer" > {prompt_file}'
proc = subprocess.Popen(["zsh", "-f", "-c", script], stdin=slave, stdout=slave, stderr=slave)
os.close(slave)
screen = b""


def pump(seconds: float) -> None:
    global screen
    end = time.time() + seconds
    while time.time() < end:
        if select.select([master], [], [], 0.05)[0]:
            try:
                screen += os.read(master, 65536)
            except OSError:  # the child closed the terminal
                return


for keys, seconds in ((b"", 5), (b"stale-prs", 1), (b"\r", 1.5), (b" ", 0.5), (b"\x12", 3)):
    os.write(master, keys)
    pump(seconds)
proc.wait(timeout=10)

moves = [(m.start(), int(m.group(1))) for m in re.finditer(rb"\x1b\[(\d+);\d+H", screen)]
hint_rows = {max(row for at, row in moves if at < m.start()) for m in re.finditer(b"esc quit", screen)}
assert hint_rows == {40}, f"key hints drawn on rows {hint_rows}, the terminal's last row is 40"
assert b"stale-prs.yml" in screen and b"dry-run" in screen, "TUI didn't render the form"
prompt = Path(prompt_file).read_text()
expected = "gh workflow run stale-prs.yml \\\n  --ref main \\\n  -f dry-run=true\n"
assert prompt == expected, f"prompt buffer: {prompt!r}"
print(
    f"ok   pty{' via ' + sys.argv[2] if tool else ''}: TUI renders at terminal size under $(...), ctrl+r puts the command on the zsh prompt"
)
