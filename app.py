# -*- coding: utf-8 -*-
"""
Smart Kitchen AI — Streamlit 公開デモのエントリ。

Community Cloud はリポジトリ直下の app.py を毎回 rerun します。
ここで `import app_streamlit` すると Python がモジュールをキャッシュし、
2回目以降（タブ切替など）は画面が描画されず白くなります。
そのためソースを毎回 exec して UI を再構築します。

FastAPI は別プロセスで起動してください:
    uvicorn api.core_app:app --host 127.0.0.1 --port 8002
    uvicorn api.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_APP_DIR = _ROOT / "streamlit_app"
_TARGET = _APP_DIR / "app_streamlit.py"

if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

_code = compile(_TARGET.read_text(encoding="utf-8"), str(_TARGET), "exec")
exec(
    _code,
    {
        "__name__": "__main__",
        "__file__": str(_TARGET),
        "__package__": None,
    },
)
