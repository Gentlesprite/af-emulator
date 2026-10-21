"""Exact-build reflected Bio GameInfo.RestartPlayer(NewPlayer) validation.

The 2026-10-21 AFDEV dump identifies TGTeamGame.RestartPlayer as a
nonlatent UnrealScript function with one ObjectProperty input. Calling it is
an *optional experimental* attempt to activate a real existing TGTeamBot;
it is not proof of successful spawn or Bio compatibility.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_direct_spawn import (
        BioBotPreflightError, UFUNCTION_VTABLE, UOBJECT_PROCESS_EVENT_VA,
        PROCESS_EVENT_HEAD, PROCESS_EVENT_RETURN_VA, PROCESS_EVENT_RETURN,
        UOBJECT_CLASS_OFF, UOBJECT_FNAME_OFF, USTRUCT_CHILDREN_OFF,
        UFUNCTION_FLAGS_OFF, UFUNCTION_PARMS_SIZE_OFF,
        UPROPERTY_ARRAYDIM_OFF, UPROPERTY_ELEMENTSIZE_OFF,
        UPROPERTY_FLAGS_OFF, UPROPERTY_OFFSET_OFF, UFIELD_NEXT_OFF,
        CPF_PARM, _ptr,
    )
except ImportError:
    from afdev_bio_direct_spawn import (
        BioBotPreflightError, UFUNCTION_VTABLE, UOBJECT_PROCESS_EVENT_VA,
        PROCESS_EVENT_HEAD, PROCESS_EVENT_RETURN_VA, PROCESS_EVENT_RETURN,
        UOBJECT_CLASS_OFF, UOBJECT_FNAME_OFF, USTRUCT_CHILDREN_OFF,
        UFUNCTION_FLAGS_OFF, UFUNCTION_PARMS_SIZE_OFF,
        UPROPERTY_ARRAYDIM_OFF, UPROPERTY_ELEMENTSIZE_OFF,
        UPROPERTY_FLAGS_OFF, UPROPERTY_OFFSET_OFF, UFIELD_NEXT_OFF,
        CPF_PARM, _ptr,
    )


def inspect_bio_restartplayer(hproc, game_info, bot_controller, *,
                              read_u32, read_remote, construct_fname,
                              find_field):
    """Fail closed if the live GameInfo doesn't expose the expected ABI."""
    if not _ptr(game_info) or not _ptr(bot_controller):
        raise BioBotPreflightError("invalid GameInfo/bot controller pointer")
    if read_remote(hproc, UOBJECT_PROCESS_EVENT_VA, len(PROCESS_EVENT_HEAD)) != PROCESS_EVENT_HEAD:
        raise BioBotPreflightError("unrecognized UObject::ProcessEvent native body")
    if read_remote(hproc, PROCESS_EVENT_RETURN_VA, len(PROCESS_EVENT_RETURN)) != PROCESS_EVENT_RETURN:
        raise BioBotPreflightError("unrecognized UObject::ProcessEvent return convention")
    game_class = read_u32(hproc, game_info + UOBJECT_CLASS_OFF)
    bot_class = read_u32(hproc, bot_controller + UOBJECT_CLASS_OFF)
    if not _ptr(game_class) or not _ptr(bot_class):
        raise BioBotPreflightError("GameInfo or bot controller has no valid UObject class")
    method_name = construct_fname(hproc, None, "RestartPlayer")
    field = find_field(hproc, game_class, method_name)
    function = field.get("field") if field else None
    if not _ptr(function) or read_u32(hproc, function) != UFUNCTION_VTABLE:
        raise BioBotPreflightError("RestartPlayer is not a verified UFunction")
    raw = read_remote(hproc, function, 0xD0)
    if struct.unpack_from("<II", raw, UOBJECT_FNAME_OFF) != method_name:
        raise BioBotPreflightError("reflected RestartPlayer FName mismatch")
    parms_size = struct.unpack_from("<H", raw, UFUNCTION_PARMS_SIZE_OFF)[0]
    flags = struct.unpack_from("<I", raw, UFUNCTION_FLAGS_OFF)[0]
    script_length = struct.unpack_from("<I", raw, 0x58)[0]
    script_thunk = struct.unpack_from("<I", raw, 0xC8)[0]
    # These are the generic exact-build UE3 script constraints recovered from
    # GameInfo/TGGame/TGTeamGame.RestartPlayer in the user's AFDEV dump.
    if (
        parms_size != 4 or not (flags & 0x2) or (flags & 0x8)
        or not 64 <= script_length <= 4096 or script_thunk != 0x0048DB10
    ):
        raise BioBotPreflightError(
            "unrecognized RestartPlayer binding: "
            f"parms={parms_size} flags=0x{flags:X} "
            f"script={script_length} thunk=0x{script_thunk:08X}"
        )
    property_class_name = construct_fname(hproc, None, "ObjectProperty")
    param_name = construct_fname(hproc, None, "NewPlayer")
    prop = struct.unpack_from("<I", raw, USTRUCT_CHILDREN_OFF)[0]
    visited = set()
    parameters = 0
    while _ptr(prop) and prop not in visited and len(visited) < 48:
        visited.add(prop)
        data = read_remote(hproc, prop, 0x70)
        fl = struct.unpack_from("<I", data, UPROPERTY_FLAGS_OFF)[0]
        if fl & CPF_PARM:
            parameters += 1
            if (
                struct.unpack_from("<II", data, UOBJECT_FNAME_OFF) != param_name
                or struct.unpack_from("<I", data, UPROPERTY_ARRAYDIM_OFF)[0] != 1
                or struct.unpack_from("<I", data, UPROPERTY_ELEMENTSIZE_OFF)[0] != 4
                or struct.unpack_from("<I", data, UPROPERTY_OFFSET_OFF)[0] != 0
            ):
                raise BioBotPreflightError("RestartPlayer parameter is not NewPlayer at 0x00")
            pclass = struct.unpack_from("<I", data, UOBJECT_CLASS_OFF)[0]
            if not _ptr(pclass):
                raise BioBotPreflightError("RestartPlayer parameter has no class")
            if struct.unpack("<II", read_remote(hproc, pclass + UOBJECT_FNAME_OFF, 8)) != property_class_name:
                raise BioBotPreflightError("RestartPlayer NewPlayer is not ObjectProperty")
        prop = struct.unpack_from("<I", data, UFIELD_NEXT_OFF)[0]
    if parameters != 1 or (_ptr(prop) and prop not in visited):
        raise BioBotPreflightError("unexpected RestartPlayer UProperty chain")

    # Identify the *declaring* class of the live RestartPlayer override.
    # A Bio override that deliberately refuses bots must not be confused
    # with the generic TGTeamGame.RestartPlayer function in the saved dump.
    declared_in = None
    outer = read_u32(hproc, function + 0x28)
    if _ptr(outer):
        try:
            from .afdev_bio_native_census import GNAMES_PTR_VA, GNAMES_COUNT_VA
        except ImportError:
            from afdev_bio_native_census import GNAMES_PTR_VA, GNAMES_COUNT_VA
        try:
            table = read_u32(hproc, GNAMES_PTR_VA)
            count = read_u32(hproc, GNAMES_COUNT_VA)
            name_index = read_u32(hproc, outer + UOBJECT_FNAME_OFF)
            if _ptr(table) and 0 < count < 1000000 and 0 <= name_index < count:
                name_ptr = read_u32(hproc, table + name_index * 4)
                # FNameEntry strings are packed and can be byte-aligned.
                if 0x10000 <= int(name_ptr) < 0x7FFF0000:
                    raw_name = read_remote(hproc, name_ptr + 16, 80)
                    candidate = raw_name.split(b"\x00", 1)[0]
                    if 0 < len(candidate) <= 64:
                        declared_in = candidate.decode("ascii", "strict")
        except (OSError, ValueError, RuntimeError, UnicodeDecodeError):
            pass
    return {
        "declaring_class": declared_in,
        "function": function,
        "function_flags": flags,
        "parms_size": parms_size,
        "parameter_count": parameters,
        "script_length": script_length,
        "script_thunk": script_thunk,
        "bot_controller": bot_controller,
    }
