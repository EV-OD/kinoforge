from __future__ import annotations

import os
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("KINOFORGE_HOME", Path.home() / ".kinoforge"))


def user_dir(*parts: str) -> Path:
    p = HOME.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


SESSION_FILE = HOME / "session.json"
