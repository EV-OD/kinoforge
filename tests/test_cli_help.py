import subprocess
import sys

import pytest


@pytest.mark.parametrize("cmd", ["app", "serve", "mcp", "stop", "doctor", "tools", "batch"])
def test_help_only_prints(cmd):
    r = subprocess.run([sys.executable, "-m", "kinoforge", cmd, "--help"], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0 and f"kinoforge {cmd}" in r.stdout
