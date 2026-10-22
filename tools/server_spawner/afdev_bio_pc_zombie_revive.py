"""Read-only Bio mutant death/respawn lifecycle guard for sessionless NPCs.

The original TGGame.RestartPlayer requires an authentic completed client load.
Native TGBioMatch.SpawnDefaultPawnFor+Possess alone leaves Terminator at 100 HP
without a claw or complete Bio initialization (PID 2184); so those native
calls are deliberately DISABLED until a verified full restart path exists.
Never fabricate UPlayer/UID or write engine fields to bypass the handshake.
"""
from __future__ import annotations

import struct

# Genuine original zombie Pawns observed in the Bio 516 game mode. An
# arbitrary Pawn inheriting TGBioZombiePawn is not enough evidence to claim
# that the original infection lifecycle completed.
KNOWN_MUTANT_PAWN_CLASSES = frozenset({
    "TGBioTerminator_Content",
    "TGBioHulkZombie_Content",
})

def _pawn(census, address):
    return [x for x in (census.get("spawn_environment") or {}).get(
        "pawn_examples", []) if x.get("pawn") == address]


class BioZombieReviveProbe:
    """Observe one original Bio mutant death; never issue partial spawn calls."""

    def __init__(self, *, controller, game_info, hproc, read_u32,
                 read_remote, census, invoke, publish=None,
                 restart_strategy=None):
        if (type(controller) is not int or
                not 0x10000 <= controller < 0x7FFF0000 or controller % 4):
            raise ValueError("invalid original Bio controller")
        self.controller, self.game_info, self.hproc = controller, game_info, hproc
        self.read_u32, self.read_remote = read_u32, read_remote
        self.census, self.invoke, self.publish = census, invoke, publish
        # Default remains read-only. A deliberate separate opt-in may supply
        # exactly one fully verified original-engine base restart experiment.
        self.restart_strategy = restart_strategy
        self.zombie_seen = False
        self.reset_candidate = None
        self.original_human = None
        self.original_mutant_profile = None
        self.finished = False
        self.report = {
            "status": "awaiting_original_mutant",
            "attempted_spawn_calls": 0,
            "attempted_possess_calls": 0,
            "native_zombie_revived": False,
            "session_created": False,
            "partial_native_mutant_spawn_disabled": True,
            "experimental_original_base_restart_armed": (
                restart_strategy is not None
            ),
        }

    def _mark(self, status, **extra):
        self.report.update(extra, status=status)
        if self.publish:
            self.publish(dict(self.report))
        return self.report

    def _pair(self, snap, *, bot_team=1):
        if snap.get("status") != "native_actor_census_completed":
            return None
        rows = snap.get("bio_player_controllers") or []
        pc = f"0x{self.controller:08X}"
        ours = [p for p in rows if p.get("controller") == pc]
        humans = [p for p in rows if p.get("controller") != pc]
        if len(rows) != 2 or len(ours) != 1 or len(humans) != 1:
            return None
        bot, human = ours[0], humans[0]
        if (
            bot.get("class") != "TGBioPlayerController"
            or bot.get("has_session_player_object") is not False
            or bot.get("has_player_replication_info") is not True
            or bot.get("waiting_for_client_load_complete") is not True
            or bot.get("lifecycle", {}).get("bDeleteMe") is not False
            or (bot.get("pri_match_state") or {}).get("team_index") != bot_team
            or human.get("class") != "TGBioPlayerController"
            or human.get("has_session_player_object") is not True
            or human.get("has_player_replication_info") is not True
            or (human.get("pri_match_state") or {}).get("team_index") != 0
            or not human.get("pawn")
            or snap.get("recognized_bot_controllers") != 0
            or self.read_u32(self.hproc, self.game_info + 0x240) != 1
            or self.read_u32(self.hproc, self.game_info + 0x244) != 0
        ):
            return None
        return bot, human

    def observe_original_mutant(self, snap):
        """Consume a fresh census for profile evidence only; NEVER dispatch."""
        if self.finished or self.zombie_seen:
            return self.report
        pair = self._pair(snap)
        if pair is None:
            return self.report
        bot, human = pair
        pc_pawn = bot.get("pawn")
        candidates = _pawn(snap, pc_pawn)
        if (
            len(candidates) == 1
            and candidates[0].get("class") in KNOWN_MUTANT_PAWN_CLASSES
            and (candidates[0].get("lifecycle") or {}).get("health", 0) > 100
            and str(candidates[0].get("weapon_class") or "").endswith("Claw_Content")
            and candidates[0].get("inventory_chain_class") == candidates[0].get("weapon_class")
            and candidates[0].get("controller_raw_pointer")
               == f"0x{self.controller:08X}"
        ):
            self.zombie_seen = True
            self.original_human = human["controller"]
            original = candidates[0]
            self.original_mutant_profile = {
                "pawn": pc_pawn,
                "class": original.get("class"),
                "health": (original.get("lifecycle") or {}).get("health"),
                "weapon_class": original.get("weapon_class"),
                "inventory_chain_class": original.get("inventory_chain_class"),
                "location": original.get("location"),
                "team_index": (bot.get("pri_match_state") or {}).get("team_index"),
                "sessionless_controller": bot.get("has_session_player_object") is False,
            }
            return self._mark(
                "original_bio_mutant_alive",
                original_mutant_pawn=pc_pawn,
                original_mutant_profile=self.original_mutant_profile,
            )
        return self.report

    def poll(self):
        if self.finished:
            return self.report
        try:
            snap = self.census()
            if snap.get("status") != "native_actor_census_completed":
                return self.report  # transient unreadable frame, not a death
            pair = self._pair(snap)
            if pair is None:
                # Before an actual Terminator appears, team 0 is normal.
                if not self.zombie_seen:
                    return self.report
                # An original round reset returns the same sessionless PC
                # to Team0. Keep observing so a later round's natural
                # mutation can establish a NEW original mutant profile.
                # This is observation only; finished still prevents any
                # second native restart attempt after a strategy ran.
                reset_pair = self._pair(snap, bot_team=0)
                if (reset_pair is not None
                        and reset_pair[1].get("controller") == self.original_human):
                    self.zombie_seen = False
                    self.reset_candidate = None
                    self.original_mutant_profile = None
                    return self._mark(
                        "awaiting_original_mutant_after_round_reset",
                        observed_round_resets=self.report.get("observed_round_resets", 0) + 1,
                        previous_round_mutant_pawn=self.report.get("original_mutant_pawn"),
                        original_mutant_pawn=None,
                        original_mutant_profile=None,
                    )
                self.finished = True
                return self._mark("blocked_original_zombie_match_state_changed")
            bot, human = pair
            pc_pawn = bot.get("pawn")
            if not self.zombie_seen:
                return self.observe_original_mutant(snap)
            if human.get("controller") != self.original_human:
                self.finished = True
                return self._mark("blocked_original_human_changed")
            if pc_pawn is not None:
                self.reset_candidate = None
                return self.report
            # Wait two fresh observations: the 4.5-s original death effect
            # has already completed by the time Pawn is NULL.
            candidate = (human["controller"], human["pawn"])
            if self.reset_candidate != candidate:
                self.reset_candidate = candidate
                return self._mark("original_zombie_death_stabilizing")
            self.finished = True
            if self.restart_strategy is not None:
                # At most one dispatch, only after the original death effect
                # has finished and the native Bio match still owns the zombie
                # team. The strategy MUST verify full original mutant state.
                return self.restart_strategy(
                    self, human["controller"], human["pawn"]
                )
            # PID 2184 proved the direct spawn+possess bypass is NOT a full
            # restart: revived zombie had 100 HP, no claw, and a potentially
            # unsuitable spawn point. Preserve evidence instead of creating
            # another incomplete world actor.
            return self._mark(
                "blocked_partial_zombie_spawn_requires_original_restart",
                blocker="original_restartplayer_waiting_for_client_load_complete",
                required_native_path="TGBioMatch.RestartPlayer_original_Bio_initialization",
                original_mutant_profile=self.original_mutant_profile,
                native_zombie_revived=False,
                attempted_spawn_calls=0,
                attempted_possess_calls=0,
            )
        except (ValueError, RuntimeError, OSError, KeyError, TypeError,
                IndexError, struct.error) as exc:
            self.finished = True
            return self._mark(
                "original_zombie_revive_blocked_or_failed",
                error=f"{type(exc).__name__}: {exc}",
            )


