"""Read-only inspection of loaded Assault Fire Bio UFunction bytecode.

Inspects the original UnrealScript bytes attached to reflected UFunction
objects. It does not execute functions, suspend a game thread, or patch memory.
The caller owns only a restricted PROCESS_VM_READ handle.
"""
from __future__ import annotations

import hashlib
import struct

GNAMES_PTR = 0x02041B68
GNAMES_COUNT = 0x02041B6C
UOBJECT_NAME = 0x2C
UOBJECT_CLASS = 0x34
USTRUCT_SUPER = 0x48
USTRUCT_CHILDREN = 0x4C
UFIELD_NEXT = 0x3C
UFUNCTION_VTABLE = 0x01A1ECE0
UFUNCTION_SCRIPT_PTR = 0x54
UFUNCTION_SCRIPT_LENGTH = 0x58
UFUNCTION_FLAGS = 0xAC
UFUNCTION_PARMS_SIZE = 0xBE
MAX_FUNCTIONS = 64
MAX_SCRIPT = 8192
TARGET_NAMES = frozenset((
    "RestartPlayer", "SpawnDefaultPawnFor", "ChoosePlayerStart",
    "FindPlayerStart", "CanAddBotInThisGameMode", "AddBot", "AddBots",
    "SpawnBot", "SpawnPlayer", "CanRestartPlayer", "CanSpectate",
    # The original AFDEV plaintext directly identifies these Bio-specific
    # failures after a synthetic TGTeamBot is killed at infection start.
    "Killed", "DirectEndRound", "GenericEndRound", "TurnToZombie",
    "AddInventoryFor", "AddFunctionalItemFor", "SetPlayerDefaults",
    "ChangeTeam", "PickTeam", "SetTeam", "Logout",
    # Needed for the legitimate Bio PlayerController lifecycle alternative.
    "SpawnPlayerController", "PostLogin", "BotLogin",
    # Passive Bio PlayerController inventory and round-lifecycle audit.
    # These names only select original script *exports*. They are not calls.
    "Possess", "UnPossess", "SetPawn", "ClientRestart",
    "ServerRestartPlayer", "ServerNotifyLoadedWorld",
    "Restart", "PawnDied", "NotifyTeamChanged",
    "AddDefaultInventory", "GiveDefaultInventory",
    "ClientLoadComplete", "SetPlayerTeam",
))


def _ptr(addr):
    """Aligned UE3 UObject, UClass and linked UField pointers."""
    return type(addr) is int and 0x10000 <= addr < 0x7FFF0000 and addr % 4 == 0


def _byteptr(addr):
    """FNameEntry and UnrealScript bytecode may begin at odd addresses."""
    return type(addr) is int and 0x10000 <= addr < 0x7FFF0000


def inspect_live_game_scripts(hproc, game_info, *, read_u32, read_remote,
                              include_bytecode=False):
    """Capture a bounded named script inventory from the actual GameInfo class.

    Returned bytes are in file-export-friendly hex (only when requested).
    Strings/owners are FNames from the live process, not package guesses.
    """
    if not _ptr(game_info):
        raise ValueError("invalid game info")
    if not _ptr(read_u32(hproc, game_info + UOBJECT_CLASS)):
        raise ValueError("game info class unreadable")
    name_table = read_u32(hproc, GNAMES_PTR)
    name_count = read_u32(hproc, GNAMES_COUNT)
    if not _ptr(name_table) or not 1 <= name_count < 1000000:
        raise ValueError("invalid loaded UE3 name table")
    names = {}

    def safe_u(addr):
        if not _ptr(addr):
            return None
        try:
            return int(read_u32(hproc, addr))
        except (OSError, RuntimeError, ValueError):
            return None

    def name_of(obj):
        if not _ptr(obj):
            return None
        idx = safe_u(obj + UOBJECT_NAME)
        if idx is None or not 0 <= idx < name_count:
            return None
        if idx not in names:
            nameptr = safe_u(name_table + 4 * idx)
            if not _byteptr(nameptr):
                names[idx] = None
            else:
                try:
                    raw = read_remote(hproc, nameptr + 16, 72)
                    name = raw.split(b"\x00", 1)[0]
                    names[idx] = name.decode("ascii", "strict") if 0 < len(name) < 65 else None
                except (OSError, RuntimeError, ValueError, UnicodeDecodeError):
                    names[idx] = None
        return names[idx]

    result = {
        "status": "loaded_gameinfo_script_inventory",
        # Backwards-compatible field for original GameInfo captures.
        # The same read-only reflection may also inspect a live Controller.
        "game_info_class": name_of(read_u32(hproc, game_info + UOBJECT_CLASS)),
        "inspected_actor_class": name_of(read_u32(hproc, game_info + UOBJECT_CLASS)),
        "includes_bytecode": bool(include_bytecode),
        "methods": [],
        "class_chain": [],
    }
    parent = read_u32(hproc, game_info + UOBJECT_CLASS)
    visited_classes = set()
    for _ in range(18):
        if not _ptr(parent) or parent in visited_classes:
            break
        visited_classes.add(parent)
        parent_name = name_of(parent)
        result["class_chain"].append(parent_name)
        fields = safe_u(parent + USTRUCT_CHILDREN)
        seen_fields = set()
        for _ in range(4096):
            if not _ptr(fields) or fields in seen_fields:
                break
            seen_fields.add(fields)
            method_name = name_of(fields)
            if (method_name in TARGET_NAMES
                    and safe_u(fields) == UFUNCTION_VTABLE):
                try:
                    header = read_remote(hproc, fields, 0xD0)
                    script_ptr = struct.unpack_from("<I", header, UFUNCTION_SCRIPT_PTR)[0]
                    length = struct.unpack_from("<I", header, UFUNCTION_SCRIPT_LENGTH)[0]
                    flags = struct.unpack_from("<I", header, UFUNCTION_FLAGS)[0]
                    argbytes = struct.unpack_from("<H", header, UFUNCTION_PARMS_SIZE)[0]
                    if length > MAX_SCRIPT:
                        raise ValueError(f"script length {length} exceeds bounded exporter limit")
                    if length and not _byteptr(script_ptr):
                        raise ValueError("script data pointer invalid")
                    script = read_remote(hproc, script_ptr, length) if length else b""
                    if len(script) != length:
                        raise ValueError("short bytecode read")
                    entry = {
                        "name": method_name,
                        "declaring_class": parent_name,
                        "ufunction": f"0x{fields:08X}",
                        "flags": f"0x{flags:08X}",
                        "parameter_bytes": argbytes,
                        "script_length": length,
                        "script_sha256": hashlib.sha256(script).hexdigest(),
                    }
                    if include_bytecode:
                        entry["script_hex"] = script.hex()
                except (OSError, RuntimeError, ValueError, struct.error) as exc:
                    entry = {
                        "name": method_name,
                        "declaring_class": parent_name,
                        "ufunction": f"0x{fields:08X}",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                result["methods"].append(entry)
                if len(result["methods"]) >= MAX_FUNCTIONS:
                    result["truncated"] = True
                    return result
            fields = safe_u(fields + UFIELD_NEXT)
        parent = safe_u(parent + USTRUCT_SUPER)
    return result
