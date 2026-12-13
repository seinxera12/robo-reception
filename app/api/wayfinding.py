"""HTTP API for serving building floor-plan SVG assets."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Response

router = APIRouter(prefix="/wayfinding", tags=["wayfinding"])

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_ALLOWED_FLOORS = frozenset({1, 2})


@router.get("/floor-plan/{floor}")
async def get_floor_plan(floor: int) -> Response:
    """Return the SVG floor plan for a supported floor (1 or 2)."""
    if floor not in _ALLOWED_FLOORS:
        raise HTTPException(status_code=404, detail="Floor plan not found")

    svg_path = _DATA_DIR / f"floor_plan_f{floor}.svg"
    if not svg_path.exists():
        raise HTTPException(status_code=404, detail="Floor plan not found")

    return Response(
        content=svg_path.read_text(encoding="utf-8"),
        media_type="image/svg+xml",
    )
