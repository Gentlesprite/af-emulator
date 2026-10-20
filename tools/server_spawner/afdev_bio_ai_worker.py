#!/usr/bin/env python3
"""Advanced Bio AI sidecar: transform authoritative UE3 telemetry into intents.

Only the original native AFDEV engine may spawn/control bots and apply these
intents. This worker makes no socket connections, patches or process-memory
writes. It cannot move actors until a separate verified UE3 actuator exists.

Usage: py -3.12 tools/server_spawner/afdev_bio_ai_worker.py --snapshot X --intents Y --once
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Mapping

try:
    from .afdev_bio_ai_brain import AdvancedBioBrain, Observation
    from .afdev_bio_ai_nav import NavGraph
    from .afdev_bio_ai_actuator_gate import validate_intents
except ImportError:
    from afdev_bio_ai_brain import AdvancedBioBrain, Observation
    from afdev_bio_ai_nav import NavGraph
    from afdev_bio_ai_actuator_gate import validate_intents


GAME_CLASSES = {
    516: "TGBioGame.TGBioMatch",
    521: "TGBio2Game.TGBio2Match",
}
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024
MAX_BOTS = 16


class NativeTelemetryError(ValueError):
    pass


def _validated_snapshot(data: Mapping[str, Any]) -> tuple[list[Observation], NavGraph]:
    if data.get("schema") != 1 or data.get("source") != "AFDEV_NATIVE":
        raise NativeTelemetryError("requires schema 1 authoritative AFDEV telemetry")
    if data.get("native_bot_controller_verified") is not True:
        raise NativeTelemetryError("native bot controller identity not verified")
    if type(data.get("mode_id")) is not int or data["mode_id"] not in GAME_CLASSES:
        raise NativeTelemetryError("snapshot is not a supported Bio mode")
    if data.get("game_class") != GAME_CLASSES[data["mode_id"]]:
        raise NativeTelemetryError("GameInfo does not match Bio mode")
    map_name = data.get("map")
    if not isinstance(map_name, str) or len(map_name) > 128:
        raise NativeTelemetryError("invalid map identity")
    required_prefix = "Bio2-" if data["mode_id"] == 521 else ("Bio-", "Bio2-")
    if not map_name.startswith(required_prefix):
        raise NativeTelemetryError("map is not in the Bio family")
    verified = data.get("verified_bot_ids")
    observations = data.get("bot_observations")
    if not isinstance(verified, list) or not isinstance(observations, list):
        raise NativeTelemetryError("verified identities and observations are required")
    if not 1 <= len(verified) <= MAX_BOTS or len(observations) != len(verified):
        raise NativeTelemetryError("missing or excessive native bot identities")
    if any(not isinstance(v, str) or len(v) > 80 or not v for v in verified):
        raise NativeTelemetryError("invalid controller identity")
    if len(set(verified)) != len(verified):
        raise NativeTelemetryError("duplicate native bot identity")
    if not isinstance(data.get("navigation"), dict):
        raise NativeTelemetryError("missing authoritative UE3 navigation graph")
    graph = NavGraph.from_dict(data["navigation"])
    bots = [Observation.from_dict(b) for b in observations]
    if {b.bot_id for b in bots} != set(verified):
        raise NativeTelemetryError("an observation is not a verified UE3 bot")
    return bots, graph


class BioIntentPlanner:
    """One instance per AFDEV room; never share bot memory across rooms."""

    def __init__(self):
        self.brain = AdvancedBioBrain()
        self.last_frame = -1
        self.instance_id = None

    def process(self, data: Mapping[str, Any]) -> dict:
        bots, graph = _validated_snapshot(data)
        instance = data.get("instance_id")
        if not isinstance(instance, str) or not instance or len(instance) > 128:
            raise NativeTelemetryError("missing unique native room instance")
        if type(data.get("frame")) is not int or not 0 <= data["frame"] < 2 ** 53:
            raise NativeTelemetryError("invalid native telemetry frame")
        if self.instance_id != instance:
            self.instance_id = instance
            self.last_frame = -1
            self.brain.reset()
        frame = data["frame"]
        if frame <= self.last_frame:
            raise NativeTelemetryError("duplicate or stale native telemetry frame")
        if not isinstance(data.get("round_id"), str) or not data["round_id"]:
            raise NativeTelemetryError("missing native round identity")
        native_clock = float(data["native_time"])
        # Caller must provide monotonic UE3 time, not host wall-clock time.
        intents = [
            self.brain.decide(
                round_id=data["round_id"], now=native_clock, bot=bot, graph=graph,
            ).to_dict()
            for bot in sorted(bots, key=lambda x: x.bot_id)
        ]
        proposed = {
            "schema": 1,
            "source": "AF_BIO_AI_PYTHON",
            "instance_id": instance,
            "round_id": data["round_id"],
            "frame": frame,
            "native_time": native_clock,
            "expires_at_native_time": native_clock + 0.4,
            "status": "PLANNED_NOT_APPLIED",
            "native_actuator_attached": False,
            "intents": intents,
        }
        # Fail closed before publishing anything that might be consumed by a
        # future native bridge. The *native* side must validate everything
        # again against the current actual UE3 state.
        proposed["intents"] = validate_intents(
            data, proposed, observations=bots, graph=graph
        )
        self.last_frame = frame
        return proposed


def load_snapshot(path: Path) -> dict:
    if path.stat().st_size > MAX_SNAPSHOT_BYTES:
        raise NativeTelemetryError("native telemetry snapshot exceeds 2 MiB")
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise NativeTelemetryError("native telemetry root must be a JSON object")
    return data


def publish(path: Path, snapshot: Mapping) -> None:
    """One atomic local artifact; never issue a network or game control call."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(snapshot, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--intents", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--watch", action="store_true")
    args = parser.parse_args(argv)
    worker = BioIntentPlanner()
    prior_mtime = None
    while True:
        try:
            mtime = args.snapshot.stat().st_mtime_ns
            if mtime != prior_mtime:
                source = load_snapshot(args.snapshot)
                result = worker.process(source)
                publish(args.intents, result)
                prior_mtime = mtime
                print(
                    "[AFDEV-BIO-AI] frame=%s room=%s intents=%d status=%s"
                    % (result["frame"], result["instance_id"],
                       len(result["intents"]), result["status"]),
                    flush=True,
                )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print("[AFDEV-BIO-AI] telemetry rejected: %s: %s" %
                  (type(exc).__name__, exc), file=sys.stderr, flush=True)
            if args.once:
                return 2
        if args.once:
            return 0
        time.sleep(0.2)


if __name__ == "__main__":
    raise SystemExit(main())
