"""Read-only time series for a genuine Bio bot that appears and disappears.

The native AFDEV loader already owns a PROCESS_VM_READ handle. We sample its
existing authoritative actor census rather than injecting UE3 functions,
changing inventory, forcing respawns, or inventing authenticated players.
Snapshots are written under gitignored repository runtime/ and survive room
TEMP cleanup. Sampling ends after two minutes or when AFDEV exits.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time

SAMPLE_OFFSETS = (
    0, 1, 2, 4, 7, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
    21, 22, 25, 30, 45, 60, 90, 120,
)


def _identifier(text):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", str(text))[:72]


class BioLifecycleRecorder:
    """Bounded passive observer: start -> samples -> final report."""

    def __init__(
        self, *, repo_root, instance_id, pid, game_info, mode_id,
        scan, read_counts, now=None, clock=None,
    ):
        if mode_id != 516 or type(pid) is not int or pid < 1:
            raise ValueError("lifecycle recorder requires an active Bio 516 PID")
        self.clock = clock or time.monotonic
        self.now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self.start = self.clock()
        self.scan = scan
        self.read_counts = read_counts
        self.index = 0
        self.previous = None
        self.finished = False
        self.tracked_pawns = set()
        dest = Path(repo_root) / "runtime" / "bio-bot-captures"
        dest.mkdir(parents=True, exist_ok=True)
        self.path = dest / (
            "BIO_LIFECYCLE_%s_PID%d_%s.json" % (
                _identifier(instance_id), pid,
                datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f"),
            )
        )
        self.record = {
            "schema": 1,
            "source": "AFDEV_PASSIVE_BIO_LIFECYCLE",
            "instance_id": str(instance_id),
            "pid": pid,
            "game_info": f"0x{game_info:08X}",
            "mode_id": mode_id,
            "created_utc": self.now(),
            "status": "monitoring",
            "sampling_seconds": list(SAMPLE_OFFSETS),
            "samples": [],
            "events": [],
            "notes": [
                "Only process memory reads; neither native UE3 calls nor bot AI control.",
                "Actor absence does not independently prove a server kick or client disconnect.",
                "A pawn with a weapon pointer does not prove usable shooting.",
            ],
        }
        self._persist()

    def _persist(self):
        path = self.path.with_suffix(".json.tmp")
        try:
            path.write_text(
                json.dumps(self.record, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(path, self.path)
        finally:
            path.unlink(missing_ok=True)

    @staticmethod
    def _condense(native, counts, elapsed):
        if not isinstance(native, dict):
            raise ValueError("invalid native actor census response")
        bots = []
        for entry in native.get("bot_controllers", [])[:4]:
            pawnptr = entry.get("pawn")
            pawns = native.get("spawn_environment", {}).get("pawn_examples", [])
            attached = next((pawn for pawn in pawns if pawn.get("pawn") == pawnptr), None)
            flags = entry.get("pri_raw_boolean_fields", {})
            bots.append({
                "controller": entry.get("controller"),
                "class": entry.get("class"),
                "pawn": pawnptr,
                "pawn_status": entry.get("pawn_status"),
                "pawn_in_actor_array": entry.get("pawn_in_active_actor_array"),
                "pri": entry.get("pri_pointer"),
                "dead": flags.get("bDead", {}).get("value"),
                "bot": flags.get("bBot", {}).get("value"),
                "equipment_count": entry.get("pri_loadout", {}).get("count"),
                "team_status": entry.get("pri_match_state", {}).get("team_status"),
                "team_index": entry.get("pri_match_state", {}).get("team_index"),
                "bag_id": entry.get("pri_match_state", {}).get("bag_id"),
                "weapon_pointer": attached.get("weapon_pointer") if attached else None,
                "weapon_class": attached.get("weapon_class") if attached else None,
                "inventory_manager_class": attached.get("inventory_manager_class") if attached else None,
                "inventory_chain_class": attached.get("inventory_chain_class") if attached else None,
                "inventory_chain_pointer": attached.get("inventory_chain_pointer") if attached else None,
                "pawn_controller": attached.get("controller_raw_pointer") if attached else None,
                "controller_lifecycle": entry.get("lifecycle"),
                "pawn_lifecycle": attached.get("lifecycle") if attached else None,
            })
        env = native.get("spawn_environment", {})
        return {
            "elapsed_s": round(elapsed, 3),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "census_status": native.get("status"),
            "census_error": native.get("reason"),
            "actor_count": native.get("actor_count"),
            "native_num_bots": counts.get("num_bots"),
            "native_num_players": counts.get("num_players"),
            "bot_controller_count": native.get("recognized_bot_controllers"),
            "possessed_bot_pawns": native.get("possessed_bot_pawns"),
            "all_pawn_count": env.get("pawn_actor_count"),
            "unpossessed_pawn_count": env.get("unpossessed_pawn_count"),
            "bot_controllers": bots,
            "bio_player_controllers": [
                {
                    "controller": row.get("controller"),
                    "class": row.get("class"),
                    "pawn": row.get("pawn"),
                    "has_player_replication_info": row.get(
                        "has_player_replication_info"
                    ),
                    "has_session_player_object": row.get(
                        "has_session_player_object"
                    ),
                    "waiting_for_client_load_complete": row.get(
                        "waiting_for_client_load_complete"
                    ),
                    "team_index": (row.get("pri_match_state") or {}).get(
                        "team_index"
                    ),
                    "team_status": (row.get("pri_match_state") or {}).get(
                        "team_status"
                    ),
                    "bag_id": (row.get("pri_match_state") or {}).get("bag_id"),
                    "equipment_status": (row.get("pri_equipment") or {}).get("status"),
                    "equipped_item_count": (row.get("pri_equipment") or {}).get("count"),
                    "lifecycle": row.get("lifecycle"),
                }
                for row in native.get("bio_player_controllers", [])[:16]
            ],
        }

    def _events(self, previous, current):
        if previous is None:
            return []
        if previous.get("census_status") != "native_actor_census_completed":
            return []
        if current.get("census_status") != "native_actor_census_completed":
            return []
        event_types = []
        p = {b["controller"]: b for b in previous["bot_controllers"]}
        c = {b["controller"]: b for b in current["bot_controllers"]}
        for controller in sorted(p.keys() - c.keys()):
            event_types.append(("controller_disappeared", controller))
        for controller in sorted(c.keys() - p.keys()):
            event_types.append(("controller_appeared", controller))
        for controller in sorted(p.keys() & c.keys()):
            before, after = p[controller], c[controller]
            for field, name in [
                ("pawn", "pawn_pointer_changed"),
                ("dead", "pri_dead_flag_changed"),
                ("weapon_pointer", "weapon_pointer_changed"),
                ("inventory_manager_class", "inventory_manager_changed"),
                ("inventory_chain_pointer", "inventory_chain_changed"),
                ("pawn_in_actor_array", "pawn_actor_membership_changed"),
                ("controller_lifecycle", "controller_lifecycle_changed"),
                ("pawn_lifecycle", "pawn_lifecycle_changed"),
                ("team_index", "pri_team_index_changed"),
                ("team_status", "pri_team_state_changed"),
                ("bag_id", "pri_bag_id_changed"),
            ]:
                if before.get(field) != after.get(field):
                    event_types.append((name, controller))
        for ptr in sorted(set(previous.get("tracked_pawns", {})) |
                          set(current.get("tracked_pawns", {}))):
            prior = previous.get("tracked_pawns", {}).get(ptr)
            latest = current.get("tracked_pawns", {}).get(ptr)
            if prior is not None and latest is None:
                event_types.append(("tracked_pawn_disappeared", ptr))
            elif prior is None and latest is not None:
                event_types.append(("tracked_pawn_appeared", ptr))
            elif prior is not None and latest is not None:
                for field, event in (
                    ("health", "tracked_pawn_health_changed"),
                    ("controller", "tracked_pawn_owner_changed"),
                    ("lifecycle", "tracked_pawn_lifecycle_changed"),
                    ("weapon_class", "tracked_pawn_weapon_changed"),
                    ("inventory_chain_pointer", "tracked_pawn_inventory_chain_changed"),
                ):
                    if prior.get(field) != latest.get(field):
                        event_types.append((event, ptr))
        # Also watch the distinct Bio PlayerController family. A controller
        # spawned with GameInfo.SpawnPlayerController is *not* automatically
        # a legitimate connected or initialized player.
        old_pc = {
            row["controller"]: row
            for row in previous.get("bio_player_controllers", [])
            if row.get("controller")
        }
        new_pc = {
            row["controller"]: row
            for row in current.get("bio_player_controllers", [])
            if row.get("controller")
        }
        for controller in sorted(old_pc.keys() - new_pc.keys()):
            event_types.append(("bio_player_controller_disappeared", controller))
        for controller in sorted(new_pc.keys() - old_pc.keys()):
            event_types.append(("bio_player_controller_appeared", controller))
        for controller in sorted(old_pc.keys() & new_pc.keys()):
            for field, label in (
                ("pawn", "bio_controller_pawn_changed"),
                ("has_session_player_object", "bio_controller_session_changed"),
                ("waiting_for_client_load_complete", "bio_controller_loading_state_changed"),
                ("has_player_replication_info", "bio_controller_pri_changed"),
                ("team_index", "bio_controller_team_changed"),
                ("team_status", "bio_controller_team_status_changed"),
                ("bag_id", "bio_controller_bag_changed"),
                ("equipped_item_count", "bio_controller_equipment_count_changed"),
                ("lifecycle", "bio_controller_lifecycle_changed"),
            ):
                if old_pc[controller].get(field) != new_pc[controller].get(field):
                    event_types.append((label, controller))
        if previous.get("native_num_bots") != current.get("native_num_bots"):
            event_types.append(("num_bots_changed", None))
        return [
            {
                "elapsed_s": current["elapsed_s"],
                "event": name,
                "controller": controller,
            }
            for name, controller in event_types
        ]

    def poll(self):
        """Poll at most one due sample per loader iteration; no UE3 writes."""
        if self.finished or self.index >= len(SAMPLE_OFFSETS):
            return False
        elapsed = self.clock() - self.start
        if elapsed < SAMPLE_OFFSETS[self.index]:
            return False
        try:
            census = self.scan()
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            census = {
                "status": "native_actor_scan_unavailable",
                "reason": f"{type(exc).__name__}: {exc}",
            }
        try:
            counts = self.read_counts()
            if not isinstance(counts, dict):
                counts = {"error": "counter read returned invalid data"}
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            counts = {"error": f"{type(exc).__name__}: {exc}"}
        snapshot = self._condense(census, counts, elapsed)
        # Keep following the original bot Pawn identity even AFTER the
        # controlling TGTeamBot disappears. Otherwise later Pawn destruction
        # cannot be linked to the earlier controller removal.
        for bot in snapshot["bot_controllers"]:
            ptr = bot.get("pawn")
            if ptr:
                self.tracked_pawns.add(ptr)
        # Original Bio PlayerControllers created without a UPlayer should
        # also have their eventual Pawns tracked through health/death/cleanup.
        # The real human has a UPlayer and must not be mistaken for the bot.
        for controller in snapshot.get("bio_player_controllers", []):
            ptr = controller.get("pawn")
            if ptr and controller.get("has_session_player_object") is False:
                self.tracked_pawns.add(ptr)
        pawn_rows = census.get("spawn_environment", {}).get("pawn_examples", [])
        snapshot["tracked_pawns"] = {
            p["pawn"]: {
                "controller": p.get("controller_raw_pointer"),
                "class": p.get("class"),
                "weapon_class": p.get("weapon_class"),
                "inventory_manager_class": p.get("inventory_manager_class"),
                "inventory_chain_class": p.get("inventory_chain_class"),
                "inventory_chain_pointer": p.get("inventory_chain_pointer"),
                "health": (p.get("lifecycle") or {}).get("health"),
                "lifecycle": p.get("lifecycle"),
            }
            for p in pawn_rows if p.get("pawn") in self.tracked_pawns
        }
        snapshot["counts_error"] = counts.get("error")
        self.record["events"].extend(self._events(self.previous, snapshot))
        self.previous = snapshot
        self.record["samples"].append(snapshot)
        self.index += 1
        if self.index == len(SAMPLE_OFFSETS):
            self.record["status"] = "monitoring_completed"
            self.finished = True
        self._persist()
        return True

    def close(self, reason="process_exited_or_loader_stopped"):
        if self.record["status"] == "monitoring":
            self.record["status"] = str(reason)
        self.record["ended_utc"] = self.now()
        self.finished = True
        self._persist()
