"""One-shot original TGTeamGame.SetTeam initialization for a sessionless Bio PC.

The native TeamInfo actor is shared match state, never a copied player login.
No UPlayer, UIN, equipment array, or UObject pointer is written from Python.
"""
from __future__ import annotations
import struct
try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection



def _human_pawn_transition_ok(previous, current, census, *, early_login):
    """Allow only authentic first-login None->original Pawn, never Pawn swaps.

    Native AFDEV may complete the real client's load while we reflect the
    original SetTeam UFunction. A controller/Pawn pointer mismatch alone would
    incorrectly fail this safe, normal login transition.
    """
    if (not isinstance(previous, dict) or not isinstance(current, dict)
            or current.get("controller") != previous.get("controller")
            or current.get("class") != "TGBioPlayerController"
            or current.get("has_session_player_object") is not True
            or current.get("has_player_replication_info") is not True
            or (current.get("pri_match_state") or {}).get("team_index") != 0):
        return False
    old_pawn, new_pawn = previous.get("pawn"), current.get("pawn")
    if old_pawn == new_pawn:
        return new_pawn is not None or early_login
    if not (early_login and old_pawn is None and new_pawn):
        return False
    if current.get("waiting_for_client_load_complete") is not False:
        return False
    matches = [
        row for row in (census.get("spawn_environment") or {}).get(
            "pawn_examples", []
        ) if row.get("pawn") == new_pawn
    ]
    return (
        len(matches) == 1
        and matches[0].get("class") == "TGBioPlayerPawn_Content"
        and matches[0].get("controller_raw_pointer") == current["controller"]
        and (matches[0].get("lifecycle") or {}).get("bDeleteMe") is False
    )


def run_one_bio_pc_team_setup(*, stage1, game_info, hproc, read_u32,
                              read_remote, census, invoke, publish=None,
                              allow_loading_human=False):
    report = {"status": "not_started", "attempted_team_calls": 0,
              "native_team_assigned": False, "session_created": False}

    def mark(status, **extra):
        report.update(extra, status=status)
        if publish:
            publish(dict(report))
        return report

    if stage1.get("status") != "original_bio_controller_created_with_pri_sessionless":
        return mark("blocked_original_bio_controller_missing")
    try:
        ptr = int(stage1["returned_controller"], 16)
        before = census()
        pcs = before.get("bio_player_controllers", [])
        target = [p for p in pcs if p.get("controller") == f"0x{ptr:08X}"]
        humans = [p for p in pcs if p.get("controller") != f"0x{ptr:08X}"]
        baseline = [
            p for p in stage1.get("post_census", {}).get("bio_player_controllers", [])
            if p.get("controller") != f"0x{ptr:08X}"
        ]
        if (before.get("status") != "native_actor_census_completed"
                or len(pcs) != 2 or len(target) != 1 or len(humans) != 1
                or len(baseline) != 1
                or before.get("recognized_bot_controllers") != 0
                or read_u32(hproc, game_info + 0x240) != 1
                or read_u32(hproc, game_info + 0x244) != 0):
            return mark("blocked_team_authority_unverified")
        bot, human = target[0], humans[0]
        real_team = human.get("pri_match_state") or {}
        bot_team = bot.get("pri_match_state") or {}
        if (not 0x10000 <= ptr < 0x7FFF0000 or ptr % 4
                or bot.get("class") != "TGBioPlayerController"
                or bot.get("pawn") is not None
                or bot.get("has_session_player_object") is not False
                or bot.get("has_player_replication_info") is not True
                or bot_team.get("team_status") != "null"
                or human.get("class") != "TGBioPlayerController"
                or not _human_pawn_transition_ok(
                    baseline[0], human, before, early_login=allow_loading_human
                )
                or human.get("has_session_player_object") is not True
                or human.get("has_player_replication_info") is not True
                or real_team.get("team_status") != "reflected_team_index"
                or real_team.get("team_index") != 0
                or real_team.get("team_class") != "UTTeamInfo"
                or not real_team.get("team_pointer")):
            return mark("blocked_original_team_prerequisites")
        team_ptr = int(real_team["team_pointer"], 16)
        if not 0x10000 <= team_ptr < 0x7FFF0000 or team_ptr % 4:
            return mark("blocked_original_team_actor_address")
        u, name, ancestry, method = create_reflection(
            hproc, read_u32=read_u32, read_remote=read_remote
        )
        if name(u(game_info + 0x34)) != "TGBioMatch":
            return mark("blocked_game_info_class_changed")
        chain = [n for _, n in ancestry(u(team_ptr + 0x34))]
        if not chain or chain[0] != "UTTeamInfo" or "TeamInfo" not in chain:
            return mark("blocked_original_team_actor_class")
        signature = method(
            game_info, "TGTeamGame", "SetTeam",
            parms_size=12, script_len=563, flags=0x00020002,
            params=[
                ("Other", "ObjectProperty", 0, 4, 1, False),
                ("NewTeam", "ObjectProperty", 4, 4, 1, False),
                ("bNewTeam", "BoolProperty", 8, 4, 1, False),
            ],
        )
        fresh = census()
        live = [p for p in fresh.get("bio_player_controllers", [])
                if p.get("controller") == f"0x{ptr:08X}"]
        real = [p for p in fresh.get("bio_player_controllers", [])
                if p.get("controller") == human["controller"]]
        if (fresh.get("status") != "native_actor_census_completed"
                or len(fresh.get("bio_player_controllers", [])) != 2
                or len(live) != 1 or len(real) != 1
                or live[0].get("has_session_player_object") is not False
                or live[0].get("pawn") is not None
                or (live[0].get("pri_match_state") or {}).get("team_status") != "null"
                or not _human_pawn_transition_ok(
                    human, real[0], fresh, early_login=allow_loading_human
                )
                or (real[0].get("pri_match_state") or {}).get("team_pointer")
                   != real_team["team_pointer"]
                or read_u32(hproc, game_info + 0x240) != 1
                or read_u32(hproc, game_info + 0x244) != 0):
            return mark(
                "blocked_team_authority_changed",
                authority_diagnostics={
                    "human_pawn_before": human.get("pawn"),
                    "human_pawn_after": (
                        real[0].get("pawn") if len(real) == 1 else None
                    ),
                    "human_first_pawn_transition_verified": (
                        len(real) == 1 and _human_pawn_transition_ok(
                            human, real[0], fresh,
                            early_login=allow_loading_human,
                        )
                    ),
                    "human_session_after": (
                        real[0].get("has_session_player_object")
                        if len(real) == 1 else None
                    ),
                    "human_team_pointer_before": real_team.get("team_pointer"),
                    "human_team_pointer_after": (
                        (real[0].get("pri_match_state") or {}).get("team_pointer")
                        if len(real) == 1 else None
                    ),
                    "bot_team_status_after": (
                        (live[0].get("pri_match_state") or {}).get("team_status")
                        if len(live) == 1 else None
                    ),
                    "bot_session_after": (
                        live[0].get("has_session_player_object")
                        if len(live) == 1 else None
                    ),
                    "fresh_census_status": fresh.get("status"),
                    "fresh_controller_count": len(
                        fresh.get("bio_player_controllers", [])
                    ),
                    "matching_original_bot": len(live) == 1,
                    "matching_original_human": len(real) == 1,
                    "native_num_players": read_u32(hproc, game_info + 0x240),
                    "native_num_bots": read_u32(hproc, game_info + 0x244),
                },
            )
        mark("dispatching_original_setteam_once", attempted_team_calls=1)
        result = invoke(game_info, signature, struct.pack("<III", ptr, team_ptr, 0),
                        "TGTeamGame.SetTeam")
        after = census()
        bots = [p for p in after.get("bio_player_controllers", [])
                if p.get("controller") == f"0x{ptr:08X}"]
        humans_after = [p for p in after.get("bio_player_controllers", [])
                        if p.get("controller") == human["controller"]]
        ok = (
            after.get("status") == "native_actor_census_completed"
            and len(bots) == 1 and len(humans_after) == 1
            and bots[0].get("has_session_player_object") is False
            and bots[0].get("pawn") is None
            and (bots[0].get("pri_match_state") or {}).get("team_index") == 0
            and (bots[0].get("pri_match_state") or {}).get("team_pointer")
                == real_team["team_pointer"]
            and _human_pawn_transition_ok(
                human, humans_after[0], after,
                early_login=allow_loading_human
            )
            and read_u32(hproc, game_info + 0x240) == 1
            and read_u32(hproc, game_info + 0x244) == 0
        )
        return mark("original_bio_team_assigned_sessionless" if ok
                    else "original_team_assignment_unconfirmed",
                    native_team_assigned=ok, original_dispatch=result)
    except (KeyError, ValueError, TypeError, IndexError,
            OSError, RuntimeError, struct.error) as exc:
        return mark("original_team_setup_blocked_or_failed",
                    error=f"{type(exc).__name__}: {exc}")
