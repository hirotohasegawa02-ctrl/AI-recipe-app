# -*- coding: utf-8 -*-
"""v2 API の起動入口。本体は streamlit_app/api_v2.py。現行 api/main.py は触らない。"""
import runpy
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent / "streamlit_app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

runpy.run_path(str(APP_DIR / "api_v2.py"), run_name="__main__")
