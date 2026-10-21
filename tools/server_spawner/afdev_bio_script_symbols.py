"""Resolve referenced UE3 symbols from an already captured Bio script inventory.

Read-only, bounded heuristic: the original PH 32-bit script stream stores
UObject references as 8-byte addresses. Not every 8-byte value is a UObject.
Validate each candidate's name/class against the live engine before emitting.
No game code invocation, memory modification or injection takes place.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_script_probe import (
        GNAMES_PTR, GNAMES_COUNT, UOBJECT_CLASS, UOBJECT_NAME, _ptr, _byteptr,
    )
except ImportError:
    from afdev_bio_script_probe import (
        GNAMES_PTR, GNAMES_COUNT, UOBJECT_CLASS, UOBJECT_NAME, _ptr, _byteptr,
    )

MAX_CANDIDATES = 750
MAX_RESOLVED = 400
IMPORTANT_METHODS = frozenset((
    "TGBioMatch.RestartPlayer",
    "TGBioMatch.ChoosePlayerStart",
    "TGBioMatch.SpawnDefaultPawnFor",
    "TGBioMatch.TurnToZombie",
    "TGBioMatch.DirectEndRound",
    "TGBioMatch.Killed",
    "TGBioMatch.AddInventoryFor",
    "TGBioMatch.AddFunctionalItemFor",
    "TGTeamGame.ChangeTeam",
    "TGTeamGame.SetTeam",
    "TGTeamGame.PickTeam",
    "TGRoundMatch.Killed",
    "TGPVPGame.AddInventoryFor",
    "TGGame.RestartPlayer",
    "TGGame.CanAddBotInThisGameMode",
    "TGTeamGame.RestartPlayer",
    "TGRoundMatch.AddBot",
    "UTGame.AddBot",
    "UTGame.SpawnBot",
    # Original Bio PlayerController flow needed to distinguish server-only
    # Pawn lifecycle from network-owned client loading and inventory hooks.
    "TGBioPlayerController.RestartPlayer",
    "TGBioPlayerController.ClientRestart",
    "TGBioPlayerController.Possess",
    "TGBioPlayerController.PawnDied",
    "TGBioPlayerController.NotifyTeamChanged",
    "TGPlayerController.Possess",
    "TGPlayerController.ClientRestart",
    "PlayerController.ClientRestart",
))


def resolve_script_references(hproc, inventory, *, read_u32, read_remote):
    """Capture only verifiable UObject names, with bounded scan work."""
    if not isinstance(inventory, dict) or inventory.get("includes_bytecode") is not True:
        raise ValueError("scripts must contain actual original UE3 bytecode")
    names = read_u32(hproc, GNAMES_PTR)
    count = read_u32(hproc, GNAMES_COUNT)
    if not _ptr(names) or not 0 < count < 1000000:
        raise ValueError("UE3 FName table not available")
    cached_indices = {}

    def u(addr):
        if not _ptr(addr):
            return None
        try:
            return int(read_u32(hproc, addr))
        except (OSError, RuntimeError, ValueError):
            return None

    def get_name(object_ptr):
        if not _ptr(object_ptr):
            return None
        index = u(object_ptr + UOBJECT_NAME)
        if index is None or not 0 <= index < count:
            return None
        if index not in cached_indices:
            entry = u(names + 4 * index)
            if not _byteptr(entry):
                cached_indices[index] = None
            else:
                try:
                    encoded = read_remote(hproc, entry + 16, 80)
                    short = encoded.split(b"\x00", 1)[0]
                    cached_indices[index] = (
                        short.decode("ascii", "strict") if 0 < len(short) <= 64 else None
                    )
                except (OSError, RuntimeError, ValueError, UnicodeDecodeError):
                    cached_indices[index] = None
        return cached_indices[index]

    references = {}
    for method in inventory.get("methods", ()):
        if not isinstance(method, dict) or "script_hex" not in method:
            continue
        label = f"{method.get('declaring_class')}.{method.get('name')}"
        if label not in IMPORTANT_METHODS:
            continue
        script = bytes.fromhex(method["script_hex"])
        if len(script) > 8192:
            raise ValueError("unexpected original script size")
        for pos in range(len(script) - 7):
            addr = struct.unpack_from("<Q", script, pos)[0]
            if not _ptr(addr) or not 0x08000000 <= addr < 0x30000000:
                continue
            key = f"0x{addr:08X}"
            if key not in references and len(references) >= MAX_CANDIDATES:
                break
            if key not in references:
                references[key] = {"address": addr, "used_by": []}
            used = references[key]["used_by"]
            if len(used) < 12 and label not in used:
                used.append(label)

    out = {}
    for addr_hex, evidence in references.items():
        if len(out) >= MAX_RESOLVED:
            break
        addr = evidence["address"]
        cls = u(addr + UOBJECT_CLASS)
        if not _ptr(cls):
            continue
        name = get_name(addr)
        class_name = get_name(cls)
        # Unreal native helper function addresses / arbitrary data will not
        # satisfy a well-formed UObject Name and Class pair.
        if not name or not class_name:
            continue
        outer = u(addr + 0x28)
        out[addr_hex] = {
            "name": name,
            "class": class_name,
            "outer": get_name(outer),
            "used_by": evidence["used_by"],
        }
    return {
        "status": "verified_read_only_UObject_names",
        "resolved_count": len(out),
        "candidate_count": len(references),
        "symbols": out,
        "warning": (
            "References are heuristic byte-pattern matches. The original "
            "UnrealScript runtime controls actual call paths; this does "
            "not establish that any listed property was evaluated."
        ),
    }
