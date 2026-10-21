"""Read-only feasibility check for the real Bio PlayerController lifecycle.

The working temporary TGTeamBot uses AIController inheritance, but the
original TGBioMatch expects a TGBioPlayerController during infection,
damage/death, and Logout. Unlike forcing respawns or faking Controller.Class,
this probe reads the original GameInfo's configured controller UClass and
verifies its original SpawnPlayerController ABI. It NEVER spawns actors.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_pawn_activation import create_reflection
except ImportError:
    from afdev_bio_pawn_activation import create_reflection


def inspect_bio_controller_path(hproc, game_info, *,
                                read_u32, read_remote):
    """Inspect original configured PlayerControllerClass and spawn signature.

    This is read-only: never invoke SpawnPlayerController, InitPRI, Login, or
    PostLogin. A Bio PlayerController without its native player/session
    lifecycle isn't safe to insert as a networked game participant.
    """
    if type(game_info) is not int or not 0x10000 <= game_info < 0x7FFF0000 or game_info % 4:
        raise ValueError("invalid original GameInfo instance")
    u, name, ancestry, method = create_reflection(
        hproc, read_u32=read_u32, read_remote=read_remote
    )
    class_chain = [n for _, n in ancestry(u(game_info + 0x34))]
    if "GameInfo" not in class_chain:
        raise ValueError("actor does not derive from GameInfo")
    game_is_bio = class_chain[0] == "TGBioMatch"

    prop_addr = None
    prop_offset = None
    for owner, owner_name in ancestry(u(game_info + 0x34)):
        if owner_name != "GameInfo":
            continue
        field = u(owner + 0x4C)
        seen = set()
        for _ in range(4096):
            if field == 0 or field in seen:
                break
            seen.add(field)
            if name(field) == "PlayerControllerClass":
                if name(u(field + 0x34)) != "ClassProperty":
                    raise ValueError("PlayerControllerClass reflection type mismatch")
                prop_addr = field
                prop_offset = u(field + 0x60)
                break
            field = u(field + 0x3C)
        break
    if (
        prop_addr is None or prop_offset is None
        or prop_offset % 4 or not 0 < prop_offset < 0x1000
    ):
        raise ValueError("configured PlayerControllerClass not reflected")
    controller_class = u(game_info + prop_offset)
    configured_chain = [n for _, n in ancestry(controller_class)]
    if "PlayerController" not in configured_chain:
        raise ValueError("GameInfo controller does not derive from PlayerController")
    if "AIController" in configured_chain:
        raise ValueError("unexpected configured AIController class")

    signature = method(
        game_info, "GameInfo", "SpawnPlayerController",
        parms_size=28, script_len=53, flags=0x00020002,
        params=[
            ("SpawnLocation", "StructProperty", 0, 12, 1, False),
            ("SpawnRotation", "StructProperty", 12, 12, 1, False),
            ("ReturnValue", "ObjectProperty", 24, 4, 1, True),
        ],
    )
    is_bio_controller = configured_chain[0] == "TGBioPlayerController"
    return {
        "status": "native_configured_controller_inspected",
        "gameinfo_class": class_chain[0],
        "gameinfo_is_original_bio": game_is_bio,
        "player_controller_class": configured_chain[0],
        "player_controller_class_chain": configured_chain,
        "player_controller_property": f"0x{prop_addr:08X}",
        "player_controller_property_offset": prop_offset,
        "configured_bio_player_controller": is_bio_controller,
        "original_engine_spawn_signature": signature,
        "original_engine_spawn_invoked": False,
        "viability": (
            "requires_real_bio_player_controller_and_legal_player_lifecycle"
            if game_is_bio and is_bio_controller
            else "unmatched_game_mode_or_controller"
        ),
        "warning": (
            "Never substitute TGTeamBot or spoof UObject.Class: UE3 uses "
            "single-inheritance and Bio's PlayerController-only infection "
            "and death handlers cannot accept an AIController."
        ),
    }
