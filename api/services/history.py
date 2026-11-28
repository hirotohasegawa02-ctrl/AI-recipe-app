# -*- coding: utf-8 -*-
"""調理履歴・購入履歴の分割取得。SQLAlchemy の offset/limit を使う。"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CookingLog, Purchase, RecipeRow
from ..schemas import (
    CookingHistoryItemOut,
    PaginatedCookingHistory,
    PaginatedPurchaseHistory,
    PurchaseHistoryItemOut,
)


def clamp_page(limit: int, offset: int) -> tuple[int, int]:
    safe_limit = min(max(int(limit or 20), 1), 100)
    safe_offset = max(int(offset or 0), 0)
    return safe_limit, safe_offset


def list_cooking_history(
    session: Session,
    user_id: int,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedCookingHistory:
    limit, offset = clamp_page(limit, offset)
    filters = CookingLog.user_id == user_id
    total = session.scalar(select(func.count()).select_from(CookingLog).where(filters)) or 0
    stmt = (
        select(CookingLog, RecipeRow.image_url)
        .outerjoin(RecipeRow, RecipeRow.id == CookingLog.recipe_id)
        .where(filters)
        .order_by(CookingLog.cooked_at.desc(), CookingLog.id.desc())
        .offset(offset)
        .limit(limit)
    )
    items = []
    for log, image_url in session.execute(stmt).all():
        items.append(
            CookingHistoryItemOut(
                id=int(log.id),
                user_id=log.user_id,
                recipe_id=log.recipe_id or "",
                recipe_name=log.recipe_name,
                cooked_at=log.cooked_at,
                slot=log.slot or "",
                source=log.source or "",
                calories=float(log.calories or 0),
                memo=log.memo or "",
                difficulty=log.difficulty or "",
                image_url=image_url or "",
            )
        )
    return PaginatedCookingHistory(items=items, total_count=int(total), limit=limit, offset=offset)


def list_shopping_history(
    session: Session,
    group_id: int,
    limit: int = 20,
    offset: int = 0,
) -> PaginatedPurchaseHistory:
    limit, offset = clamp_page(limit, offset)
    filters = Purchase.group_id == group_id
    total = session.scalar(select(func.count()).select_from(Purchase).where(filters)) or 0
    stmt = (
        select(Purchase)
        .where(filters)
        .order_by(Purchase.purchased_at.desc(), Purchase.id.desc())
        .offset(offset)
        .limit(limit)
    )
    items = [
        PurchaseHistoryItemOut(
            id=int(row.id),
            group_id=int(row.group_id),
            user_id=row.user_id,
            name=row.name,
            quantity=row.quantity,
            unit=row.unit or "",
            price=int(row.price or 0),
            unit_price=row.unit_price,
            origin=row.origin or "",
            image_url=row.image_url or "",
            purchased_at=row.purchased_at,
        )
        for row in session.scalars(stmt).all()
    ]
    return PaginatedPurchaseHistory(items=items, total_count=int(total), limit=limit, offset=offset)
