"""Advanced tactical Bio AI planner: decisions only, never UE3 input injection.

The running Unreal server remains authoritative for perception, LOS, combat,
positions, bot team, life/death, and the human-to-infected transformation.
Python consumes only observations explicitly attributed to each native bot.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import dist, isfinite
from typing import Dict, Mapping, Optional, Sequence, Tuple

try:
    from .afdev_bio_ai_nav import NavGraph, Vec3, vector
except ImportError:
    from afdev_bio_ai_nav import NavGraph, Vec3, vector

ROLES = frozenset(("human", "zombie"))
ACTIONS = frozenset(("hold", "move", "fire", "melee"))
REACTION_SECONDS = 0.35
LAST_SEEN_SECONDS = 3.5
MELEE_REACH = 185.0
SHOOT_RANGE = 2300.0
DANGER_DISTANCE = 475.0


def _identity(value: object) -> str:
    text = str(value)
    if not text or len(text) > 80 or any(ord(c) < 33 for c in text):
        raise ValueError("invalid actor identity")
    return text


def _bounded(value: object, low: float, high: float, label: str) -> float:
    number = float(value)
    if not isfinite(number) or not low <= number <= high:
        raise ValueError("invalid " + label)
    return number


@dataclass(frozen=True)
class Contact:
    actor_id: str
    role: str
    position: Vec3
    # visible means the native LOS/perception source has proved this contact
    # visible *to this bot*. This must not be globally shared visibility.
    visible: bool = False
    threat: float = 0.0

    @classmethod
    def from_dict(cls, source: Mapping) -> "Contact":
        role = str(source["role"])
        if role not in ROLES:
            raise ValueError("unknown contact role")
        return cls(
            _identity(source["id"]), role, vector(source["position"]),
            source.get("visible") is True,
            _bounded(source.get("threat", 0), 0, 1, "threat"),
        )


@dataclass(frozen=True)
class Observation:
    bot_id: str
    role: str
    position: Vec3
    health: float
    ammo: float
    alive: bool
    under_attack: bool
    stuck: bool
    enemies: Tuple[Contact, ...]
    allies: Tuple[Contact, ...]

    @classmethod
    def from_dict(cls, raw: Mapping) -> "Observation":
        role = str(raw["role"])
        if role not in ROLES:
            raise ValueError("unknown bot role")
        enemies = tuple(Contact.from_dict(p) for p in raw.get("enemies", ()))
        allies = tuple(Contact.from_dict(p) for p in raw.get("allies", ()))
        if len(enemies) > 64 or len(allies) > 64:
            raise ValueError("excessive perceived actors")
        bot_id = _identity(raw["bot_id"])
        if any(p.actor_id == bot_id for p in enemies + allies):
            raise ValueError("bot cannot perceive itself as a separate actor")
        if len({p.actor_id for p in enemies + allies}) != len(enemies + allies):
            raise ValueError("duplicated actor identities in perception")
        if any(p.role == role for p in enemies):
            raise ValueError("enemy role does not match authoritative mutation role")
        if any(p.role != role for p in allies):
            raise ValueError("ally role does not match authoritative mutation role")
        return cls(
            bot_id, role, vector(raw["position"]),
            _bounded(raw.get("health", 1), 0, 1, "health"),
            _bounded(raw.get("ammo", 1), 0, 1, "ammo"),
            raw.get("alive") is True, raw.get("under_attack") is True,
            raw.get("stuck") is True, enemies, allies,
        )


@dataclass(frozen=True)
class Intent:
    bot_id: str
    role: str
    action: str
    reason: str
    target_id: Optional[str] = None
    waypoint: Optional[Vec3] = None

    def __post_init__(self):
        if self.action not in ACTIONS or self.role not in ROLES:
            raise ValueError("unknown tactical action or role")
        if self.target_id is not None:
            _identity(self.target_id)
        if self.waypoint is not None:
            vector(self.waypoint)
        if self.action == "move" and self.waypoint is None:
            raise ValueError("movement requires a validated navigation waypoint")
        if self.action in ("fire", "melee") and self.target_id is None:
            raise ValueError("combat intent requires a perceived target")

    def to_dict(self) -> dict:
        return {
            "bot_id": self.bot_id,
            "role": self.role,
            "action": self.action,
            "reason": self.reason,
            "target_id": self.target_id,
            "waypoint": list(self.waypoint) if self.waypoint else None,
        }


@dataclass
class _Memory:
    role: str
    last_target: Optional[str] = None
    acquired_at: float = 0.0
    last_seen: Dict[str, Tuple[Vec3, float]] = field(default_factory=dict)
    blocked_node: Optional[str] = None
    blocked_until: float = 0.0
    last_waypoint: Optional[Vec3] = None


class AdvancedBioBrain:
    """Per-room stateful planner. All times supplied by the native observer."""

    def __init__(self):
        self._round_id: Optional[str] = None
        self._clock: float = -1
        self._bots: Dict[str, _Memory] = {}

    def reset(self) -> None:
        self._bots.clear()
        self._round_id = None
        self._clock = -1

    def decide(self, *, round_id: str, now: float, bot: Observation,
               graph: NavGraph) -> Intent:
        round_id = _identity(round_id)
        now = _bounded(now, 0, 1e12, "timestamp")
        if round_id != self._round_id:
            self._bots.clear()  # no enemy memory or combat intent across rounds
            self._round_id = round_id
            self._clock = now
        if now < self._clock:
            raise ValueError("out-of-order native telemetry")
        self._clock = now
        memory = self._bots.get(bot.bot_id)
        if memory is None or memory.role != bot.role:
            memory = _Memory(role=bot.role)
            self._bots[bot.bot_id] = memory  # infection switches the AI role
        if not bot.alive:
            memory.last_target = None
            memory.last_seen.clear()
            return Intent(bot.bot_id, bot.role, "hold", "dead_wait_for_native_respawn")

        # A contact is actionable only when the native LOS observer says so.
        visible = [x for x in bot.enemies if x.visible]
        for x in visible:
            memory.last_seen[x.actor_id] = (x.position, now)
        memory.last_seen = {
            k: (pos, when) for k, (pos, when) in memory.last_seen.items()
            if now - when <= LAST_SEEN_SECONDS
        }
        if bot.stuck:
            # Replan around the current route node temporarily; do not force
            # physics, move the player directly, or continuously retry a wall.
            memory.blocked_node = (
                graph.nearest(memory.last_waypoint, 250)
                if memory.last_waypoint is not None else None
            )
            memory.blocked_until = now + 4
        blocked = (
            (memory.blocked_node,)
            if memory.blocked_node and now < memory.blocked_until else ()
        )

        def walk(goal: Vec3, reason: str, target: Optional[str] = None,
                 careful: bool = False) -> Intent:
            step = graph.next_waypoint(
                bot.position, goal, avoid_exposed=careful, blocked=blocked,
            )
            if step is None:
                return Intent(bot.bot_id, bot.role, "hold", "no_verified_route")
            memory.last_waypoint = step
            return Intent(bot.bot_id, bot.role, "move", reason, target, step)

        target = self._choose_target(bot, memory, visible, now)
        allies = [x.position for x in bot.allies if x.visible]
        if bot.role == "human":
            close = [x for x in visible if dist(x.position, bot.position) < DANGER_DISTANCE]
            threatened = bool(close) or bot.under_attack or bot.health < 0.32
            if threatened:
                threats = [x.position for x in visible]
                # Defender does not know where unseen enemies currently are.
                defensive = graph.find_defense(bot.position, threats, teammates=allies)
                if defensive is not None:
                    if dist(bot.position, defensive) > 105:
                        return walk(defensive, "retreat_to_defensible_cover", careful=True)
            if target and target.visible and bot.ammo > 0:
                if dist(bot.position, target.position) <= SHOOT_RANGE and self._reacted(memory, now):
                    return Intent(bot.bot_id, "human", "fire", "visible_infected", target.actor_id)
            if target and target.visible and bot.ammo > 0:
                return Intent(bot.bot_id, "human", "hold", "reaction_delay")
            defense = graph.find_defense(
                bot.position, [p for p, _ in memory.last_seen.values()],
                teammates=allies,
            )
            if defense is not None and dist(bot.position, defense) > 105:
                return walk(defense, "defend_cover_with_survivors", careful=True)
            return Intent(bot.bot_id, "human", "hold", "guard_position")

        # Zombies may follow last seen *positions*, never live position of an
        # enemy behind walls. Stock UE3 handles actual melee/infection rules.
        if target and target.visible:
            gap = dist(target.position, bot.position)
            if gap <= MELEE_REACH and self._reacted(memory, now):
                return Intent(bot.bot_id, "zombie", "melee", "infect_visible_survivor", target.actor_id)
            return walk(target.position, "pursue_visible_survivor", target.actor_id)
        if memory.last_target and memory.last_target in memory.last_seen:
            pos, _ = memory.last_seen[memory.last_target]
            if dist(pos, bot.position) > 120:
                return walk(pos, "search_last_seen_survivor_position")
        return Intent(bot.bot_id, "zombie", "hold", "no_recent_survivor_evidence")

    @staticmethod
    def _reacted(memory: _Memory, now: float) -> bool:
        return now - memory.acquired_at >= REACTION_SECONDS

    def _choose_target(self, bot: Observation, memory: _Memory,
                       visible: Sequence[Contact], now: float) -> Optional[Contact]:
        if not visible:
            return None
        # Target hysteresis prevents twitchy retargeting every tick. Zombies
        # prefer vulnerable isolated survivors; humans prioritize approaching
        # infected threats without perfect knowledge of other players.
        options = []
        for contact in visible:
            distance = dist(bot.position, contact.position)
            crowd = sum(
                1 for ally in bot.allies if ally.visible
                and dist(ally.position, contact.position) <= 450
            )
            bonus = (500 if contact.actor_id == memory.last_target else 0)
            if bot.role == "human":
                score = contact.threat * 350 - distance * 0.35 + bonus
            else:
                score = contact.threat * 120 - distance * 0.52 - crowd * 75 + bonus
            options.append((-score, contact.actor_id, contact))
        chosen = min(options, key=lambda v: (v[0], v[1]))[2]
        if chosen.actor_id != memory.last_target:
            memory.acquired_at = now
            memory.last_target = chosen.actor_id
        return chosen
