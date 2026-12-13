"""Unit tests for the wayfinding graph engine, SVG floor plans, tool, and HTTP API."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import networkx as nx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent.core import agent
from app.agent.models import RoboDeps
from app.api.wayfinding import router as wayfinding_router
from app.tools.wayfinding import get_directions
from app.wayfinding.graph import compute_directions, reset_graph_cache

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
GRAPH_PATH = DATA_DIR / "building_graph.json"
SVG_F1_PATH = DATA_DIR / "floor_plan_f1.svg"
SVG_F2_PATH = DATA_DIR / "floor_plan_f2.svg"


@pytest.fixture(autouse=True)
def _clear_graph_cache():
    reset_graph_cache()
    yield
    reset_graph_cache()


def _load_graph_json() -> dict:
    return json.loads(GRAPH_PATH.read_text(encoding="utf-8"))


def _svg_element_ids(svg_path: Path) -> set[str]:
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    return {elem.attrib["id"] for elem in root.iter() if "id" in elem.attrib}


def test_building_graph_data_integrity() -> None:
    data = _load_graph_json()
    nodes = data["nodes"]
    edges = data["edges"]

    assert len(nodes) == 20
    assert len(edges) == 20

    node_ids = {node["id"] for node in nodes}
    assert len(node_ids) == 20

    graph = nx.Graph()
    for node_id in node_ids:
        graph.add_node(node_id)
    for edge in edges:
        assert edge["from"] in node_ids
        assert edge["to"] in node_ids
        assert edge["weight"] > 0
        graph.add_edge(edge["from"], edge["to"], weight=edge["weight"])

    assert nx.is_connected(graph)


def test_svg_validity_and_id_parity() -> None:
    data = _load_graph_json()
    node_floor = {node["id"]: node["floor"] for node in data["nodes"]}

    f1_ids = _svg_element_ids(SVG_F1_PATH)
    f2_ids = _svg_element_ids(SVG_F2_PATH)

    for node_id, floor in node_floor.items():
        expected_id = f"node-{node_id}"
        if floor == 1:
            assert expected_id in f1_ids
        else:
            assert expected_id in f2_ids

    for edge in data["edges"]:
        src_floor = node_floor[edge["from"]]
        dst_floor = node_floor[edge["to"]]
        if src_floor != dst_floor:
            continue
        corridor_id = f"corridor-{edge['from']}-{edge['to']}"
        reverse_id = f"corridor-{edge['to']}-{edge['from']}"
        floor_ids = f1_ids if src_floor == 1 else f2_ids
        assert corridor_id in floor_ids or reverse_id in floor_ids


@pytest.mark.parametrize(
    ("query", "expected_node"),
    [
        ("204", "room-204"),
        ("Lab-B", "lab-b"),
        ("HR-01", "hr-01"),
        ("HR-02", "hr-01"),
        ("301", "room-301"),
        ("cafeteria", "cafeteria"),
        ("Meeting Room A", "meeting-f1-a"),
    ],
)
def test_room_resolution_aliases_and_partial_matches(
    query: str, expected_node: str
) -> None:
    result = compute_directions(query)
    assert result.found is True
    assert result.steps
    assert result.steps[0].node_id == "reception"
    assert result.steps[-1].node_id == expected_node


@pytest.mark.parametrize("query", ["", "   ", "nonexistent-wing-999"])
def test_room_resolution_missing_or_empty(query: str) -> None:
    result = compute_directions(query)
    assert result.found is False
    assert result.steps == []
    assert result.message


def test_single_floor_routing() -> None:
    result = compute_directions("hr-01")
    assert result.found is True
    assert result.floor_changes == [1]
    assert result.total_seconds == 50
    assert result.steps[0].node_id == "reception"
    assert result.steps[-1].node_id == "hr-01"
    assert "Arrive at HR Office" in result.steps[-1].instruction


def test_multi_floor_routing_includes_lift_instruction() -> None:
    result = compute_directions("204")
    assert result.found is True
    assert result.floor_changes == [1, 2]
    assert result.total_seconds == 85
    assert any(
        "Take the lift to Floor 2" in step.instruction for step in result.steps
    )
    assert result.steps[-1].node_id == "room-204"


def test_same_origin_and_destination_routing() -> None:
    result = compute_directions("reception")
    assert result.found is True
    assert result.floor_changes == [1]
    assert result.total_seconds == 0
    assert len(result.steps) == 1
    assert result.steps[0].node_id == "reception"


@pytest.mark.asyncio
async def test_get_directions_publishes_redis_event_when_found() -> None:
    mock_redis = AsyncMock()
    ctx = SimpleNamespace(
        deps=RoboDeps(
            kiosk_id="kiosk-01",
            session_uuid="sess-123",
            redis=mock_redis,
        )
    )

    result = await get_directions(ctx, "204")

    assert result.found is True
    mock_redis.publish.assert_awaited_once()
    channel, raw_payload = mock_redis.publish.await_args.args
    assert channel == "robo:events"

    payload = json.loads(raw_payload)
    assert payload["type"] == "wayfinding"
    assert payload["session_uuid"] == "sess-123"
    assert payload["destination"] == "Room 204"
    assert payload["floor_changes"] == [1, 2]
    assert payload["total_seconds"] == 85
    assert isinstance(payload["route"], list) and len(payload["route"]) == len(result.steps)


@pytest.mark.asyncio
async def test_get_directions_skips_publish_when_not_found_or_no_redis() -> None:
    mock_redis = AsyncMock()
    ctx_missing = SimpleNamespace(
        deps=RoboDeps(
            kiosk_id="kiosk-01",
            session_uuid="sess-123",
            redis=mock_redis,
        )
    )
    missing_res = await get_directions(ctx_missing, "unknown-room")
    assert missing_res.found is False
    mock_redis.publish.assert_not_awaited()

    ctx_no_redis = SimpleNamespace(
        deps=RoboDeps(
            kiosk_id="kiosk-01",
            session_uuid="sess-123",
            redis=None,
        )
    )
    ok_res = await get_directions(ctx_no_redis, "204")
    assert ok_res.found is True


def test_agent_registers_get_directions_tool() -> None:
    assert "get_directions" in agent._function_toolset.tools


def test_floor_plan_http_endpoint() -> None:
    test_app = FastAPI()
    test_app.include_router(wayfinding_router)
    client = TestClient(test_app)

    for floor in (1, 2):
        resp = client.get(f"/wayfinding/floor-plan/{floor}")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/svg+xml")
        assert "<svg" in resp.text

    not_found = client.get("/wayfinding/floor-plan/3")
    assert not_found.status_code == 404
