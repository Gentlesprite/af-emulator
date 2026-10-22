"""EXPERIMENTAL original base GameInfo.RestartPlayer for server-owned Bio NPC.

Unlike directly spawning/possessing a mutant Pawn, UE3 GameInfo.RestartPlayer
performs the original restart lifecycle (start selection, possession, player
defaults, equipment hooks). This does NOT claim equivalence to the Bio match's
full override; it is one opt-in original-engine experiment and may be unsafe.
No fake client load, UPlayer, TeamInfo, login, HUD, direct property writes, or
manual zombie actor construction. One dispatch maximum after original death.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


def attempt_original_base_zombie_restart(probe, human_controller, human_pawn):
    """PID11812 disproved base-only restart; never repeat partial mutants."""
    return probe._mark(
        "blocked_base_only_restart_proven_incomplete",
        native_zombie_revived=False, attempted_spawn_calls=0,
        attempted_possess_calls=0, attempted_bio_init_calls=0,
    )


def attempt_original_bio_zombie_restart(probe, human_controller, human_pawn):
    """Called once from the verified native mutant-death observer, not a loop."""
    def mark(status, **facts):
        return probe._mark(status, **facts)

    try:
        before = probe.census()
        pair = probe._pair(before)
        original = probe.original_mutant_profile or {}
        if (
            pair is None
            or pair[0].get("pawn") is not None
            or pair[1].get("controller") != human_controller
            or pair[1].get("pawn") != human_pawn
            or pair[0].get("has_session_player_object") is not False
            or not original.get("pawn")
            or original.get("class") not in (
                "TGBioTerminator_Content", "TGBioHulkZombie_Content"
            )
            or (original.get("health") or 0) <= 100
            or not str(original.get("weapon_class") or "").startswith(
                "TGBioWeap_"
            )
            or not str(original.get("inventory_chain_class") or "").startswith(
                "TGBioWeap_"
            )
        ):
            return mark("blocked_original_mutant_restart_authority_or_profile")
        u, name, ancestry, method = create_reflection(
            probe.hproc, read_u32=probe.read_u32,
            read_remote=probe.read_remote,
        )
        if name(u(probe.game_info + 0x34)) != "TGBioMatch":
            return mark("blocked_original_mutant_game_class")
        controller_chain = [
            label for _, label in ancestry(u(probe.controller + 0x34))
        ]
        if (
            not controller_chain
            or controller_chain[0] != "TGBioPlayerController"
            or "Controller" not in controller_chain
        ):
            return mark("blocked_original_mutant_controller_ancestry")
        # Original non-network GameInfo base implementation, *not*
        # TGGame.RestartPlayer (which rejects our sessionless controller).
        restart_fn = method(
            probe.game_info, "GameInfo", "RestartPlayer",
            parms_size=4, script_len=1951, flags=0x00020002,
            params=[
                ("NewPlayer", "ObjectProperty", 0, 4, 1, False),
            ],
        )
        # Resolve BOTH functions before creating anything. The Bio override
        # calls the loading-gated parent, then separately initializes an
        # already owned Team1 mutant. No guessed TurnToZombie parameters.
        bio_restart_fn = method(
            probe.game_info, "TGBioMatch", "RestartPlayer",
            parms_size=4, script_len=1204, flags=0x00820002,
            params=[("NewPlayer", "ObjectProperty", 0, 4, 1, False)],
        )
        last = probe.census()
        ready = probe._pair(last)
        if (
            ready is None
            or ready[0].get("pawn") is not None
            or ready[1].get("controller") != human_controller
            or ready[1].get("pawn") != human_pawn
            or probe.read_u32(probe.hproc, probe.game_info + 0x240) != 1
            or probe.read_u32(probe.hproc, probe.game_info + 0x244) != 0
        ):
            return mark("blocked_mutant_restart_authority_changed")
        mark(
            "dispatching_original_gameinfo_restart_once",
            attempted_spawn_calls=1,
            attempted_possess_calls=0,
            original_function="GameInfo.RestartPlayer",
            original_function_params=4,
            experimental_base_restart=True,
        )
        result = probe.invoke(
            probe.game_info, restart_fn,
            struct.pack("<I", probe.controller),
            "GameInfo.RestartPlayer",
        )
        finished = probe.census()
        new_pair = probe._pair(finished)
        if new_pair is None:
            return mark(
                "original_gameinfo_restart_authority_unverified",
                original_dispatch=result,
            )
        bot, human = new_pair
        new_pawn = bot.get("pawn")
        pawns = [
            entry for entry in (
                finished.get("spawn_environment") or {}
            ).get("pawn_examples", [])
            if entry.get("pawn") == new_pawn
        ]
        if not new_pawn or len(pawns) != 1:
            return mark(
                "original_gameinfo_restart_returned_no_owned_mutant",
                original_dispatch=result,
            )
        pawn = pawns[0]
        if (
            pawn.get("class") != original.get("class")
            or new_pawn == original.get("pawn")
            or pawn.get("controller_raw_pointer") != f"0x{probe.controller:08X}"
            or human.get("controller") != human_controller
            or human.get("pawn") != human_pawn
        ):
            return mark("blocked_bio_init_pawn_or_human_changed", original_dispatch=result)
        fresh = probe.census()
        ready = probe._pair(fresh)
        owned = [p for p in (fresh.get("spawn_environment") or {}).get("pawn_examples", [])
                 if p.get("pawn") == new_pawn]
        if (ready is None or ready[0].get("pawn") != new_pawn
                or ready[1].get("controller") != human_controller
                or ready[1].get("pawn") != human_pawn
                or len(owned) != 1
                or owned[0].get("class") != original.get("class")
                or owned[0].get("controller_raw_pointer") != f"0x{probe.controller:08X}"
                or (owned[0].get("lifecycle") or {}).get("bDeleteMe") is not False
                or (owned[0].get("lifecycle") or {}).get("bTearOff") is not False):
            return mark("blocked_bio_init_authority_changed", original_dispatch=result)
        mark("dispatching_original_bio_restart_initialization_once",
             attempted_bio_init_calls=1, original_dispatch=result,
             original_bio_function="TGBioMatch.RestartPlayer")
        bio_result = probe.invoke(
            probe.game_info, bio_restart_fn,
            struct.pack("<I", probe.controller), "TGBioMatch.RestartPlayer",
        )
        finished = probe.census()
        new_pair = probe._pair(finished)
        if new_pair is None or new_pair[0].get("pawn") != new_pawn:
            return mark("original_bio_restart_ownership_changed",
                        original_dispatch=result, original_bio_dispatch=bio_result)
        bot, human = new_pair
        pawns = [p for p in (finished.get("spawn_environment") or {}).get("pawn_examples", [])
                 if p.get("pawn") == new_pawn]
        if len(pawns) != 1:
            return mark("original_bio_restart_pawn_not_observed",
                        original_dispatch=result, original_bio_dispatch=bio_result)
        pawn = pawns[0]
        health = (pawn.get("lifecycle") or {}).get("health")
        actual_weapon = pawn.get("weapon_class")
        chain = pawn.get("inventory_chain_class")
        verified = bool(
            pawn.get("controller_raw_pointer")
                == f"0x{probe.controller:08X}"
            and pawn.get("class") == original.get("class")
            and isinstance(health, (int, float))
            and health > 100
            and isinstance(actual_weapon, str)
            and actual_weapon.startswith("TGBioWeap_")
            and actual_weapon.endswith("Claw_Content")
            and chain == actual_weapon
            and bool(pawn.get("weapon_pointer"))
            and bool(pawn.get("inventory_chain_pointer"))
            and (bot.get("pri_match_state") or {}).get("team_index") == 1
            and bot.get("has_session_player_object") is False
            and human.get("controller") == human_controller
            and human.get("pawn") == human_pawn
            and human.get("has_session_player_object") is True
            and probe.read_u32(probe.hproc, probe.game_info + 0x240) == 1
            and probe.read_u32(probe.hproc, probe.game_info + 0x244) == 0
        )
        # An incomplete 100HP/clawless Pawn is NEVER considered success.
        # No second dispatch, attempted cleanup, or direct engine write.
        return mark(
            "original_bio_restart_full_mutant_verified"
            if verified else "original_bio_restart_incomplete_mutant",
            native_zombie_revived=verified,
            revived_pawn=new_pawn,
            revived_class=pawn.get("class"),
            revived_health=health,
            revived_weapon=actual_weapon,
            revived_inventory_class=chain,
            original_dispatch=result,
            original_bio_dispatch=bio_result,
        )
    except (
        ValueError, OSError, RuntimeError, TypeError, KeyError,
        IndexError, struct.error
    ) as exc:
        return mark(
            "original_base_restart_failed_or_blocked",
            error=f"{type(exc).__name__}: {exc}",
        )

