"""One-shot native Bio PlayerController + Pawn experiment, without fake login.

The first-stage original GameInfo.SpawnPlayerController already created a real
TGBioPlayerController and automatically made its PRI. It cannot complete
RestartPlayer because no network UPlayer ever reported loading complete.
This separately opt-in second stage attempts a real GameInfo default Pawn
and the original TGPlayerController.Possess with strict exact-build ABI
checks. It NEVER copies the human UPlayer, changes bWaitingLoading..., UIN,
team, bag, class pointers or connection. It does not implement tactical AI.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


class BioPcPawnProbeError(ValueError):
    pass


def _observed_equipment_state(census, controller, pawn):
    """Describe original native inventory state, never invent a weapon."""
    pcs = [
        row for row in census.get("bio_player_controllers", [])
        if row.get("controller") == f"0x{controller:08X}"
    ]
    pawns = [
        row for row in census.get("spawn_environment", {}).get("pawn_examples", [])
        if row.get("pawn") == f"0x{pawn:08X}"
    ]
    if len(pcs) != 1 or len(pawns) != 1:
        return {"status": "unverified_native_pair"}
    pc, actor = pcs[0], pawns[0]
    team = pc.get("pri_match_state") or {}
    equipment = pc.get("pri_equipment") or {}
    return {
        "status": "read_only_original_equipment_state",
        "team_status": team.get("team_status"),
        "team_index": team.get("team_index"),
        "bag_id": team.get("bag_id"),
        "equipped_item_count": equipment.get("count"),
        "equipment_status": equipment.get("status"),
        "inventory_manager_class": actor.get("inventory_manager_class"),
        "inventory_chain_class": actor.get("inventory_chain_class"),
        "weapon_class": actor.get("weapon_class"),
        "native_weapon_observed": bool(actor.get("weapon_pointer")),
        "native_inventory_observed": bool(actor.get("inventory_chain_pointer")),
        "still_waiting_for_client": pc.get("waiting_for_client_load_complete"),
        "has_session_player_object": pc.get("has_session_player_object"),
    }


def run_one_bio_pc_pawn_probe(*, stage1, mode_id, game_info, hproc,
                              read_u32, read_remote, census, invoke,
                              publish=None):
    state = {
        "status": "not_started",
        "attempted_spawn_calls": 0,
        "attempted_possess_calls": 0,
        "native_pawn_possessed": False,
        "native_weapon_observed": False,
        "native_bio_player_initialized": False,
        "network_session_created": False,
        "retail_client_verified": False,
    }

    def checkpoint(status, **values):
        state.update(values, status=status)
        if publish is not None:
            publish(dict(state))
        return state

    if mode_id != 516:
        return checkpoint("blocked_not_original_bio_516")
    if stage1.get("status") != "original_bio_controller_created_with_pri_sessionless":
        return checkpoint("blocked_original_controller_not_verified")
    try:
        ptr = int(stage1["returned_controller"], 16)
        if ptr < 0x10000 or ptr >= 0x7FFF0000 or ptr % 4:
            return checkpoint("blocked_bad_bio_controller_address")
        if read_u32(hproc, game_info + 0x240) != 1 or read_u32(hproc, game_info + 0x244) != 0:
            return checkpoint("blocked_invalid_game_player_count")
        before = census()
        controllers = [
            x for x in before.get("bio_player_controllers", [])
            if x.get("controller") == f"0x{ptr:08X}"
        ]
        if (
            before.get("status") != "native_actor_census_completed"
            or len(controllers) != 1
            or len(before.get("bio_player_controllers", [])) != 2
            or before.get("recognized_bot_controllers") != 0
            or controllers[0].get("class") != "TGBioPlayerController"
            or controllers[0].get("pawn") is not None
            or not controllers[0].get("has_player_replication_info")
            or controllers[0].get("has_session_player_object")
            or controllers[0].get("waiting_for_client_load_property_reflected") is not True
        ):
            return checkpoint("blocked_invalid_unconnected_bio_controller", initial_census=before)
        # The player who authenticated at stage one must STILL be present,
        # with the same native controller and a real session/PRI/Pawn. A Bio
        # infection or logout during this delayed probe can invalidate those
        # assumptions without changing NumPlayers immediately.
        human_baseline = [
            row for row in stage1.get("post_census", {}).get("bio_player_controllers", [])
            if row.get("controller") != f"0x{ptr:08X}"
        ]
        live_humans = [
            row for row in before.get("bio_player_controllers", [])
            if row.get("controller") != f"0x{ptr:08X}"
        ]
        if (
            len(human_baseline) != 1 or len(live_humans) != 1
            or live_humans[0].get("controller") != human_baseline[0].get("controller")
            or live_humans[0].get("class") != "TGBioPlayerController"
            or (
                human_baseline[0].get("pawn") is not None
                and live_humans[0].get("pawn") != human_baseline[0].get("pawn")
            )
            or (
                human_baseline[0].get("pawn") is None
                and stage1.get("login_ahead_preparation") is not True
            )
            or not live_humans[0].get("pawn")
            or not live_humans[0].get("has_player_replication_info")
            or not live_humans[0].get("has_session_player_object")
        ):
            return checkpoint("blocked_authentic_human_no_longer_ready", initial_census=before)
        human_controller = live_humans[0]["controller"]
        human_pawn = live_humans[0]["pawn"]
        # A controller armed before the real client's load confirmation
        # may now observe its FIRST Pawn. It must be the original engine
        # human Pawn, owned by that same authenticated human controller.
        if stage1.get("login_ahead_preparation") is True:
            real_pawns = [
                x for x in before.get("spawn_environment", {}).get("pawn_examples", [])
                if x.get("pawn") == human_pawn
            ]
            if (
                len(real_pawns) != 1
                or real_pawns[0].get("class") != "TGBioPlayerPawn_Content"
                or real_pawns[0].get("controller_raw_pointer") != human_controller
                or (live_humans[0].get("pri_match_state") or {}).get("team_index") != 0
                or live_humans[0].get("waiting_for_client_load_complete") is not False
            ):
                return checkpoint("blocked_original_human_pawn_not_ready", initial_census=before)
        u, name, ancestry, method = create_reflection(
            hproc, read_u32=read_u32, read_remote=read_remote
        )
        if name(u(game_info + 0x34)) != "TGBioMatch":
            return checkpoint("blocked_wrong_game_info_class")
        # A base GameInfo function can create a Pawn without falsely
        # asserting that a non-existent client finished loading. The more
        # specific Bio override may require an initialized team and session.
        original_spawn = method(
            game_info, "GameInfo", "SpawnDefaultPawnFor",
            parms_size=12, script_len=286, flags=0x00820002,
            params=[
                ("NewPlayer", "ObjectProperty", 0, 4, 1, False),
                ("StartSpot", "ObjectProperty", 4, 4, 1, False),
                ("ReturnValue", "ObjectProperty", 8, 4, 1, True),
            ],
        )
        candidates = before.get("spawn_environment", {}).get("player_start_examples", [])
        starts = [
            x for x in candidates if x.get("class") == "TGBioPlayerStart"
        ]
        if not starts:
            return checkpoint("blocked_missing_real_bio_player_start")
        start = int(starts[0]["actor"], 16)
        start_chain = [v for _, v in ancestry(u(start + 0x34))]
        if "TGBioPlayerStart" not in start_chain or "PlayerStart" not in start_chain:
            return checkpoint("blocked_invalid_start_class")
        checkpoint(
            "bio_pc_pawn_preflight_passed", controller=f"0x{ptr:08X}",
            player_start=f"0x{start:08X}",
            original_spawn_function=original_spawn,
        )
        checkpoint("dispatching_one_original_base_gameinfo_pawn",
                   attempted_spawn_calls=1)
        spawned = invoke(
            game_info, original_spawn, struct.pack("<III", ptr, start, 0),
            "GameInfo.SpawnDefaultPawnFor", return_offset=8,
        )
        pawn = spawned.get("return_value")
        if type(pawn) is not int or pawn < 0x10000 or pawn >= 0x7FFF0000 or pawn % 4:
            return checkpoint("original_bio_pc_base_spawn_returned_null",
                              original_spawn_dispatch=spawned)
        after_spawn = census()
        pawn_rows = [
            x for x in after_spawn.get("spawn_environment", {}).get("pawn_examples", [])
            if x.get("pawn") == f"0x{pawn:08X}"
            and x.get("class") == "TGBioPlayerPawn_Content"
        ]
        if after_spawn.get("status") != "native_actor_census_completed" or len(pawn_rows) != 1:
            return checkpoint("original_spawned_pawn_not_in_actor_census",
                              spawned_pointer=f"0x{pawn:08X}",
                              after_spawn=after_spawn)
        owner = pawn_rows[0].get("controller_raw_pointer")
        observed_controller = [
            x for x in after_spawn.get("bio_player_controllers", [])
            if x.get("controller") == f"0x{ptr:08X}"
        ]
        if len(observed_controller) != 1:
            return checkpoint("bio_pc_removed_during_spawn", after_spawn=after_spawn)
        # Fail closed if the round changed while SpawnDefaultPawnFor executed.
        # In particular, NEVER Possess when the genuine human session/Pawn
        # disappeared or the target gained an unexpected network UPlayer.
        human_after = [
            row for row in after_spawn.get("bio_player_controllers", [])
            if row.get("controller") == human_controller
        ]
        if (
            len(after_spawn.get("bio_player_controllers", [])) != 2
            or len(human_after) != 1
            or human_after[0].get("pawn") != human_pawn
            or not human_after[0].get("has_player_replication_info")
            or not human_after[0].get("has_session_player_object")
            or observed_controller[0].get("has_session_player_object")
            or not observed_controller[0].get("has_player_replication_info")
            or after_spawn.get("recognized_bot_controllers") != 0
            or read_u32(hproc, game_info + 0x240) != 1
            or read_u32(hproc, game_info + 0x244) != 0
        ):
            return checkpoint("blocked_authority_changed_after_pawn_spawn", after_spawn=after_spawn)
        if owner == f"0x{ptr:08X}" and observed_controller[0].get("pawn") == f"0x{pawn:08X}":
            return checkpoint(
                "bio_pc_pawn_possession_observed_sessionless",
                native_pawn_possessed=True,
                possession_source="original_base_gameinfo",
                pawn=f"0x{pawn:08X}", after_possess=after_spawn,
                equipment_state=_observed_equipment_state(after_spawn, ptr, pawn),
                native_weapon_observed=_observed_equipment_state(
                    after_spawn, ptr, pawn
                ).get("native_weapon_observed", False),
            )
        if owner != "0x00000000":
            return checkpoint("spawned_pawn_already_has_wrong_owner",
                              original_pawn_controller=owner,
                              after_spawn=after_spawn)
        # The original TGPlayerController.Possess override has a verified
        # 8-byte ABI in the historical PH original dump. This is a real
        # PlayerController UFunction, not UTBot.Possess.
        actual_chain = [v for _, v in ancestry(u(ptr + 0x34))]
        if actual_chain[0] != "TGBioPlayerController" or "TGPlayerController" not in actual_chain:
            return checkpoint("not_original_bio_controller_hierarchy")
        pawn_chain = [v for _, v in ancestry(u(pawn + 0x34))]
        if pawn_chain[0] != "TGBioPlayerPawn_Content" or "Pawn" not in pawn_chain:
            return checkpoint("spawned_pawn_unverified_uclass")
        possess = method(
            ptr, "TGPlayerController", "Possess",
            parms_size=8, script_len=51, flags=0x00020802,
            params=[
                ("inPawn", "ObjectProperty", 0, 4, 1, False),
                ("bVehicleTransition", "BoolProperty", 4, 4, 1, False),
            ],
        )
        checkpoint("bio_pc_possess_original_abi_passed", possess=possess)
        # Original UFunction reflection can take time; recheck authoritative
        # state immediately before the *second* native mutation. A new round,
        # death or session teardown must not dispatch a stale Pawn pointer.
        pre_possess = census()
        target_now = [
            row for row in pre_possess.get("bio_player_controllers", [])
            if row.get("controller") == f"0x{ptr:08X}"
        ]
        human_now = [
            row for row in pre_possess.get("bio_player_controllers", [])
            if row.get("controller") == human_controller
        ]
        pawn_now = [
            row for row in pre_possess.get("spawn_environment", {}).get("pawn_examples", [])
            if row.get("pawn") == f"0x{pawn:08X}"
        ]
        if (
            pre_possess.get("status") != "native_actor_census_completed"
            or len(pre_possess.get("bio_player_controllers", [])) != 2
            or len(target_now) != 1 or len(human_now) != 1 or len(pawn_now) != 1
            or target_now[0].get("pawn") is not None
            or target_now[0].get("has_session_player_object")
            or not target_now[0].get("has_player_replication_info")
            or human_now[0].get("pawn") != human_pawn
            or not human_now[0].get("has_session_player_object")
            or not human_now[0].get("has_player_replication_info")
            or pawn_now[0].get("controller_raw_pointer") != "0x00000000"
            or pre_possess.get("recognized_bot_controllers") != 0
            or read_u32(hproc, game_info + 0x240) != 1
            or read_u32(hproc, game_info + 0x244) != 0
        ):
            return checkpoint("blocked_authority_changed_before_possess",
                              before_possess=pre_possess)
        checkpoint("dispatching_one_original_bio_pc_possess",
                   attempted_possess_calls=1)
        response = invoke(
            ptr, possess, struct.pack("<II", pawn, 0),
            "TGPlayerController.Possess",
        )
        after = census()
        player = [
            x for x in after.get("bio_player_controllers", [])
            if x.get("controller") == f"0x{ptr:08X}"
        ]
        pawns = [
            x for x in after.get("spawn_environment", {}).get("pawn_examples", [])
            if x.get("pawn") == f"0x{pawn:08X}"
        ]
        human_final = [
            row for row in after.get("bio_player_controllers", [])
            if row.get("controller") == human_controller
        ]
        owned = (
            after.get("status") == "native_actor_census_completed"
            and len(after.get("bio_player_controllers", [])) == 2
            and len(human_final) == 1
            and human_final[0].get("pawn") == human_pawn
            and human_final[0].get("has_session_player_object") is True
            and human_final[0].get("has_player_replication_info") is True
            and read_u32(hproc, game_info + 0x240) == 1
            and read_u32(hproc, game_info + 0x244) == 0
            and len(player) == 1 and len(pawns) == 1
            and player[0].get("has_session_player_object") is False
            and player[0].get("has_player_replication_info") is True
            and player[0].get("pawn") == f"0x{pawn:08X}"
            and pawns[0].get("controller_raw_pointer") == f"0x{ptr:08X}"
        )
        return checkpoint(
            "bio_pc_pawn_possession_observed_sessionless"
            if owned else "bio_pc_possession_not_observed",
            pawn=f"0x{pawn:08X}", native_pawn_possessed=owned,
            original_possess_dispatch=response, after_possess=after,
            equipment_state=_observed_equipment_state(after, ptr, pawn),
            native_weapon_observed=(
                owned and _observed_equipment_state(after, ptr, pawn).get(
                    "native_weapon_observed", False
                )
            ),
        )
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, struct.error) as exc:
        return checkpoint("bio_pc_pawn_probe_blocked_or_failed",
                          error=f"{type(exc).__name__}: {exc}")
