"""PydanticAI wayfinding tool for step-by-step building directions."""

from __future__ import annotations

import json
import logging

from pydantic_ai import RunContext

from app.agent.core import agent
from app.agent.models import RoboDeps
from app.wayfinding.graph import DirectionStep, DirectionsResult, compute_directions

logger = logging.getLogger(__name__)

__all__ = ["DirectionStep", "DirectionsResult", "get_directions"]


@agent.tool
async def get_directions(
    ctx: RunContext[RoboDeps],
    destination_room: str,
) -> DirectionsResult:
    """
    Get step-by-step walking directions from reception to a room.
    Use after check-in to guide the visitor to their host.
    """
    logger.info("Tool: get_directions(destination=%s)", destination_room)
    result = compute_directions(destination_room)

    if result.found and ctx.deps.redis is not None:
        await ctx.deps.redis.publish(
            "robo:events",
            json.dumps(
                {
                    "type": "wayfinding",
                    "session_uuid": ctx.deps.session_uuid,
                    "destination": result.destination,
                    "route": [step.model_dump() for step in result.steps],
                    "floor_changes": result.floor_changes,
                    "total_seconds": result.total_seconds,
                }
            ),
        )

    return result
