"""One-shot original Bio mutant revival when a sessionless Terminator dies.

The stock zombie death path requests respawn but TGPlayerController refuses
because the synthetic Bio controller has no UPlayer/client-loading ack.
This opt-in experiment waits until the ORIGINAL game has finished destroying
the dead Terminator, then calls original TGBioMatch.SpawnDefaultPawnFor once.
No connection, team, loading flag, account, or inventory pointers are forged.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


def _pawn(census, address):
    return [x for x in (census.get("spawn_environment") or {}).get(
        "pawn_examples", []) if x.get("pawn") == address]


class BioZombieReviveProbe:
    """At most one Terminator death/revival; never run during round reset."""

    def __init__(self, *, controller, game_info, hproc, read_u32,
                 read_remote, census, invoke, publish=None):
        if (type(controller) is not int or
                not 0x10000 <= controller < 0x7FFF0000 or controller % 4):
            raise ValueError("invalid original Bio controller")
        self.controller, self.game_info, self.hproc = controller, game_info, hproc
        self.read_u32, self.read_remote = read_u32, read_remote
        self.census, self.invoke, self.publish = census, invoke, publish
        self.zombie_seen = False
        self.reset_candidate = None
        self.original_human = None
        self.finished = False
        self.report = {
            "status": "awaiting_original_terminator",
            "attempted_spawn_calls": 0,
            "attempted_possess_calls": 0,
            "native_zombie_revived": False,
            "session_created": False,
        }

    def _mark(self, status, **extra):
        self.report.update(extra, status=status)
        if self.publish:
            self.publish(dict(self.report))
        return self.report

    def _pair(self, snap):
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
            or (bot.get("pri_match_state") or {}).get("team_index") != 1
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
                self.finished = True
                return self._mark("blocked_original_zombie_match_state_changed")
            bot, human = pair
            pc_pawn = bot.get("pawn")
            if not self.zombie_seen:
                candidates = _pawn(snap, pc_pawn)
                if (
                    len(candidates) == 1
                    and candidates[0].get("class") == "TGBioTerminator_Content"
                    and candidates[0].get("controller_raw_pointer")
                       == f"0x{self.controller:08X}"
                ):
                    self.zombie_seen = True
                    self.original_human = human["controller"]
                    return self._mark(
                        "original_terminator_alive",
                        original_terminator_pawn=pc_pawn,
                    )
                return self.report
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
            return self._revive(human["controller"], human["pawn"])
        except (ValueError, RuntimeError, OSError, KeyError, TypeError,
                IndexError, struct.error) as exc:
            self.finished = True
            return self._mark(
                "original_zombie_revive_blocked_or_failed",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _revive(self, human_controller, human_pawn):
        before = self.census()
        pair = self._pair(before)
        if (
            pair is None or pair[0].get("pawn") is not None
            or pair[1].get("controller") != human_controller
            or pair[1].get("pawn") != human_pawn
        ):
            return self._mark("blocked_zombie_death_authority_changed")
        u, name, ancestry, method = create_reflection(
            self.hproc, read_u32=self.read_u32, read_remote=self.read_remote
        )
        if name(u(self.game_info + 0x34)) != "TGBioMatch":
            return self._mark("blocked_wrong_bio_match")
        starts = [
            x for x in (before.get("spawn_environment") or {}).get(
                "player_start_examples", [])
            if x.get("class") == "TGBioZombieStart"
        ]
        if not starts:
            return self._mark("blocked_original_zombie_start_missing")
        start = int(starts[0]["actor"], 16)
        if not 0x10000 <= start < 0x7FFF0000 or start % 4:
            return self._mark("blocked_bad_original_zombie_start")
        start_chain = [n for _, n in ancestry(u(start + 0x34))]
        if not start_chain or start_chain[0] != "TGBioZombieStart" or "PlayerStart" not in start_chain:
            return self._mark("blocked_zombie_start_not_a_playerstart")
        signature = method(
            self.game_info, "TGBioMatch", "SpawnDefaultPawnFor",
            parms_size=12, script_len=2014, flags=0x00820002,
            params=[
                ("NewPlayer", "ObjectProperty", 0, 4, 1, False),
                ("StartSpot", "ObjectProperty", 4, 4, 1, False),
                ("ReturnValue", "ObjectProperty", 8, 4, 1, True),
            ],
        )
        now = self.census()
        still = self._pair(now)
        if (
            still is None or still[0].get("pawn") is not None
            or still[1].get("controller") != human_controller
            or still[1].get("pawn") != human_pawn
        ):
            return self._mark("blocked_zombie_authority_changed_before_dispatch")
        self._mark("dispatching_original_bio_zombie_spawn_once",
                   attempted_spawn_calls=1)
        result = self.invoke(
            self.game_info, signature,
            struct.pack("<III", self.controller, start, 0),
            "TGBioMatch.SpawnDefaultPawnFor", return_offset=8,
        )
        pawn = result.get("return_value")
        if type(pawn) is not int or not 0x10000 <= pawn < 0x7FFF0000 or pawn % 4:
            return self._mark("original_zombie_spawn_returned_null")
        pawn_chain = [n for _, n in ancestry(u(pawn + 0x34))]
        if "TGBioZombiePawn" not in pawn_chain:
            # Do not possess a human or an unexpected actor on team 1.
            return self._mark(
                "original_spawn_returned_non_zombie_actor",
                spawned_class=pawn_chain[0] if pawn_chain else None,
            )
        after = self.census()
        pair = self._pair(after)
        pawns = _pawn(after, f"0x{pawn:08X}")
        if (
            pair is None or len(pawns) != 1
            or pair[1].get("controller") != human_controller
            or pair[1].get("pawn") != human_pawn
        ):
            return self._mark("zombie_pawn_not_authoritatively_verified")
        if (
            pair[0].get("pawn") == f"0x{pawn:08X}"
            and pawns[0].get("controller_raw_pointer")
               == f"0x{self.controller:08X}"
        ):
            return self._success(pawn, pawns[0], "original_spawn")
        if pair[0].get("pawn") is not None or pawns[0].get("controller_raw_pointer") != "0x00000000":
            return self._mark("original_zombie_owner_not_unclaimed")
        # Original Possess from the same class as the first-stage Bio Pawn.
        possess = method(
            self.controller, "TGPlayerController", "Possess",
            parms_size=8, script_len=51, flags=0x00020802,
            params=[
                ("inPawn", "ObjectProperty", 0, 4, 1, False),
                ("bVehicleTransition", "BoolProperty", 4, 4, 1, False),
            ],
        )
        last = self.census()
        valid = self._pair(last)
        unclaimed = _pawn(last, f"0x{pawn:08X}")
        if (
            valid is None or valid[0].get("pawn") is not None
            or len(unclaimed) != 1
            or unclaimed[0].get("controller_raw_pointer") != "0x00000000"
            or valid[1].get("controller") != human_controller
            or valid[1].get("pawn") != human_pawn
        ):
            return self._mark("blocked_zombie_authority_changed_before_possess")
        self._mark("dispatching_original_zombie_possess_once",
                   attempted_possess_calls=1)
        self.invoke(
            self.controller, possess, struct.pack("<II", pawn, 0),
            "TGPlayerController.Possess",
        )
        final = self.census()
        pair = self._pair(final)
        rows = _pawn(final, f"0x{pawn:08X}")
        if (
            pair is not None and len(rows) == 1
            and pair[0].get("pawn") == f"0x{pawn:08X}"
            and rows[0].get("controller_raw_pointer")
               == f"0x{self.controller:08X}"
            and pair[1].get("controller") == human_controller
            and pair[1].get("pawn") == human_pawn
        ):
            return self._success(pawn, rows[0], "original_possess")
        return self._mark("original_zombie_possession_not_observed")

    def _success(self, pawn, row, source):
        return self._mark(
            "original_mutant_revived_sessionless",
            native_zombie_revived=True,
            revived_pawn=f"0x{pawn:08X}",
            revived_class=row.get("class"),
            original_possession_source=source,
            zombie_weapon_class=row.get("weapon_class"),
            zombie_weapon_observed=bool(row.get("weapon_pointer")),
            client_loading_completed=False,
        )
