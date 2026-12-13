"""Building graph loading, room resolution, and shortest-path directions."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel

logger = logging.getLogger(__name__)

_GRAPH_PATH = Path(__file__).resolve().parents[2] / "data" / "building_graph.json"
_graph_data: dict[str, Any] = {}
_nx_graph: Any = None


class DirectionStep(BaseModel):
    """Single step in a walking route between building nodes."""

    step: int
    node_id: str
    instruction: str
    floor: int


class DirectionsResult(BaseModel):
    """Structured result returned by wayfinding lookups."""

    found: bool
    destination: str
    steps: list[DirectionStep] = []
    floor_changes: list[int] = []
    total_seconds: int = 0
    message: str = ""


def reset_graph_cache() -> None:
    """Clear the cached building graph (intended for unit tests)."""
    global _graph_data, _nx_graph
    _graph_data = {}
    _nx_graph = None


def _load_graph() -> None:
    """Lazily load building_graph.json into an undirected NetworkX graph."""
    global _graph_data, _nx_graph
    import networkx as nx

    with open(_GRAPH_PATH, encoding="utf-8") as f:
        _graph_data = json.load(f)

    graph = nx.Graph()
    for node in _graph_data["nodes"]:
        graph.add_node(node["id"], **node)
    for edge in _graph_data["edges"]:
        graph.add_edge(edge["from"], edge["to"], weight=edge["weight"])
        graph.add_edge(edge["to"], edge["from"], weight=edge["weight"])

    _nx_graph = graph
    logger.info(
        "Building graph loaded: %s nodes, %s edges",
        graph.number_of_nodes(),
        graph.number_of_edges(),
    )


def _resolve_node_id(dest_key: str) -> str | None:
    """Resolve an alias, exact node ID, or partial label/ID match."""
    aliases = _graph_data.get("room_aliases", {})
    candidate = aliases.get(dest_key, dest_key)
    if candidate in _nx_graph:
        return candidate

    for node in _graph_data.get("nodes", []):
        if dest_key in node["label"].lower() or dest_key in node["id"].lower():
            return node["id"]
    return None


def _format_walk_duration(total_seconds: int) -> str:
    """Format walking duration into a concise, speakable summary."""
    mins, secs = divmod(total_seconds, 60)
    if mins == 0:
        return f"About {secs} sec walk."
    return f"About {mins} min {secs} sec walk."


def compute_directions(
    destination_room: str,
    source: str = "reception",
) -> DirectionsResult:
    """Compute step-by-step walking directions from source to destination_room."""
    import networkx as nx

    dest_key = destination_room.lower().strip()
    if not dest_key:
        return DirectionsResult(
            found=False,
            destination=destination_room,
            message="Please specify a destination room.",
        )

    if _nx_graph is None:
        _load_graph()

    node_id = _resolve_node_id(dest_key)
    if node_id is None:
        return DirectionsResult(
            found=False,
            destination=destination_room,
            message=f"Sorry, I couldn't find '{destination_room}' on the building map.",
        )

    dest_label = _nx_graph.nodes[node_id]["label"]

    if node_id == source:
        src_floor = _nx_graph.nodes[source]["floor"]
        return DirectionsResult(
            found=True,
            destination=dest_label,
            steps=[
                DirectionStep(
                    step=1,
                    node_id=source,
                    instruction=f"You are already at {dest_label}.",
                    floor=src_floor,
                )
            ],
            floor_changes=[src_floor],
            total_seconds=0,
            message="You are already there.",
        )

    try:
        path: list[str] = nx.shortest_path(
            _nx_graph, source=source, target=node_id, weight="weight"
        )
        total_weight = int(
            nx.shortest_path_length(
                _nx_graph, source=source, target=node_id, weight="weight"
            )
        )
    except nx.NetworkXNoPath:
        return DirectionsResult(
            found=False,
            destination=destination_room,
            message=f"No walking route found to '{dest_label}'.",
        )

    steps: list[DirectionStep] = []
    floors_visited: list[int] = []

    for idx, nid in enumerate(path):
        node_attrs = _nx_graph.nodes[nid]
        floor = int(node_attrs["floor"])
        label = node_attrs["label"]

        if floor not in floors_visited:
            floors_visited.append(floor)

        if idx == 0:
            instruction = f"Start at {label}"
        elif idx == len(path) - 1:
            instruction = f"Arrive at {label} — your destination"
        else:
            next_floor = int(_nx_graph.nodes[path[idx + 1]]["floor"])
            if "lift" in nid and next_floor != floor:
                instruction = f"Take the lift to Floor {next_floor}"
            elif "stairs" in nid and next_floor != floor:
                instruction = f"Take the stairs to Floor {next_floor}"
            else:
                instruction = f"Continue to {label}"

        steps.append(
            DirectionStep(
                step=idx + 1,
                node_id=nid,
                instruction=instruction,
                floor=floor,
            )
        )

    return DirectionsResult(
        found=True,
        destination=dest_label,
        steps=steps,
        floor_changes=floors_visited,
        total_seconds=total_weight,
        message=_format_walk_duration(total_weight),
    )
