# -*- coding: utf-8 -*-
"""
Smart Kitchen AI — Streamlit 公開デモのエントリ。

Streamlit Community Cloud はリポジトリ直下の app.py を起動します。
画面本体は streamlit_app/app_streamlit.py です。

FastAPI は別プロセスで起動してください:
    uvicorn api.core_app:app --host 127.0.0.1 --port 8002
    uvicorn api.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import sys
from pathlib import Path

_STREAMLIT_DIR = Path(__file__).resolve().parent / "streamlit_app"
if str(_STREAMLIT_DIR) not in sys.path:
    sys.path.insert(0, str(_STREAMLIT_DIR))

import app_streamlit as _streamlit_ui  # noqa: E402,F401
