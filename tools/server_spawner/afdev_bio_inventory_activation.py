"""One-shot native Bio inventory initialization via original UE3 TGPVPGame.

Do not invent weapon IDs, clone an existing human weapon actor, write UObject
fields or bypass Bio's original team/bag ownership checks. A stock TGTeamBot
isn't a TGBioPlayerController, so only the original TGPVPGame.AddInventoryFor
path (which inspects TGPawn and TGPVPPlayerReplicationInfo) is considered.

Called only by the opt-in AF_BIO_NATIVE_INVENTORY_PROBE=1 loader experiment.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import create_reflection
    from .afdev_bio_default_bag_guard import verify_native_default_bag_fallback
except ImportError:
    from afdev_bio_pawn_activation import create_reflection
    from afdev_bio_default_bag_guard import verify_native_default_bag_fallback

SUPPORTED_MODE = 516
FUNC_FLAGS = 0x00020802
FUNC_SCRIPT_LEN = 1771
FUNC_PARAMS = (("PlayerPawn", "ObjectProperty", 0, 4, 1, False),)


def _find_bot_pawn(census):
    """Return (native bot, native Pawn) only for exact authoritative pairing."""
    if census.get("status") != "native_actor_census_completed":
        raise ValueError("actor census is not authoritative")
    bots = census.get("bot_controllers") or []
    if len(bots) != 1 or census.get("recognized_bot_controllers") != 1:
        raise ValueError("expected exactly one original TGTeamBot")
    bot = bots[0]
    if bot.get("class") != "TGTeamBot" or bot.get("pawn_status") != "possessed":
        raise ValueError("original bot not possessing a native Pawn")
    ptr = bot.get("pawn")
    pawns = [
        p for p in census.get("spawn_environment", {}).get("pawn_examples", [])
        if p.get("pawn") == ptr and p.get("class") == "TGBioPlayerPawn_Content"
    ]
    if len(pawns) != 1 or pawns[0].get("controller_raw_pointer") != bot["controller"]:
        raise ValueError("original bot/Pawn ownership is inconsistent")
    return bot, pawns[0]


def run_one_bio_inventory_initialization(*, mode_id, game_info, hproc, census,
                                         read_u32, read_remote, invoke,
                                         publish=None):
    """Try one reflected original TGPVPGame.AddInventoryFor(Pawn) invocation.

    Existing weapons and invalid bag/team state are never overwritten.
    A new Weapon/InventoryChain is observed, not asserted from ProcessEvent
    returning. Game mode win/death/AI behavior remains a separate blocker.
    """
    report = {
        "status": "not_started",
        "attempted_inventory_calls": 0,
        "native_weapon_observed": False,
        "retail_client_verified": False,
    }

    def checkpoint(status, **kwargs):
        report.update(kwargs)
        report["status"] = status
        if publish is not None:
            publish(dict(report))
        return report

    if type(mode_id) is not int or mode_id != SUPPORTED_MODE:
        return checkpoint("blocked_non_bio_mode")
    if type(game_info) is not int or not 0x10000 <= game_info < 0x7FFF0000 or game_info % 4:
        return checkpoint("blocked_invalid_gameinfo")

    try:
        before = census()
        bot, pawn = _find_bot_pawn(before)
        flags = bot.get("pri_raw_boolean_fields") or {}
        if (
            read_u32(hproc, game_info + 0x244) != 1
            or flags.get("bBot", {}).get("value") is not True
            or flags.get("bDead", {}).get("value") is not False
            or flags.get("bOnlySpectator", {}).get("value") is not False
            or "TGPVPPlayerReplicationInfo" not in bot.get("pri_class_chain", [])
            or "TGInventoryManager" not in pawn.get("inventory_manager_class_chain", [])
            or pawn.get("lifecycle", {}).get("health", 0) <= 0
            or pawn.get("lifecycle", {}).get("bDeleteMe") is not False
        ):
            return checkpoint("blocked_invalid_live_bot_state", before=before)
        team = bot.get("pri_match_state", {})
        if team.get("team_status") != "reflected_team_index" or team.get("team_index") not in (0, 1):
            return checkpoint("blocked_invalid_original_team", team=team)
        bag = team.get("bag_id")
        if type(bag) is not int or bag < -1 or bag > 4:
            return checkpoint("blocked_invalid_original_bag", team=team)
        # The stock original script uses -1 to mean no bag selected. Never
        # invent an index or patch PRI.iCurBagID. A separate *read-only*
        # UFunction bytecode preflight must prove that the currently loaded
        # original method handles the sentinel before it can be invoked.
        needs_default_bag = bag == -1
        loadout = bot.get("pri_loadout", {})
        if loadout.get("status") != "read_only_array_count" or not 1 <= loadout.get("count", 0) <= 64:
            return checkpoint("blocked_missing_bot_equipment", loadout=loadout)
        if pawn.get("weapon_pointer") or pawn.get("inventory_chain_pointer"):
            return checkpoint(
                "inventory_already_exists_no_dispatch",
                inventory_chain_class=pawn.get("inventory_chain_class"),
                weapon_class=pawn.get("weapon_class"),
            )
        if pawn.get("inventory_manager_class") != "TGBioPlayerInventoryManager":
            return checkpoint("blocked_wrong_inventory_manager")
        pawn_ptr = int(pawn["pawn"], 16)
        if pawn_ptr % 4 or pawn_ptr < 0x10000 or pawn_ptr >= 0x7FFF0000:
            return checkpoint("blocked_invalid_native_pawn_pointer")
        _u, _name, _ancestry, method = create_reflection(
            hproc, read_u32=read_u32, read_remote=read_remote
        )
        if _name(read_u32(hproc, game_info + 0x34)) != "TGBioMatch":
            return checkpoint("blocked_game_info_not_bio_match")
        signature = method(
            game_info, "TGPVPGame", "AddInventoryFor",
            parms_size=4, script_len=FUNC_SCRIPT_LEN,
            flags=FUNC_FLAGS, params=list(FUNC_PARAMS),
        )
        fallback = None
        if needs_default_bag:
            try:
                fallback = verify_native_default_bag_fallback(
                    hproc, signature, read_u32=read_u32,
                    read_remote=read_remote, object_name=_name,
                )
            except (ValueError, OSError, RuntimeError) as exc:
                return checkpoint(
                    "blocked_unverified_native_default_bag",
                    error=f"{type(exc).__name__}: {exc}",
                    original_bag_id=bag,
                )
        checkpoint("original_pvp_inventory_preflight_passed",
                   original_method=signature, team_index=team["team_index"],
                   bag_id=bag, default_bag_fallback=fallback,
                   equipment_count=loadout["count"])
        checkpoint("dispatching_original_pvp_inventory_once", attempted_inventory_calls=1)
        dispatch = invoke(game_info, signature, struct.pack("<I", pawn_ptr),
                          "TGPVPGame.AddInventoryFor")
        after = census()
        bot_after, pawn_after = _find_bot_pawn(after)
        if bot_after.get("controller") != bot.get("controller"):
            return checkpoint("original_bot_changed_during_inventory",
                              dispatch=dispatch)
        chain_class = pawn_after.get("inventory_chain_class")
        weapon_class = pawn_after.get("weapon_class")
        has_chain = bool(pawn_after.get("inventory_chain_pointer"))
        has_weapon = bool(pawn_after.get("weapon_pointer"))
        resolved_bag = bot_after.get("pri_match_state", {}).get("bag_id")
        return checkpoint(
            "native_weapon_equipped_client_unverified" if has_weapon
            else "native_inventory_created_weapon_unselected" if has_chain
            else "original_inventory_returned_no_native_weapon",
            dispatch=dispatch, inventory_chain_class=chain_class,
            weapon_class=weapon_class,
            original_bag_id=bag, original_bag_after=resolved_bag,
            default_bag_fallback=fallback,
            native_inventory_chain_observed=has_chain,
            native_weapon_observed=has_weapon,
            post_census=after,
        )
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, struct.error) as exc:
        return checkpoint("native_inventory_preflight_or_call_failed",
                          error=f"{type(exc).__name__}: {exc}")
