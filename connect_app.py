"""WSGI entrypoint for Posit Connect Enterprise deployments."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from cpf_fcv_reviewer.app import create_app  # noqa: E402

app = create_app()
