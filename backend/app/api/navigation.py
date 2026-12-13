"""Checkpoint navigation API endpoints (Section 3.7)."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.services.navigation import (
    CHECKPOINTS,
    NAVIGATION_DISCLAIMER,
    compute_route,
    find_checkpoint_for_topic,
)

router = APIRouter(prefix="/navigation", tags=["Navigation"])


@router.get("/checkpoints")
def list_checkpoints():
    return {
        "mode": "checkpoint_graph",
        "disclaimer": NAVIGATION_DISCLAIMER,
        "items": CHECKPOINTS,
        "total": len(CHECKPOINTS),
    }


@router.get("/route")
def get_route(
    from_id: Annotated[str, Query(min_length=2, max_length=32)] = "CP01",
    to_id: Annotated[str | None, Query(min_length=2, max_length=32)] = None,
    to_topic_id: Annotated[str | None, Query(pattern=r"^TOPIC[0-9]{3}$")] = None,
):
    target_cp_id = to_id
    resolved_topic_id = None
    if to_topic_id:
        cp = find_checkpoint_for_topic(to_topic_id)
        if cp is None:
            raise HTTPException(404, f"Chưa gán điểm mốc cho chủ đề {to_topic_id}")
        target_cp_id = cp["id"]
        resolved_topic_id = to_topic_id.upper()
    if not target_cp_id:
        raise HTTPException(422, "Cần cung cấp to_id hoặc to_topic_id")
    try:
        result = compute_route(from_id, target_cp_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    result["to_topic_id"] = resolved_topic_id
    return result
