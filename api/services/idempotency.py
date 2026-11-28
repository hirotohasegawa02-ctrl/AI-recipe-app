# -*- coding: utf-8 -*-
"""状態変更 API の冪等性。同じ Idempotency-Key は 24 時間以内なら前回成功結果を返す。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Callable, Optional

from fastapi import HTTPException

from ..models import IDEMPOTENCY_TTL_HOURS
from .common import fetch_one, json_dumps, json_loads, now_iso, plus_days_iso

TTL_DAYS = max(1, int(round(IDEMPOTENCY_TTL_HOURS / 24))) or 1


def fingerprint_payload(payload: Any) -> str:
    if hasattr(payload, "model_dump"):
        data = payload.model_dump(mode="json")
    elif isinstance(payload, dict):
        data = dict(payload)
    else:
        data = {"value": str(payload)}
    data.pop("idempotency_key", None)
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def resolve_key(header_key: Optional[str], body_key: Optional[str] = "") -> str:
    return str(header_key or body_key or "").strip()[:128]


def _purge_expired(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM idempotency_keys WHERE expires_at < ?", (now_iso(),))


def execute_idempotent(
    conn: sqlite3.Connection,
    user_id: int,
    endpoint: str,
    key: str,
    fingerprint: str,
    runner: Callable[[], Any],
) -> tuple[Any, bool]:
    """runner の戻りを保存する。replayed=True なら DB への新規書き込みはしていない。"""
    if not key:
        return runner(), False

    _purge_expired(conn)
    row = fetch_one(
        conn,
        "SELECT * FROM idempotency_keys WHERE user_id = ? AND endpoint = ? AND key = ?",
        (user_id, endpoint, key),
    )
    if row:
        if str(row["expires_at"] or "") < now_iso():
            conn.execute("DELETE FROM idempotency_keys WHERE id = ?", (row["id"],))
        elif row["status"] == "completed" and row["response_json"]:
            stored_fp = str(row["fingerprint"] or "")
            if stored_fp and fingerprint and stored_fp != fingerprint:
                raise HTTPException(status_code=409, detail="同じ Idempotency-Key で内容が異なります")
            return json_loads(row["response_json"], {}), True
        elif row["status"] == "in_progress":
            raise HTTPException(status_code=409, detail="同じリクエストを処理中です")
        else:
            conn.execute("DELETE FROM idempotency_keys WHERE id = ?", (row["id"],))

    now = now_iso()
    expires = plus_days_iso(TTL_DAYS)
    try:
        conn.execute(
            "INSERT INTO idempotency_keys (user_id, endpoint, key, fingerprint, status, response_json, created_at, expires_at) "
            "VALUES (?,?,?,?, 'in_progress', '', ?, ?)",
            (user_id, endpoint, key, fingerprint, now, expires),
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="同じリクエストを処理中です") from exc

    try:
        result = runner()
        if hasattr(result, "model_dump"):
            stored = result.model_dump(mode="json")
        else:
            stored = result
        conn.execute(
            "UPDATE idempotency_keys SET status = 'completed', response_json = ? "
            "WHERE user_id = ? AND endpoint = ? AND key = ?",
            (json_dumps(stored), user_id, endpoint, key),
        )
        return result, False
    except Exception:
        conn.execute(
            "DELETE FROM idempotency_keys WHERE user_id = ? AND endpoint = ? AND key = ?",
            (user_id, endpoint, key),
        )
        raise
