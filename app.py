# -*- coding: utf-8 -*-
"""
Smart Kitchen AI — FastAPI エントリ。

起動:
    uvicorn app:app --reload --host 0.0.0.0 --port 8000

Streamlit UI は streamlit_app/app_streamlit.py にあります。
    streamlit run streamlit_app/app_streamlit.py --server.port 8502
"""
from api.main import app

__all__ = ["app"]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
