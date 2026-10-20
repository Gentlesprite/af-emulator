"""Pure-Python UE3 navigation planning for Bio bots (no movement injection).

The nav graph must come from the running map's trusted native exporter. Never
manufacture paths through geometry: edges are walkable only if UE3 validated them.
"""
from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from math import dist, isfinite
from typing import Dict, Iterable, Mapping, Optional, Sequence, Tuple


Vec3 = Tuple[float, float, float]


def vector(value: Sequence[float]) -> Vec3:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("expected a 3D position")
    xyz = tuple(float(v) for v in value)
    if not all(isfinite(v) and abs(v) <= 10000000 for v in xyz):
        raise ValueError("invalid 3D position")
    return xyz


@dataclass(frozen=True)
class NavNode:
    node_id: str
    position: Vec3
    cover: float = 0.0
    elevated: bool = False

    def __post_init__(self):
        if not self.node_id or len(self.node_id) > 64:
            raise ValueError("invalid navigation node identity")
        object.__setattr__(self, "position", vector(self.position))
        if not isfinite(self.cover) or not 0 <= self.cover <= 1:
            raise ValueError("cover must be between zero and one")


@dataclass(frozen=True)
class NavEdge:
    source: str
    dest: str
    cost: float
    # An exposed edge can still be used by zombies, but a human may prefer
    # a safer path if it is already being targeted.
    exposed: bool = False

    def __post_init__(self):
        if (not isfinite(self.cost)) or not 0 < self.cost < 10000000:
            raise ValueError("invalid navigation edge cost")
        if not self.source or not self.dest:
            raise ValueError("navigation edge must have both endpoints")


class NavGraph:
    """A bounded directed, walkable graph supplied by the authoritative map."""

    def __init__(self, nodes: Iterable[NavNode], edges: Iterable[NavEdge]):
        self.nodes: Dict[str, NavNode] = {}
        for node in nodes:
            if node.node_id in self.nodes or len(self.nodes) >= 8192:
                raise ValueError("duplicate or excessive navigation nodes")
            self.nodes[node.node_id] = node
        self.edges: Dict[str, list[NavEdge]] = {key: [] for key in self.nodes}
        count = 0
        for edge in edges:
            if edge.source not in self.nodes or edge.dest not in self.nodes:
                raise ValueError("navigation edge endpoint is not in the graph")
            count += 1
            if count > 65536:
                raise ValueError("too many navigation edges")
            self.edges[edge.source].append(edge)

    @classmethod
    def from_dict(cls, source: Mapping) -> "NavGraph":
        nodes = source.get("nodes", [])
        edges = source.get("edges", [])
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise ValueError("navigation nodes and edges must be arrays")
        return cls(
            (NavNode(
                str(n["id"]), vector(n["position"]),
                float(n.get("cover", 0)), bool(n.get("elevated", False)),
            ) for n in nodes),
            (NavEdge(
                str(e["from"]), str(e["to"]), float(e["cost"]),
                bool(e.get("exposed", False)),
            ) for e in edges),
        )

    def nearest(self, pos: Vec3, max_radius: float = 450.0) -> Optional[str]:
        """Only snap to a physically close nav node; no cross-map teleports."""
        if not self.nodes:
            return None
        node_id, delta = min(
            ((k, dist(n.position, pos)) for k, n in self.nodes.items()),
            key=lambda p: (p[1], p[0]),
        )
        return node_id if delta <= max_radius else None

    def path(self, start: str, end: str, *, avoid_exposed: bool = False,
             blocked: Iterable[str] = ()) -> Tuple[str, ...]:
        """Dijkstra: use edge costs instead of assuming straight-line access."""
        if start not in self.nodes or end not in self.nodes:
            return ()
        avoid = set(blocked)
        # The bot cannot avoid the node it is physically occupying. Only
        # prohibit future waypoints, never make the entire route unreachable
        # by blocking its start.
        if end in avoid and end != start:
            return ()
        avoid.discard(start)
        queue: list[tuple[float, str]] = [(0.0, start)]
        best = {start: 0.0}
        previous: dict[str, str] = {}
        while queue:
            cost, now = heappop(queue)
            if cost > best[now]:
                continue
            if now == end:
                route = [now]
                while now in previous:
                    now = previous[now]
                    route.append(now)
                return tuple(reversed(route))
            for edge in self.edges[now]:
                if edge.dest in avoid:
                    continue
                price = edge.cost * (1.7 if avoid_exposed and edge.exposed else 1)
                nxt = cost + price
                if nxt < best.get(edge.dest, float("inf")):
                    best[edge.dest] = nxt
                    previous[edge.dest] = now
                    heappush(queue, (nxt, edge.dest))
        return ()

    def next_waypoint(self, position: Vec3, destination: Vec3, *,
                      avoid_exposed: bool = False,
                      blocked: Iterable[str] = ()) -> Optional[Vec3]:
        start = self.nearest(position)
        end = self.nearest(destination)
        if start is None or end is None:
            return None
        route = self.path(start, end, avoid_exposed=avoid_exposed, blocked=blocked)
        if not route:
            return None
        if len(route) == 1:
            return self.nodes[route[0]].position
        return self.nodes[route[1]].position

    def find_defense(self, current: Vec3, dangers: Sequence[Vec3], *,
                     teammates: Sequence[Vec3] = ()) -> Optional[Vec3]:
        """Score safe nodes reachable by one bounded shortest-path search."""
        start = self.nearest(current)
        if start is None:
            return None
        queue: list[tuple[float, str]] = [(0.0, start)]
        costs = {start: 0.0}
        while queue:
            cost, now = heappop(queue)
            if cost > costs[now]:
                continue
            for edge in self.edges[now]:
                expense = edge.cost * (1.7 if edge.exposed else 1)
                next_cost = cost + expense
                if next_cost < costs.get(edge.dest, float("inf")):
                    costs[edge.dest] = next_cost
                    heappush(queue, (next_cost, edge.dest))
        scored = []
        for node_id, walk in costs.items():
            node = self.nodes[node_id]
            nearest_danger = min(
                (dist(node.position, x) for x in dangers), default=1500.0
            )
            group_distance = min(
                (dist(node.position, t) for t in teammates), default=350.0
            )
            score = (
                node.cover * 480.0 + (170 if node.elevated else 0)
                + min(nearest_danger, 1500.0) * 0.45
                - min(group_distance, 1200.0) * 0.25 - walk * 0.35
            )
            scored.append((-score, node_id, node.position))
        return min(scored)[2] if scored else None
