"""Exact-build Bio Pawn activation ABI preflight (no remote writes).

A stock TGTeamBot is an AIController, not a TGBioPlayerController. The
original Bio SpawnDefaultPawnFor casts to the latter. This opt-in experiment
uses the original *base* GameInfo.SpawnDefaultPawnFor to attempt one Pawn,
then the inherited UTBot.Possess only after engine actor checks pass.

Actual ProcessEvent execution is in AFDevLoader. No class spoofing, direct
Pawn pointer writes, fake lobby clients or latent MoveTo calls.
"""
from __future__ import annotations

import struct

try:
    from .afdev_bio_direct_spawn import (
        BioBotPreflightError, UFUNCTION_VTABLE, UOBJECT_PROCESS_EVENT_VA,
        PROCESS_EVENT_HEAD, PROCESS_EVENT_RETURN_VA, PROCESS_EVENT_RETURN,
    )
except ImportError:
    from afdev_bio_direct_spawn import (
        BioBotPreflightError, UFUNCTION_VTABLE, UOBJECT_PROCESS_EVENT_VA,
        PROCESS_EVENT_HEAD, PROCESS_EVENT_RETURN_VA, PROCESS_EVENT_RETURN,
    )

GNAMES = 0x02041B68
GNAMES_COUNT = 0x02041B6C
CLASS = 0x34
NAME = 0x2C
SUPER = 0x48
CHILDREN = 0x4C
NEXT = 0x3C
PARMS_SIZE = 0xBE
FLAGS = 0xAC
SCRIPT_LEN = 0x58
THUNK = 0xC8
CPF_PARM = 0x80
CPF_RETURN = 0x400


def ptr(n):
    return type(n) is int and 0x10000 <= n < 0x7FFF0000 and n % 4 == 0


def create_reflection(hproc, *, read_u32, read_remote):
    """Return local read-only helpers for the original PH UE3 reflection ABI."""
    table = read_u32(hproc, GNAMES)
    count = read_u32(hproc, GNAMES_COUNT)
    if not ptr(table) or not 0 < count < 1000000:
        raise BioBotPreflightError("invalid original UE3 name table")
    cache = {}

    def u(addr):
        if not ptr(addr):
            raise BioBotPreflightError("invalid reflected UObject address")
        return int(read_u32(hproc, addr))

    def obj_name(obj):
        if not ptr(obj):
            return None
        try:
            idx = u(obj + NAME)
            if not 0 <= idx < count:
                return None
            if idx not in cache:
                entry = u(table + idx * 4)
                if not 0x10000 <= entry < 0x7FFF0000:
                    cache[idx] = None
                else:
                    value = read_remote(hproc, entry + 16, 72).split(b"\x00", 1)[0]
                    cache[idx] = (
                        value.decode("ascii", "strict") if 0 < len(value) <= 64
                        else None
                    )
            return cache[idx]
        except (OSError, RuntimeError, ValueError, UnicodeDecodeError):
            return None

    def ancestry(cls):
        items, visited = [], set()
        for _ in range(20):
            if not ptr(cls) or cls in visited:
                break
            visited.add(cls)
            items.append((cls, obj_name(cls)))
            cls = u(cls + SUPER)
        return items

    def function(owner, name, *, parms_size, script_len, flags, params):
        for obj, cls_name in ancestry(owner):
            if cls_name != owner_name:
                continue
            field, visited = u(obj + CHILDREN), set()
            for _ in range(4096):
                if not ptr(field) or field in visited:
                    break
                visited.add(field)
                if obj_name(field) == name and u(field) == UFUNCTION_VTABLE:
                    raw = read_remote(hproc, field, 0xD0)
                    actual = (
                        struct.unpack_from("<H", raw, PARMS_SIZE)[0],
                        struct.unpack_from("<I", raw, SCRIPT_LEN)[0],
                        struct.unpack_from("<I", raw, FLAGS)[0],
                        struct.unpack_from("<I", raw, THUNK)[0],
                    )
                    expected = (parms_size, script_len, flags, 0x0048DB10)
                    if actual != expected:
                        raise BioBotPreflightError(
                            f"{owner_name}.{name} UFunction ABI changed: {actual!r}"
                        )
                    prop, seen, observed = struct.unpack_from("<I", raw, CHILDREN)[0], set(), []
                    for _ in range(48):
                        if not ptr(prop) or prop in seen:
                            break
                        seen.add(prop)
                        pclass = u(prop + CLASS)
                        b = read_remote(hproc, prop, 0x70)
                        field_flags = struct.unpack_from("<I", b, 0x48)[0]
                        if field_flags & CPF_PARM:
                            observed.append((
                                obj_name(prop), obj_name(pclass),
                                struct.unpack_from("<I", b, 0x60)[0],
                                struct.unpack_from("<I", b, 0x44)[0],
                                struct.unpack_from("<I", b, 0x40)[0],
                                bool(field_flags & CPF_RETURN),
                            ))
                        prop = struct.unpack_from("<I", b, NEXT)[0]
                    if observed != params:
                        raise BioBotPreflightError(
                            f"{owner_name}.{name} properties mismatch: {observed!r}"
                        )
                    return {"function": field, "function_flags": flags,
                            "parms_size": parms_size,
                            "declaring_class": owner_name, "name": name}
                field = u(field + NEXT)
            raise BioBotPreflightError(f"{owner_name}.{name} not declared on original class")
        raise BioBotPreflightError(f"native {owner_name} class not in hierarchy")

    # Keep the lookup explicit in the wrapper to avoid inherited override calls.
    def original_method(instance, owner_name_arg, func_name, **kwargs):
        nonlocal owner_name
        owner_name = owner_name_arg
        return function(u(instance + CLASS), func_name, **kwargs)

    owner_name = None
    return u, obj_name, ancestry, original_method


def preflight_base_spawn(hproc, game_info, bot_controller, start_actor, *,
                         read_u32, read_remote):
    """One real TGTeamBot + original Bio PlayerStart + base GameInfo UFunction."""
    if not all(map(ptr, (game_info, bot_controller, start_actor))):
        raise BioBotPreflightError("invalid native actor pointer")
    if read_remote(hproc, UOBJECT_PROCESS_EVENT_VA, len(PROCESS_EVENT_HEAD)) != PROCESS_EVENT_HEAD:
        raise BioBotPreflightError("unknown native ProcessEvent entry point")
    if read_remote(hproc, PROCESS_EVENT_RETURN_VA, len(PROCESS_EVENT_RETURN)) != PROCESS_EVENT_RETURN:
        raise BioBotPreflightError("unknown ProcessEvent calling convention")
    u, obj_name, ancestry, method = create_reflection(
        hproc, read_u32=read_u32, read_remote=read_remote)
    if obj_name(u(game_info + CLASS)) != "TGBioMatch":
        raise BioBotPreflightError("GameInfo not TGBioMatch")
    bot_chain = [name for _, name in ancestry(u(bot_controller + CLASS))]
    if bot_chain[0] != "TGTeamBot" or "UTBot" not in bot_chain:
        raise BioBotPreflightError("unverified TGTeamBot/UTBot class chain")
    if "TGBioPlayerController" in bot_chain:
        raise BioBotPreflightError("bot unexpectedly derives from Bio PlayerController")
    starts = [name for _, name in ancestry(u(start_actor + CLASS))]
    if starts[0] != "TGBioPlayerStart" or "PlayerStart" not in starts:
        raise BioBotPreflightError("spawn candidate not an original Bio PlayerStart")
    signature = method(
        game_info, "GameInfo", "SpawnDefaultPawnFor",
        parms_size=12, script_len=286, flags=0x00820002,
        params=[
            ("NewPlayer", "ObjectProperty", 0, 4, 1, False),
            ("StartSpot", "ObjectProperty", 4, 4, 1, False),
            ("ReturnValue", "ObjectProperty", 8, 4, 1, True),
        ])
    return {
        "signature": signature,
        "bot_controller": bot_controller,
        "start_actor": start_actor,
        "bot_class_chain": bot_chain,
        "start_class_chain": starts,
    }


def preflight_bot_possess(hproc, bot_controller, pawn, *,
                          read_u32, read_remote):
    """Validate the original inherited UTBot.Possess(Pawn, false) handler."""
    if not ptr(bot_controller) or not ptr(pawn):
        raise BioBotPreflightError("invalid bot or Pawn pointer")
    u, obj_name, ancestry, method = create_reflection(
        hproc, read_u32=read_u32, read_remote=read_remote)
    bot_chain = [name for _, name in ancestry(u(bot_controller + CLASS))]
    pawn_chain = [name for _, name in ancestry(u(pawn + CLASS))]
    if bot_chain[0] != "TGTeamBot" or "UTBot" not in bot_chain:
        raise BioBotPreflightError("bot is not inherited UTBot")
    if "Pawn" not in pawn_chain or "TGBioPlayerPawn_Content" not in pawn_chain:
        raise BioBotPreflightError("returned actor is not a Bio Player Pawn")
    signature = method(
        bot_controller, "UTBot", "Possess",
        parms_size=8, script_len=316, flags=0x00020002,
        params=[
            ("aPawn", "ObjectProperty", 0, 4, 1, False),
            ("bVehicleTransition", "BoolProperty", 4, 4, 1, False),
        ])
    return {"signature": signature, "pawn": pawn,
            "bot_controller": bot_controller, "pawn_class_chain": pawn_chain}
