"""Isolated first-stage Bio PlayerController creation experiment.

A TGTeamBot inherits AIController and cannot satisfy Bio's original
TGBioPlayerController casts. This experiment does NOT produce an in-game bot.
It invokes the original GameInfo.SpawnPlayerController once and inspects the
result, WITHOUT inventing a login, UIN, net connection, PRI, Pawn, team, or
movement. It must run instead of the old TGTeamBot experiment, never with it.
"""
from __future__ import annotations

import math
import struct

try:
    from .afdev_bio_controller_compat import inspect_bio_controller_path
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_controller_compat import inspect_bio_controller_path
    from afdev_bio_pawn_activation import create_reflection


class BioControllerProbeError(ValueError):
    pass


def _original_actor_transform(hproc, actor, *, read_u32, read_remote):
    """Resolve original Actor.Location/Rotation, never a guessed hard offset."""
    u, name, ancestry, _method = create_reflection(
        hproc, read_u32=read_u32, read_remote=read_remote,
    )
    if type(actor) is not int or actor < 0x10000 or actor >= 0x7FFF0000 or actor % 4:
        raise BioControllerProbeError("invalid verified Bio PlayerStart pointer")
    chain = [n for _, n in ancestry(u(actor + 0x34))]
    if not chain or chain[0] != "TGBioPlayerStart" or "PlayerStart" not in chain:
        raise BioControllerProbeError("actor is not an original Bio PlayerStart")
    fields = {}
    for cls, label in ancestry(u(actor + 0x34)):
        if label != "Actor":
            continue
        field, visited = u(cls + 0x4C), set()
        for _ in range(4096):
            if not field or field in visited:
                break
            visited.add(field)
            field_name = name(field)
            if field_name in ("Location", "Rotation"):
                if name(u(field + 0x34)) != "StructProperty":
                    raise BioControllerProbeError(f"Actor.{field_name} is not a struct")
                size, dim, off = (
                    u(field + 0x44), u(field + 0x40), u(field + 0x60)
                )
                if size != 12 or dim != 1 or not 0x40 <= off < 0x2000 or off % 4:
                    raise BioControllerProbeError("unexpected Actor position ABI")
                # The original PH build declares Actor.Location as
                # VectorNoCompress (12 bytes), not plain Vector. Both are
                # native FVector storage. Rotation is UE3 Rotator.
                allowed = (
                    ("Vector", "VectorNoCompress") if field_name == "Location"
                    else ("Rotator",)
                )
                if name(u(field + 0x84)) not in allowed:
                    raise BioControllerProbeError(
                        f"Actor.{field_name} has unverified struct type"
                    )
                fields[field_name] = (off, read_remote(hproc, actor + off, 12))
            field = u(field + 0x3C)
        break
    if set(fields) != {"Location", "Rotation"}:
        raise BioControllerProbeError("original Actor transform properties unavailable")
    loc = struct.unpack("<fff", fields["Location"][1])
    rot = struct.unpack("<iii", fields["Rotation"][1])
    if any(not math.isfinite(x) or abs(x) >= 500000 for x in loc):
        raise BioControllerProbeError("Bio player-start location invalid")
    return fields["Location"][1] + fields["Rotation"][1], {
        "start": f"0x{actor:08X}",
        "location": [round(x, 3) for x in loc],
        "rotation": list(rot),
        "original_location_offset": fields["Location"][0],
        "original_rotation_offset": fields["Rotation"][0],
    }


def run_one_bio_controller_creation(*, mode_id, game_info, hproc,
                                    read_u32, read_remote, census, invoke,
                                    publish=None, early_login_setup=False):
    """Create at most one uninitialized original Bio PlayerController.

    Caller must leave the original AddBots/SpawnPawn/Inventory/Restart flags
    OFF and use an isolated test room. The returned actor is intentionally
    not given a fake session, PRI, Pawn, team or gameplay authority.
    """
    result = {
        "status": "not_started",
        "attempted_controller_spawns": 0,
        "native_bio_controller_created": False,
        "native_bio_player_initialized": False,
        "retail_client_verified": False,
    }

    def checkpoint(status, **extra):
        result.update(extra)
        result["status"] = status
        if publish:
            publish(dict(result))
        return result

    if type(mode_id) is not int or mode_id != 516:
        return checkpoint("blocked_not_original_bio_mode")
    if type(game_info) is not int or not 0x10000 <= game_info < 0x7FFF0000 or game_info % 4:
        return checkpoint("blocked_missing_original_gameinfo")

    try:
        before = census()
        if (
            before.get("status") != "native_actor_census_completed"
            or before.get("recognized_bot_controllers") != 0
            or before.get("possessed_bot_pawns") != 0
            or read_u32(hproc, game_info + 0x244) != 0
            or read_u32(hproc, game_info + 0x240) != 1
        ):
            return checkpoint("blocked_unexpected_existing_bots_or_player_count")
        players = before.get("bio_player_controllers", [])
        if (
            len(players) != 1
            or players[0].get("class") != "TGBioPlayerController"
            or (not early_login_setup and not players[0].get("pawn"))
            or not players[0].get("has_player_replication_info")
            or not players[0].get("has_session_player_object")
            or (early_login_setup and (
                (players[0].get("pri_match_state") or {}).get("team_index") != 0
                or players[0].get("lifecycle", {}).get("bDeleteMe") is not False
            ))
        ):
            return checkpoint("blocked_missing_authentic_bio_human_controller")
        config = inspect_bio_controller_path(
            hproc, game_info, read_u32=read_u32, read_remote=read_remote,
        )
        if (
            not config.get("gameinfo_is_original_bio")
            or not config.get("configured_bio_player_controller")
            or config.get("original_engine_spawn_invoked") is not False
        ):
            return checkpoint("blocked_not_verified_bio_controller_class",
                              controller_configuration=config)

        starts = [
            entry for entry in before.get("spawn_environment", {}).get(
                "player_start_examples", []
            ) if entry.get("class") == "TGBioPlayerStart"
        ]
        if not starts:
            return checkpoint("blocked_no_original_bio_playerstart")
        spawn_ptr = int(starts[0]["actor"], 16)
        transform, transform_info = _original_actor_transform(
            hproc, spawn_ptr, read_u32=read_u32, read_remote=read_remote,
        )
        old_controllers = {p["controller"] for p in players}
        signature = config["original_engine_spawn_signature"]
        checkpoint("original_bio_player_controller_preflight_passed",
                   transform=transform_info, controller_configuration=config)
        checkpoint("dispatching_one_original_bio_controller_spawn",
                   attempted_controller_spawns=1)
        response = invoke(
            game_info, signature, transform + b"\x00" * 4,
            "GameInfo.SpawnPlayerController", return_offset=24,
        )
        returned = response.get("return_value")
        if type(returned) is not int or not 0x10000 <= returned < 0x7FFF0000 or returned % 4:
            return checkpoint("original_spawn_returned_null_controller",
                              original_dispatch=response)

        after = census()
        matching = [
            row for row in after.get("bio_player_controllers", [])
            if row.get("controller") == f"0x{returned:08X}"
            and row.get("controller") not in old_controllers
            and row.get("class") == "TGBioPlayerController"
        ]
        if after.get("status") != "native_actor_census_completed" or len(matching) != 1:
            return checkpoint("created_controller_not_in_authoritative_actor_array",
                              original_dispatch=response,
                              returned_controller=f"0x{returned:08X}",
                              post_census=after)
        controller = matching[0]
        counts = {
            "num_players": read_u32(hproc, game_info + 0x240),
            "num_bots": read_u32(hproc, game_info + 0x244),
        }
        # Original GameInfo.SpawnPlayerController itself initializes a
        # TGBioPlayerReplicationInfo. This was observed live with PID13056
        # and is not an unexpected side effect. The missing UPlayer session
        # and missing Pawn remain the actual activation blockers.
        if (counts != {"num_players": 1, "num_bots": 0}
            or controller.get("pawn")
            or not controller.get("has_player_replication_info")
            or controller.get("has_session_player_object")):
            return checkpoint("unexpected_native_controller_side_effect",
                              returned_controller=f"0x{returned:08X}",
                              controller_state=controller,
                              game_counts=counts)

        # This is a genuine Bio PlayerController actor, NOT an initialized
        # player, a playable bot or a legitimate authenticated connection.
        return checkpoint("original_bio_controller_created_with_pri_sessionless",
                          login_ahead_preparation=bool(
                              early_login_setup and not players[0].get("pawn")
                          ),
                          authenticated_human_controller=players[0].get("controller"),
                          native_bio_controller_created=True,
                          auto_initialized_native_pri=True,
                          no_net_player_session=True,
                          returned_controller=f"0x{returned:08X}",
                          controller_state=controller,
                          game_counts=counts,
                          original_dispatch=response,
                          post_census=after)
    except (ValueError, RuntimeError, OSError, TypeError, KeyError, struct.error) as exc:
        return checkpoint(
            "native_bio_controller_preflight_or_dispatch_failed",
            error=f"{type(exc).__name__}: {exc}",
        )
