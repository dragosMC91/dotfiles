"""Edits the fixture's e2e.yml for the `next` branch that the TUI branch-switch test reads."""

import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
s = path.read_text()
s = s.replace("default: small-runner", "default: large-runner", 1)
s = s.replace("          - browser\n", "", 1)
s = re.sub(r'"labels": "[^"]*"', '"labels": "X"', s, count=1)
s = re.sub(r"      retry_run_id:\n(        .*\n)+", "", s)
s = s.replace(
    "    inputs:\n", "    inputs:\n      new_flag:\n        type: boolean\n        default: false\n", 1
)
path.write_text(s)
