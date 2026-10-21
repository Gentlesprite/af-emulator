"""Opt-in one-shot original Bio inventory bootstrap for a sessionless Bio Pawn.

Only reuse a *UClass* of an independently spawned original-game weapon already
loaded in the same match. The bot gets a NEW original Inventory actor via
InventoryManager.CreateInventory; no human item/instance, login, UIN, or account
data is copied, and no direct UE3 object field writes are performed.
"""
from __future__ import annotations
import struct
try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


def run_one_bio_pc_weapon_bootstrap(*, bot_controller, game_info, hproc,
                                    read_u32, read_remote, census, invoke,
                                    publish=None):
    report = {"status": "not_started", "attempted_create_calls": 0,
              "attempted_equip_calls": 0, "native_weapon_observed": False,
              "account_inventory_modified": False}

    def mark(status, **fields):
        report.update(fields, status=status)
        if publish:
            publish(dict(report))
        return report

    try:
        if type(bot_controller) is not int or not 0x10000 <= bot_controller < 0x7FFF0000:
            return mark("blocked_invalid_original_bio_controller")
        before = census()
        pcs = before.get("bio_player_controllers") or []
        ours = [r for r in pcs if r.get("controller") == f"0x{bot_controller:08X}"]
        theirs = [r for r in pcs if r.get("controller") != f"0x{bot_controller:08X}"]
        if (before.get("status") != "native_actor_census_completed"
                or len(pcs) != 2 or len(ours) != 1 or len(theirs) != 1
                or before.get("recognized_bot_controllers") != 0
                or read_u32(hproc, game_info + 0x240) != 1
                or read_u32(hproc, game_info + 0x244) != 0):
            return mark("blocked_unverified_bio_inventory_authority")
        target, human = ours[0], theirs[0]
        env = before.get("spawn_environment") or {}
        pawns = env.get("pawn_examples") or []
        bot_rows = [p for p in pawns if p.get("pawn") == target.get("pawn")]
        human_rows = [p for p in pawns if p.get("pawn") == human.get("pawn")]
        if (target.get("class") != "TGBioPlayerController"
                or target.get("has_session_player_object") is not False
                or target.get("has_player_replication_info") is not True
                or (target.get("pri_match_state") or {}).get("team_index") != 0
                or (target.get("pri_equipment") or {}).get("count") != 0
                or human.get("class") != "TGBioPlayerController"
                or human.get("has_session_player_object") is not True
                or (human.get("pri_match_state") or {}).get("team_index") != 0
                or len(bot_rows) != 1 or len(human_rows) != 1):
            return mark("blocked_missing_genuine_team_or_empty_bot_loadout")
        bp, hp = bot_rows[0], human_rows[0]
        if (bp.get("class") != "TGBioPlayerPawn_Content"
                or bp.get("controller_raw_pointer") != f"0x{bot_controller:08X}"
                or bp.get("inventory_manager_class") != "TGBioPlayerInventoryManager"
                or bp.get("weapon_pointer") or bp.get("inventory_chain_pointer")
                or not bp.get("inventory_manager_pointer")
                or not hp.get("inventory_chain_pointer")
                or not hp.get("inventory_chain_class")
                or hp.get("controller_raw_pointer") != human["controller"]):
            return mark("blocked_unverified_separate_native_inventories")
        manager = int(bp["inventory_manager_pointer"], 16)
        original_weapon = int(hp["inventory_chain_pointer"], 16)
        if not 0x10000 <= manager < 0x7FFF0000 or not 0x10000 <= original_weapon < 0x7FFF0000:
            return mark("blocked_invalid_native_inventory_pointer")
        u, name, ancestry, method = create_reflection(
            hproc, read_u32=read_u32, read_remote=read_remote
        )
        if name(u(game_info + 0x34)) != "TGBioMatch":
            return mark("blocked_wrong_original_gameinfo")
        if not (
            "TGInventoryManager" in [n for _, n in ancestry(u(manager + 0x34))]
            and "InventoryManager" in [n for _, n in ancestry(u(manager + 0x34))]
        ):
            return mark("blocked_wrong_original_inventory_manager")
        weapon_cls = u(original_weapon + 0x34)
        chain = [n for _, n in ancestry(weapon_cls)]
        if (not chain or chain[0] != hp["inventory_chain_class"]
                or "Weapon" not in chain or "Inventory" not in chain
                or not chain[0].startswith("TGWeap_")):
            return mark("blocked_unverified_loaded_weapon_type")
        create = method(
            manager, "InventoryManager", "CreateInventory",
            parms_size=12, script_len=925, flags=0x00024102,
            params=[
                ("NewInventoryItemClass", "ClassProperty", 0, 4, 1, False),
                ("bDoNotActivate", "BoolProperty", 4, 4, 1, False),
                ("ReturnValue", "ObjectProperty", 8, 4, 1, True),
            ],
        )
        # Do not act if a round changed while reflecting the loaded class.
        fresh = census()
        bot_now = [r for r in fresh.get("bio_player_controllers", [])
                   if r.get("controller") == target["controller"]]
        human_now = [r for r in fresh.get("bio_player_controllers", [])
                     if r.get("controller") == human["controller"]]
        pawn_now = [p for p in (fresh.get("spawn_environment") or {}).get("pawn_examples", [])
                    if p.get("pawn") == target["pawn"]]
        if (fresh.get("status") != "native_actor_census_completed"
                or len(bot_now) != 1 or len(human_now) != 1
                or len(pawn_now) != 1
                or bot_now[0].get("pawn") != target["pawn"]
                or bot_now[0].get("has_session_player_object") is not False
                or (bot_now[0].get("pri_match_state") or {}).get("team_index") != 0
                or human_now[0].get("pawn") != human["pawn"]
                or human_now[0].get("has_session_player_object") is not True
                or pawn_now[0].get("inventory_manager_pointer") != bp["inventory_manager_pointer"]
                or pawn_now[0].get("weapon_pointer")
                or pawn_now[0].get("inventory_chain_pointer")
                or read_u32(hproc, original_weapon + 0x34) != weapon_cls
                or read_u32(hproc, game_info + 0x240) != 1
                or read_u32(hproc, game_info + 0x244) != 0):
            return mark("blocked_inventory_authority_changed_before_create")
        mark("dispatching_original_inventory_create_once",
             attempted_create_calls=1, native_class=chain[0])
        result = invoke(
            manager, create, struct.pack("<III", weapon_cls, 0, 0),
            "InventoryManager.CreateInventory", return_offset=8,
        )
        after = census()
        bot_after = [p for p in (after.get("spawn_environment") or {}).get("pawn_examples", [])
                     if p.get("pawn") == target["pawn"]]
        real_after = [p for p in after.get("bio_player_controllers", [])
                      if p.get("controller") == human["controller"]]
        if (after.get("status") != "native_actor_census_completed"
                or len(bot_after) != 1 or len(real_after) != 1
                or real_after[0].get("pawn") != human["pawn"]
                or real_after[0].get("has_session_player_object") is not True
                or bot_after[0].get("controller_raw_pointer") != target["controller"]):
            return mark("inventory_create_returned_unverified", dispatch=result)
        actor = bot_after[0]
        has_chain = bool(actor.get("inventory_chain_pointer"))
        has_weapon = bool(actor.get("weapon_pointer"))
        equip_dispatch = None
        if has_chain and not has_weapon and actor.get("inventory_chain_class") == chain[0]:
            equip = method(
                manager, "TGInventoryManager", "SwitchToBestWeapon",
                parms_size=4, script_len=299, flags=0x00024102,
                params=[
                    ("bForceADifferentWeapon", "BoolProperty", 0, 4, 1, False),
                ],
            )
            verify = census()
            va = [p for p in (verify.get("spawn_environment") or {}).get("pawn_examples", [])
                  if p.get("pawn") == target["pawn"]]
            vr = [p for p in verify.get("bio_player_controllers", [])
                  if p.get("controller") == target["controller"]]
            human_still = [p for p in verify.get("bio_player_controllers", [])
                           if p.get("controller") == human["controller"]]
            if (verify.get("status") != "native_actor_census_completed"
                    or len(va) != 1 or len(vr) != 1 or len(human_still) != 1
                    or va[0].get("inventory_manager_pointer") != bp["inventory_manager_pointer"]
                    or va[0].get("inventory_chain_pointer") != actor.get("inventory_chain_pointer")
                    or va[0].get("controller_raw_pointer") != target["controller"]
                    or vr[0].get("pawn") != target["pawn"]
                    or vr[0].get("has_session_player_object") is not False
                    or (vr[0].get("pri_match_state") or {}).get("team_index") != 0
                    or human_still[0].get("pawn") != human["pawn"]
                    or human_still[0].get("has_session_player_object") is not True
                    or read_u32(hproc, game_info + 0x240) != 1
                    or read_u32(hproc, game_info + 0x244) != 0):
                return mark(
                    "original_inventory_created_equip_authority_changed",
                    native_inventory_created=True, dispatch=result,
                )
            mark("dispatching_original_best_weapon_once",
                 attempted_equip_calls=1)
            equip_dispatch = invoke(
                manager, equip, struct.pack("<I", 0),
                "TGInventoryManager.SwitchToBestWeapon",
            )
            after = census()
            current = [p for p in (after.get("spawn_environment") or {}).get("pawn_examples", [])
                       if p.get("pawn") == target["pawn"]]
            if (after.get("status") != "native_actor_census_completed"
                    or len(current) != 1
                    or current[0].get("controller_raw_pointer") != target["controller"]):
                return mark(
                    "original_inventory_equip_result_unverified",
                    native_inventory_created=True, dispatch=result,
                    equip_dispatch=equip_dispatch,
                )
            actor = current[0]
            has_weapon = bool(actor.get("weapon_pointer"))
        return mark(
            "original_bio_weapon_equipped_unverified_client" if has_weapon
            else "original_bio_inventory_created_weapon_unselected" if has_chain
            else "original_create_returned_no_bot_inventory",
            dispatch=result, equip_dispatch=equip_dispatch,
            bot_inventory_chain=actor.get("inventory_chain_class"),
            bot_weapon_class=actor.get("weapon_class"),
            native_weapon_observed=has_weapon,
            native_inventory_created=has_chain,
            original_weapon_instance_reused=False,
        )
    except (IndexError, TypeError, KeyError, ValueError,
            RuntimeError, OSError, struct.error) as exc:
        return mark("original_bio_weapon_probe_blocked_or_failed",
                    error=f"{type(exc).__name__}: {exc}")
