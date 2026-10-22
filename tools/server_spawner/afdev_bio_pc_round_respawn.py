"""Opt-in, one-shot Bio PlayerController round-reset Pawn recovery experiment.

This is NOT an authenticated player session or an AI bot. Observe the original
Bio zombie->human round transition; after the original RestartPlayer is blocked
for a missing client, try one exact-build original base Pawn spawn/possession.
No team, login, load-complete, inventory, UObject fields or UIN are written.
"""
from __future__ import annotations

import struct
import time

# Exact headers for the original PH x86 server, not guessed ABI values.
UFUNCTION_VTABLE = 0x01A1ECE0
ORIGINAL_SCRIPT_THUNK = 0x0048DB10

try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


def _rows(census, key, field, value):
    return [row for row in census.get(key, ()) if row.get(field) == value]


class BioRoundRespawnProbe:
    """Single infection->round-reset transition, at most one native respawn."""

    def __init__(self, *, original_controller, mode_id, game_info, hproc,
                 read_u32, read_remote, census, invoke, publish=None,
                 verified_signatures=None):
        if mode_id != 516 or not (
            type(original_controller) is int
            and 0x10000 <= original_controller < 0x7FFF0000
            and original_controller % 4 == 0
        ):
            raise ValueError("only a verified Bio 516 original controller is allowed")
        self.controller = original_controller
        self.game_info, self.hproc = game_info, hproc
        self.read_u32, self.read_remote = read_u32, read_remote
        self.census, self.invoke, self.publish = census, invoke, publish
        self.verified_signatures = verified_signatures or {}
        self.saw_zombie = False
        self.reset_candidate = None
        self.attempted = False
        self.done = False
        self.state = {
            "status": "awaiting_native_infection",
            "attempted_spawn_calls": 0,
            "attempted_possess_calls": 0,
            "native_round_respawn_observed": False,
            "connected_player_created": False,
            "retail_client_verified": False,
        }

    def _checkpoint(self, status, **extras):
        self.state.update(extras, status=status)
        if self.publish:
            self.publish(dict(self.state))
        return self.state

    def _authority(self, census, *, require_human=True):
        if census.get("status") != "native_actor_census_completed":
            return None
        pcs = census.get("bio_player_controllers") or []
        key = f"0x{self.controller:08X}"
        targets = [row for row in pcs if row.get("controller") == key]
        humans = [row for row in pcs if row.get("controller") != key]
        if len(pcs) != 2 or len(targets) != 1 or len(humans) != 1:
            return None
        target, human = targets[0], humans[0]
        if (
            target.get("class") != "TGBioPlayerController"
            or target.get("has_session_player_object") is not False
            or target.get("has_player_replication_info") is not True
            or target.get("waiting_for_client_load_complete") is not True
            or target.get("lifecycle", {}).get("bDeleteMe") is not False
            or human.get("class") != "TGBioPlayerController"
            or human.get("has_session_player_object") is not True
            or human.get("has_player_replication_info") is not True
            or (require_human and not human.get("pawn"))
            or census.get("recognized_bot_controllers") != 0
            or self.read_u32(self.hproc, self.game_info + 0x240) != 1
            or self.read_u32(self.hproc, self.game_info + 0x244) != 0
        ):
            return None
        return target, human

    def poll(self):
        if self.done:
            return self.state
        try:
            before = self.census()
            if before.get("status") != "native_actor_census_completed":
                # A transient read-only census miss is not proof that the
                # original game removed a controller. Observe next tick.
                return self.state
            pair = self._authority(before)
            if pair is None:
                # A login/logout or an untrusted actor transition aborts,
                # rather than reusing an older controller or Pawn address.
                self.done = True
                return self._checkpoint("blocked_round_authority_lost")
            target, human = pair
            ptr = target.get("pawn")
            team = (target.get("pri_match_state") or {}).get("team_index")
            if not self.saw_zombie:
                zombie = _rows(
                    before.get("spawn_environment", {}),
                    "pawn_examples", "pawn", ptr
                )
                if (
                    team == 1 and len(zombie) == 1
                    and zombie[0].get("class") in (
                        "TGBioHulkZombie_Content", "TGBioTerminator_Content"
                    )
                    and zombie[0].get("controller_raw_pointer")
                    == f"0x{self.controller:08X}"
                ):
                    self.saw_zombie = True
                    return self._checkpoint(
                        "original_bio_zombie_ownership_observed",
                        infected_pawn=ptr,
                    )
                return self.state
            if ptr is not None:
                self.reset_candidate = None
                return self.state
            if team != 0:
                # Wait only for the original GameInfo reset to restore
                # the original TeamInfo, never assign an invented team.
                self.reset_candidate = None
                return self.state
            # Wait for two consecutive *fresh* read-only snapshots to
            # avoid racing the engine in the middle of ResetRoundLevel.
            candidate = (human["controller"], human["pawn"])
            if self.reset_candidate != candidate:
                self.reset_candidate = candidate
                return self._checkpoint(
                    "original_round_reset_stabilizing",
                    human_round_pawn_observed_epoch_ms=int(time.time() * 1000),
                )
            # Unique stable reset observed; do not invoke on later polls.
            self.attempted = True
            self.done = True
            return self._respawn(before, human["controller"], human["pawn"])
        except (ValueError, RuntimeError, OSError, KeyError, TypeError,
                struct.error, IndexError) as exc:
            self.done = True
            return self._checkpoint(
                "round_respawn_blocked_or_failed",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _cached_original_signature(self, key, declaring_class, name,
                                   expected_params, expected_script, expected_flags):
        """Reuse previously reflected original ABI during the round reset.

        The first Pawn probe must have checked these same UFunction properties.
        Recheck their live headers and fail closed if any bytecode or thunk
        descriptor changed. Do not scan the entire UField list again.
        """
        sig = self.verified_signatures.get(key)
        if not isinstance(sig, dict) or any((
            sig.get("declaring_class") != declaring_class,
            sig.get("name") != name,
            sig.get("parms_size") != expected_params,
            sig.get("function_flags") != expected_flags,
        )):
            raise ValueError("missing verified original " + declaring_class + "." + name)
        ptr = sig.get("function")
        if type(ptr) is not int or not 0x10000 <= ptr < 0x7FFF0000 or ptr % 4:
            raise ValueError("original cached UFunction pointer invalid")
        if (
            self.read_u32(self.hproc, ptr) != UFUNCTION_VTABLE
            or self.read_u32(self.hproc, ptr + 0x58) != expected_script
            or self.read_u32(self.hproc, ptr + 0xAC) != expected_flags
            or self.read_u32(self.hproc, ptr + 0xC8) != ORIGINAL_SCRIPT_THUNK
            or struct.unpack("<H", self.read_remote(self.hproc, ptr + 0xBE, 2))[0]
               != expected_params
        ):
            raise ValueError("original cached UFunction ABI no longer matches")
        return sig

    def _respawn(self, previous, human_controller, human_pawn):
        # Force a second fresh census immediately before the native call.
        before = self.census()
        pair = self._authority(before)
        human_rows = _rows(
            before.get("spawn_environment", {}), "pawn_examples",
            "pawn", human_pawn
        )
        if (
            pair is None
            or len(human_rows) != 1
            or human_rows[0].get("class") != "TGBioPlayerPawn_Content"
            or human_rows[0].get("controller_raw_pointer") != human_controller
            or (pair[1].get("pri_match_state") or {}).get("team_index") != 0
            or pair[0].get("pawn") is not None
            or (pair[0].get("pri_match_state") or {}).get("team_index") != 0
            or pair[1].get("controller") != human_controller
            or pair[1].get("pawn") != human_pawn
        ):
            return self._checkpoint("blocked_round_state_changed_before_spawn")
        u, name, ancestry, method = create_reflection(
            self.hproc, read_u32=self.read_u32, read_remote=self.read_remote
        )
        if name(u(self.game_info + 0x34)) != "TGBioMatch":
            return self._checkpoint("blocked_not_original_bio_gameinfo")
        starts = [
            row for row in before.get("spawn_environment", {}).get(
                "player_start_examples", []
            ) if row.get("class") == "TGBioPlayerStart"
        ]
        if not starts:
            return self._checkpoint("blocked_round_missing_bio_playerstart")
        start = int(starts[0]["actor"], 16)
        start_chain = [n for _, n in ancestry(u(start + 0x34))]
        if not start_chain or start_chain[0] != "TGBioPlayerStart" or "PlayerStart" not in start_chain:
            return self._checkpoint("blocked_round_invalid_playerstart")
        signature = self._cached_original_signature(
            "original_spawn_function", "GameInfo", "SpawnDefaultPawnFor",
            12, 286, 0x00820002,
        )
        self._checkpoint("dispatching_original_round_pawn_once",
                         attempted_spawn_calls=1)
        result = self.invoke(
            self.game_info, signature,
            struct.pack("<III", self.controller, start, 0),
            "GameInfo.SpawnDefaultPawnFor", return_offset=8,
        )
        pawn = result.get("return_value")
        if type(pawn) is not int or not 0x10000 <= pawn < 0x7FFF0000 or pawn % 4:
            return self._checkpoint("round_default_pawn_returned_null")
        after = self.census()
        pair = self._authority(after)
        p = _rows(after.get("spawn_environment", {}), "pawn_examples",
                  "pawn", f"0x{pawn:08X}")
        if (
            pair is None or len(p) != 1
            or p[0].get("class") != "TGBioPlayerPawn_Content"
            or pair[1].get("controller") != human_controller
            or pair[1].get("pawn") != human_pawn
        ):
            return self._checkpoint("round_pawn_not_authoritatively_verified")
        owner = p[0].get("controller_raw_pointer")
        target_pawn = pair[0].get("pawn")
        if owner == f"0x{self.controller:08X}" and target_pawn == f"0x{pawn:08X}":
            return self._success(after, pawn, "original_spawn")
        if owner != "0x00000000" or target_pawn is not None:
            return self._checkpoint("round_pawn_ownership_changed")
        chain = [n for _, n in ancestry(u(self.controller + 0x34))]
        if not chain or chain[0] != "TGBioPlayerController" or "TGPlayerController" not in chain:
            return self._checkpoint("blocked_round_controller_class")
        poss = self._cached_original_signature(
            "possess", "TGPlayerController", "Possess", 8, 51, 0x00020802,
        )
        fresh = self.census()
        ready = self._authority(fresh)
        current_pawn = _rows(
            fresh.get("spawn_environment", {}), "pawn_examples",
            "pawn", f"0x{pawn:08X}"
        )
        if (
            ready is None or ready[0].get("pawn") is not None
            or (ready[0].get("pri_match_state") or {}).get("team_index") != 0
            or ready[1].get("controller") != human_controller
            or ready[1].get("pawn") != human_pawn
            or len(current_pawn) != 1
            or current_pawn[0].get("controller_raw_pointer") != "0x00000000"
        ):
            return self._checkpoint("blocked_round_authority_changed_before_possess")
        self._checkpoint("dispatching_original_round_possess_once",
                         attempted_possess_calls=1)
        self.invoke(
            self.controller, poss, struct.pack("<II", pawn, 0),
            "TGPlayerController.Possess",
        )
        finished = self.census()
        check = self._authority(finished)
        pawns = _rows(finished.get("spawn_environment", {}),
                      "pawn_examples", "pawn", f"0x{pawn:08X}")
        if (
            check is not None and len(pawns) == 1
            and check[0].get("pawn") == f"0x{pawn:08X}"
            and pawns[0].get("controller_raw_pointer")
            == f"0x{self.controller:08X}"
            and check[1].get("controller") == human_controller
            and check[1].get("pawn") == human_pawn
        ):
            return self._success(finished, pawn, "original_possess")
        return self._checkpoint("round_possession_not_observed")

    def _success(self, census, pawn, source):
        rows = _rows(census.get("spawn_environment", {}),
                     "pawn_examples", "pawn", f"0x{pawn:08X}")
        verified_ms = int(time.time() * 1000)
        baseline_ms = self.state.get("human_round_pawn_observed_epoch_ms")
        return self._checkpoint(
            "native_round_bio_pawn_possessed_sessionless",
            native_round_respawn_observed=True,
            bot_round_pawn_verified_epoch_ms=verified_ms,
            round_pawn_verification_lag_ms=(
                verified_ms - baseline_ms if baseline_ms is not None else None
            ),
            still_waiting_for_client=True,
            pawn=f"0x{pawn:08X}",
            possession_source=source,
            weapon_class=rows[0].get("weapon_class") if rows else None,
            native_weapon_observed=bool(rows and rows[0].get("weapon_pointer")),
        )

