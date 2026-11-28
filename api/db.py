# -*- coding: utf-8 -*-
"""Flutter 用 FastAPI の SQLite 接続。inventory.db には触れない。"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .models import init_schema

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path(__file__).resolve().parent / "smart_kitchen.db"
_ENGINES: dict[str, object] = {}


def resolve_db_path(path=None) -> Path:
    if path:
        return Path(path)
    env = str(os.environ.get("SMART_KITCHEN_API_DB_PATH") or "").strip()
    if env:
        return Path(env)
    return DEFAULT_DB_PATH


def connect(path=None) -> sqlite3.Connection:
    db_path = resolve_db_path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    conn.commit()
    return conn


@contextmanager
def get_conn(path=None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def transaction(conn):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def dispose_engines() -> None:
    for engine in list(_ENGINES.values()):
        engine.dispose()
    _ENGINES.clear()


def get_engine(path=None):
    db_path = resolve_db_path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    key = str(db_path.resolve())
    engine = _ENGINES.get(key)
    if engine is None:
        engine = create_engine(
            f"sqlite:///{db_path}",
            echo=False,
            future=True,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        _ENGINES[key] = engine
    return engine


@contextmanager
def get_session(path=None) -> Session:
    bootstrap = connect(path)
    bootstrap.close()
    session_cls = sessionmaker(bind=get_engine(path), autoflush=False, future=True)
    session = session_cls()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
