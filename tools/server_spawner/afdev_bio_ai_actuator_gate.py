"""Validate Python Bio AI intents against the same authoritative UE3 snapshot.

This is a pre-actuator *defense in depth*, not an authority substitute. Native
UE3 code must revalidate current LOS/role/physics before applying ANY command.
Nothing here invokes Unreal functions, modifies memory, or sends game packets.
"""
from __future__ import annotations

from math import dist, isfinite
from typing import Mapping

try:
    from .afdev_bio_ai_brain import Intent, Observation, MELEE_REACH, SHOOT_RANGE
    from .afdev_bio_ai_nav import NavGraph
except ImportError:
    from afdev_bio_ai_brain import Intent, Observation, MELEE_REACH, SHOOT_RANGE
    from afdev_bio_ai_nav import NavGraph


class RejectedNativeIntent(ValueError):
    pass


def validate_intents(native_snapshot: Mapping, planned: Mapping, *,
                     observations: list[Observation], graph: NavGraph) -> list[dict]:
    """Return immutable semantic decisions, never raw untrusted actuator data."""
    if planned.get("schema") != 1 or planned.get("source") != "AF_BIO_AI_PYTHON":
        raise RejectedNativeIntent("unrecognized AI decision schema")
    if planned.get("status") != "PLANNED_NOT_APPLIED":
        raise RejectedNativeIntent("planner output is not in dry-run state")
    if planned.get("native_actuator_attached") is not False:
        raise RejectedNativeIntent("planner must not claim an active actuator")
    for key in ("instance_id", "round_id", "frame"):
        if planned.get(key) != native_snapshot.get(key):
            raise RejectedNativeIntent("stale or cross-room AI intent: " + key)
    native_clock = float(native_snapshot.get("native_time", -1))
    planned_clock = float(planned.get("native_time", -1))
    expiry = float(planned.get("expires_at_native_time", -1))
    if not all(isfinite(x) for x in (native_clock, planned_clock, expiry)):
        raise RejectedNativeIntent("nonfinite AI intent timestamp")
    if native_clock != planned_clock or expiry <= native_clock:
        raise RejectedNativeIntent("expired or mismatched AI intent")
    if expiry - native_clock > 0.5:
        raise RejectedNativeIntent("unsafe AI intent lifespan")
    raw = planned.get("intents")
    if not isinstance(raw, list) or len(raw) != len(observations):
        raise RejectedNativeIntent("AI intents do not match native bot count")
    bots = {obs.bot_id: obs for obs in observations}
    if len(bots) != len(observations):
        raise RejectedNativeIntent("duplicate UE3 bot identifiers")
    result = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("bot_id"), str):
            raise RejectedNativeIntent("invalid AI intent envelope")
        bot_id = item["bot_id"]
        if bot_id in seen or bot_id not in bots:
            raise RejectedNativeIntent("duplicated or unverified bot controller")
        seen.add(bot_id)
        bot = bots[bot_id]
        try:
            i = Intent(
                bot_id, str(item["role"]), str(item["action"]),
                str(item["reason"]),
                item.get("target_id"),
                item.get("waypoint"),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise RejectedNativeIntent("malformed tactical command") from exc
        if i.role != bot.role:
            raise RejectedNativeIntent("native bot transformation role changed")
        if not bot.alive and i.action != "hold":
            raise RejectedNativeIntent("dead actor cannot receive actions")
        if i.action == "melee" and bot.role != "zombie":
            raise RejectedNativeIntent("human bot cannot issue zombie infection")
        if i.action == "fire" and (bot.role != "human" or bot.ammo <= 0):
            raise RejectedNativeIntent("bot cannot fire in current role or ammo state")
        if i.action in ("fire", "melee"):
            enemies = {x.actor_id: x for x in bot.enemies if x.visible}
            if i.target_id not in enemies:
                raise RejectedNativeIntent("target was not visible to this bot")
            enemy = enemies[i.target_id]
            separation = dist(bot.position, enemy.position)
            if (i.action == "melee" and separation > MELEE_REACH) or (
                i.action == "fire" and separation > SHOOT_RANGE
            ):
                raise RejectedNativeIntent("native target beyond allowed weapon range")
        if i.action == "move":
            start = graph.nearest(bot.position)
            if start is None:
                raise RejectedNativeIntent("native bot not close to a nav node")
            allowed = set(graph.edges[start][j].dest
                          for j in range(len(graph.edges[start])))
            allowed.add(start)
            if not any(
                node.node_id in allowed and node.position == tuple(i.waypoint)
                for node in graph.nodes.values()
            ):
                raise RejectedNativeIntent("next waypoint is not a validated graph neighbor")
        result.append(i.to_dict())
    if len(seen) != len(bots):
        raise RejectedNativeIntent("missing native bot decisions")
    return result
