"""Exact-build PH Bio bot UFunction inspection and x86 call-stub builder.

The native invocation is deliberately separate from detection. We only run
ProcessEvent when the *live* UFunction matches a one-int AddBots signature.
No new game assets, synthetic players or executable patches are generated.
"""
from __future__ import annotations

import struct


UFUNCTION_VTABLE = 0x01A1ECE0     # PH v1.0.0.24 exact-build UObject catalog
UOBJECT_PROCESS_EVENT_VA = 0x00483440
PROCESS_EVENT_HEAD = bytes.fromhex("55 8b ec 6a ff 68 c6 60 8b 01")
PROCESS_EVENT_RETURN_VA = 0x00483849
PROCESS_EVENT_RETURN = bytes.fromhex("c2 0c 00")
UOBJECT_CLASS_OFF = 0x34
UOBJECT_FNAME_OFF = 0x2C
UFIELD_NEXT_OFF = 0x3C
USTRUCT_CHILDREN_OFF = 0x4C
UFUNCTION_FLAGS_OFF = 0xAC
UFUNCTION_PARMS_SIZE_OFF = 0xBE
UPROPERTY_ARRAYDIM_OFF = 0x40
UPROPERTY_ELEMENTSIZE_OFF = 0x44
UPROPERTY_FLAGS_OFF = 0x48
UPROPERTY_OFFSET_OFF = 0x60     # confirmed from PH dump: GameInfo.NumPlayers=0x240, NumBots=0x244
CPF_PARM = 0x80


class BioBotPreflightError(ValueError):
    pass


def _ptr(value):
    return isinstance(value, int) and 0x10000 <= value < 0x7FFF0000 and value % 4 == 0


def inspect_bio_addbots(hproc, game_info, *, read_u32, read_remote, construct_fname,
                        find_field):
    """Read-only, exact-build structural validation; never invokes a function."""
    if not _ptr(game_info):
        raise BioBotPreflightError("invalid authoritative GameInfo pointer")
    if read_remote(hproc, UOBJECT_PROCESS_EVENT_VA, len(PROCESS_EVENT_HEAD)) != PROCESS_EVENT_HEAD:
        raise BioBotPreflightError("unrecognized native UObject::ProcessEvent body")
    if read_remote(hproc, PROCESS_EVENT_RETURN_VA, 3) != PROCESS_EVENT_RETURN:
        raise BioBotPreflightError("unrecognized UObject::ProcessEvent calling convention")
    game_class = read_u32(hproc, game_info + UOBJECT_CLASS_OFF)
    if not _ptr(game_class):
        raise BioBotPreflightError("invalid native GameInfo class pointer")
    fn_name = construct_fname(hproc, None, "AddBots")
    meta = find_field(hproc, game_class, fn_name)
    if not meta or not _ptr(meta.get("field")):
        raise BioBotPreflightError("GameInfo.AddBots was not found in its class chain")
    function = int(meta["field"])
    if read_u32(hproc, function) != UFUNCTION_VTABLE:
        raise BioBotPreflightError("GameInfo.AddBots is not the verified UFunction class")
    raw = read_remote(hproc, function, 0xD0)
    if struct.unpack_from("<II", raw, UOBJECT_FNAME_OFF) != fn_name:
        raise BioBotPreflightError("reflected AddBots UFunction name differs")
    parms_size = struct.unpack_from("<H", raw, UFUNCTION_PARMS_SIZE_OFF)[0]
    flags = struct.unpack_from("<I", raw, UFUNCTION_FLAGS_OFF)[0]
    script_len = struct.unpack_from("<I", raw, 0x58)[0]
    script_thunk = struct.unpack_from("<I", raw, 0xC8)[0]
    # The user's captured UTGame.AddBots has flags 0x20202, 162 bytes of
    # executable UnrealScript and the stock generic script native thunk.
    # Do not dispatch an abstract declaration or an unrecognized handler.
    if not (flags & 0x2) or script_len < 16 or script_thunk != 0x0048DB10:
        raise BioBotPreflightError(
            f"unrecognized AddBots script binding flags=0x{flags:X} "
            f"size={script_len} thunk=0x{script_thunk:08X}"
        )
    if parms_size != 4:
        raise BioBotPreflightError(
            f"AddBots parameters are {parms_size} bytes rather than one int"
        )
    int_name = construct_fname(hproc, None, "IntProperty")
    prop = struct.unpack_from("<I", raw, USTRUCT_CHILDREN_OFF)[0]
    seen = set()
    param_count = 0
    checked = 0
    while _ptr(prop) and prop not in seen:
        seen.add(prop)
        checked += 1
        if checked > 32:
            raise BioBotPreflightError("AddBots UField chain exceeds safe bound")
        p = read_remote(hproc, prop, 0x70)
        classptr = struct.unpack_from("<I", p, UOBJECT_CLASS_OFF)[0]
        propflags = struct.unpack_from("<I", p, UPROPERTY_FLAGS_OFF)[0]
        if propflags & CPF_PARM:
            param_count += 1
            if (
                not _ptr(classptr)
                or struct.unpack("<II", read_remote(hproc, classptr + UOBJECT_FNAME_OFF, 8))
                   != int_name
                or struct.unpack_from("<I", p, UPROPERTY_ARRAYDIM_OFF)[0] != 1
                or struct.unpack_from("<I", p, UPROPERTY_ELEMENTSIZE_OFF)[0] != 4
                or struct.unpack_from("<I", p, UPROPERTY_OFFSET_OFF)[0] != 0
            ):
                raise BioBotPreflightError(
                    "AddBots UFunction parameter is not one int at offset zero"
                )
        prop = struct.unpack_from("<I", p, UFIELD_NEXT_OFF)[0]
    if param_count != 1:
        raise BioBotPreflightError(
            f"AddBots UFunction has {param_count} parameters, expected exactly one"
        )
    return {
        "function": function,
        "function_flags": flags,
        "script_length": script_len,
        "parms_size": parms_size,
        "parameter_count": param_count,
        "calling_convention": "PH UObject::ProcessEvent(thiscall; ret 0x0C)",
    }


def _code_ptr(value):
    """x86 instruction addresses are byte-addressed, never 4-byte aligned."""
    return type(value) is int and 0x10000 <= value < 0x7FFF0000


def build_addbots_trampoline(game_info, function, parameter_ptr, done_ptr, resume_eip):
    """Preserve the interrupted game-thread context around ProcessEvent.

    This stub uses ECX=this and pushes (Function, Parms, Result=NULL). The
    recovered exact-build ProcessEvent ends in ret 0x0C; it owns stack cleanup.
    """
    for name, value in (
        ("game_info", game_info), ("function", function),
        ("parameter_ptr", parameter_ptr), ("done_ptr", done_ptr),
        ("resume_eip", resume_eip),
    ):
        # Only UObject and native parameter-buffer pointers need 4-byte
        # alignment. An interrupted EIP often points into a function body
        # at an odd address and was previously rejected before AddBots ran.
        valid = _code_ptr(value) if name == "resume_eip" else _ptr(value)
        if not valid:
            raise BioBotPreflightError(
                f"invalid {name} pointer: 0x{int(value):08X}"
            )
    p = lambda n: struct.pack("<I", n)
    return (
        b"\x9c\x60"                         # pushfd; pushad
        + b"\xb9" + p(game_info)             # mov ecx, GameInfo
        + b"\x6a\x00"                        # push Result=NULL
        + b"\x68" + p(parameter_ptr)         # push Params
        + b"\x68" + p(function)              # push AddBots UFunction
        + b"\xb8" + p(UOBJECT_PROCESS_EVENT_VA)
        + b"\xff\xd0"                        # call UObject::ProcessEvent
        + b"\xc7\x05" + p(done_ptr) + p(1)  # done=1
        + b"\x61\x9d"                        # popad; popfd
        + b"\x68" + p(resume_eip) + b"\xc3" # push original EIP; ret
    )
