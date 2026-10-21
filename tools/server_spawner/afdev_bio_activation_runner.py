"""One-shot, opt-in original UE3 Bio Pawn spawn/possession experiment.

This module orchestrates verified native calls, but has *no* Win32 execution
functions itself. The loader supplies a game-thread invoker with strict ABI
preflight. Never retry a failed spawn or fake UE3 actor class pointers.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import (
        preflight_base_spawn, preflight_bot_possess,
    )
except ImportError:
    from afdev_bio_pawn_activation import (
        preflight_base_spawn, preflight_bot_possess,
    )


def run_one_bio_pawn_activation(*, mode_id, game_info, hproc, read_u32,
                                read_remote, census, invoke, publish=None):
    """Request one base GameInfo pawn followed by inherited UTBot possession.

    Only the original one-bot / Bio mode 516 setup is accepted. Input
    observations are revalidated at every stage; a returned UObject must
    exist in the actor census before it can become a possession argument.
    """
    report = {
        "status": "not_started",
        "confirmed_spawned_bots": 0,
        "retail_client_verified": False,
        "attempted_spawn_calls": 0,
        "attempted_possess_calls": 0,
    }

    def checkpoint(status, **data):
        report.update(data)
        report["status"] = status
        if publish:
            publish(dict(report))
        return report

    if type(mode_id) is not int or mode_id != 516:
        return checkpoint("blocked_mode_not_516")
    if type(game_info) is not int or not 0x10000 <= game_info < 0x7FFF0000:
        return checkpoint("blocked_no_authoritative_gameinfo")

    try:
        before = census()
        bots = before.get("bot_controllers", [])
        if (
            before.get("status") != "native_actor_census_completed"
            or before.get("recognized_bot_controllers") != 1
            or before.get("possessed_bot_pawns") != 0
            or len(bots) != 1
            or bots[0].get("class") != "TGTeamBot"
            or bots[0].get("pawn_status") != "not_possessed"
            or bots[0].get("pri_class") != "TGBioPlayerReplicationInfo"
            or bots[0].get("pri_raw_boolean_fields", {}).get("bBot", {}).get("value") is not True
            or bots[0].get("pri_raw_boolean_fields", {}).get("bOnlySpectator", {}).get("value") is not False
            or bots[0].get("is_bio_player_controller_subclass") is not False
            or "UTBot" not in bots[0].get("controller_class_chain", [])
            or read_u32(hproc, game_info + 0x244) != 1
        ):
            return checkpoint("blocked_unverified_stock_bot", census_before=before)
        bot = int(bots[0]["controller"], 16)
        env = before.get("spawn_environment", {})
        start_candidates = [
            a for a in env.get("player_start_examples", [])
            if a.get("class") == "TGBioPlayerStart"
        ]
        if not start_candidates or env.get("player_start_count", 0) < 1:
            return checkpoint("blocked_no_verified_bio_playerstart")
        start = int(start_candidates[0]["actor"], 16)
        signature = preflight_base_spawn(
            hproc, game_info, bot, start,
            read_u32=read_u32, read_remote=read_remote,
        )
        checkpoint(
            "base_spawn_preflight_passed",
            bot_controller=f"0x{bot:08X}",
            start_actor=f"0x{start:08X}",
            spawn_signature=signature["signature"],
        )
        checkpoint("dispatching_one_original_base_spawn", attempted_spawn_calls=1)
        spawn = invoke(
            game_info, signature["signature"],
            struct.pack("<III", bot, start, 0),
            "GameInfo.SpawnDefaultPawnFor", return_offset=8,
        )
        spawn_ptr = spawn.get("return_value")
        if type(spawn_ptr) is not int or spawn_ptr < 0x10000 or spawn_ptr >= 0x7FFF0000 or spawn_ptr % 4:
            return checkpoint(
                "base_spawn_returned_no_pawn", spawn_return=spawn,
            )
        checkpoint("native_spawn_returned_unverified", spawn_return=spawn)
        after_spawn = census()
        matching = [
            p for p in after_spawn.get("spawn_environment", {}).get("pawn_examples", [])
            if p.get("pawn") == f"0x{spawn_ptr:08X}"
            and p.get("class") == "TGBioPlayerPawn_Content"
        ]
        if (
            after_spawn.get("status") != "native_actor_census_completed"
            or len(matching) != 1
            or after_spawn.get("spawn_environment", {}).get("pawn_actor_count", 0)
               <= before.get("spawn_environment", {}).get("pawn_actor_count", 0)
        ):
            return checkpoint(
                "spawn_pawn_not_authoritatively_verified", after_spawn=after_spawn
            )
        # The original GameInfo script may have completed native
        # possession by itself. If so, never issue another Possess call.
        owner = matching[0].get("controller_raw_pointer")
        already = [
            entry for entry in after_spawn.get("bot_controllers", [])
            if entry.get("controller") == f"0x{bot:08X}"
            and entry.get("pawn") == f"0x{spawn_ptr:08X}"
        ]
        if owner == f"0x{bot:08X}" and len(already) == 1:
            return checkpoint(
                "native_pawn_possession_observed_client_unverified",
                after_spawn=after_spawn,
                observed_native_bot_pawn=True,
                possession_source="original_base_gameinfo",
            )
        if owner != "0x00000000":
            return checkpoint(
                "spawned_pawn_owned_by_unexpected_controller",
                pawn_owner=owner,
                after_spawn=after_spawn,
            )
        possession = preflight_bot_possess(
            hproc, bot, spawn_ptr, read_u32=read_u32, read_remote=read_remote,
        )
        checkpoint("bot_possess_preflight_passed", possession_signature=possession["signature"])
        checkpoint("dispatching_one_original_utbot_possess", attempted_possess_calls=1)
        possess = invoke(
            bot, possession["signature"],
            struct.pack("<II", spawn_ptr, 0),
            "UTBot.Possess",
        )
        checkpoint("native_possess_returned_unverified", possess_return=possess)
        after_possess = census()
        matching_bot = [
            b for b in after_possess.get("bot_controllers", [])
            if b.get("controller") == f"0x{bot:08X}"
        ]
        controlled = (
            after_possess.get("status") == "native_actor_census_completed"
            and len(matching_bot) == 1
            and matching_bot[0].get("pawn") == f"0x{spawn_ptr:08X}"
        )
        # Retail-client movement, hit registration and infection still need
        # independent live verification; never mark confirmed_spawned_bots=1.
        return checkpoint(
            "native_pawn_possession_observed_client_unverified"
            if controlled else "possession_not_observed",
            after_possess=after_possess,
            observed_native_bot_pawn=controlled,
        )
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        return checkpoint(
            "native_activation_blocked_or_failed",
            error=f"{type(exc).__name__}: {exc}",
        )
