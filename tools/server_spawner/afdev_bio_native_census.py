"""Bounded, read-only census of AFDEV's original UE3 bot controllers.

The original Assault Fire PH dump verifies:
 UWorld.PersistentLevel = +0x50, ULevel.Actors TArray = +0x3c
 UObject.Class = +0x34, UObject.FNameIndex = +0x2c,
 UStruct.Super = +0x48, and GNames = *(0x02041B68).
No memory mutation, actor spawning, or arbitrary object construction occurs.
"""
from __future__ import annotations

import struct

GNAMES_PTR_VA = 0x02041B68
GNAMES_COUNT_VA = 0x02041B6C
UWORLD_LEVEL = 0x50
ULEVEL_ACTORS = 0x3C
UOBJECT_CLASS = 0x34
UOBJECT_NAME = 0x2C
USTRUCT_SUPER = 0x48
USTRUCT_CHILDREN = 0x4C
UFIELD_NEXT = 0x3C
UPROPERTY_OFFSET = 0x60
AI_CONTROLLER_TYPES = frozenset(("UTBot", "TGBot", "TGTeamBot"))
MAX_ACTORS = 65536
MAX_CLASS_CHAIN = 20
MAX_NAME_COUNT = 1000000
MAX_BOTS_REPORTED = 32


def _valid_ptr(address):
    return isinstance(address, int) and 0x10000 <= address < 0x7FFF0000 and address % 4 == 0


def scan_native_bot_controllers(hproc, gworld, game_info, *,
                                read_u32, read_remote):
    """Return observed native controller and Pawn identities; never imply AI works.

    All child pointers are untrusted even when supplied by the game. An
    unreadable, overlarge or inconsistent array fails closed without allocating
    from attacker-influenced lengths.
    """
    result = {
        "status": "not_scanned", "actor_count": None,
        "recognized_bot_controllers": 0, "possessed_bot_pawns": 0,
        "bot_controllers": [], "truncated": False,
    }
    if not _valid_ptr(gworld) or not _valid_ptr(game_info):
        result["status"] = "invalid_authority_pointers"
        return result

    def u(address):
        return int(read_u32(hproc, address))

    def safe_u(address):
        try:
            return u(address) if _valid_ptr(address) else None
        except (OSError, ValueError, RuntimeError):
            return None

    try:
        names = u(GNAMES_PTR_VA)
        name_count = u(GNAMES_COUNT_VA)
        level = u(gworld + UWORLD_LEVEL)
        if not _valid_ptr(names) or not _valid_ptr(level):
            result["status"] = "native_world_or_name_table_missing"
            return result
        if not 0 < name_count < MAX_NAME_COUNT:
            result["status"] = "invalid_name_table_length"
            return result
        actor_data, count, capacity = struct.unpack(
            "<III", read_remote(hproc, level + ULEVEL_ACTORS, 12)
        )
        if count > MAX_ACTORS or capacity < count or capacity > MAX_ACTORS:
            result["status"] = "invalid_actor_array_length"
            return result
        if count and not _valid_ptr(actor_data):
            result["status"] = "invalid_actor_array_pointer"
            return result
        if read_u32(hproc, game_info + UOBJECT_CLASS) == 0:
            result["status"] = "invalid_authoritative_gameinfo_class"
            return result
        result["actor_count"] = count
        if count == 0:
            result["status"] = "empty_native_actor_array"
            return result

        # Gather actor pointers once. All class/name reads stay bounded.
        array = read_remote(hproc, actor_data, count * 4)
        actors = struct.unpack("<" + "I" * count, array)
        name_cache = {}
        class_cache = {}
        bot_pawn_fields = {}

        def class_name(clsptr):
            index = safe_u(clsptr + UOBJECT_NAME) if _valid_ptr(clsptr) else None
            if index is None or index >= name_count:
                return None
            if index not in name_cache:
                name_ptr = safe_u(names + 4 * index)
                if name_ptr is None:
                    name_cache[index] = None
                else:
                    try:
                        raw = read_remote(hproc, name_ptr + 16, 70)
                        head = raw.split(b"\x00", 1)[0]
                        if not head or len(head) > 64:
                            name_cache[index] = None
                        else:
                            name_cache[index] = head.decode("ascii", "strict")
                    except (OSError, RuntimeError, UnicodeDecodeError, ValueError):
                        name_cache[index] = None
            return name_cache[index]

        def native_bot_base(clsptr):
            if clsptr in class_cache:
                return class_cache[clsptr]
            chain = set()
            current = clsptr
            answer = None
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(current) or current in chain:
                    break
                chain.add(current)
                label = class_name(current)
                if label in AI_CONTROLLER_TYPES:
                    answer = label
                    break
                current = safe_u(current + USTRUCT_SUPER)
            class_cache[clsptr] = answer
            return answer

        def find_pawn_offset(cls):
            # Walk native UClass metadata with ReadProcessMemory only. Calling
            # a live FName constructor would inject another UE3 game-thread
            # trampoline and make this census no longer read-only.
            owner = cls
            owners_seen = set()
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(owner) or owner in owners_seen:
                    break
                owners_seen.add(owner)
                field = safe_u(owner + USTRUCT_CHILDREN)
                fields_seen = set()
                for _ in range(4096):
                    if not _valid_ptr(field) or field in fields_seen:
                        break
                    fields_seen.add(field)
                    if class_name(field) == "Pawn":
                        propclass = safe_u(field + UOBJECT_CLASS)
                        if class_name(propclass) == "ObjectProperty":
                            size = safe_u(field + 0x44)
                            dim = safe_u(field + 0x40)
                            offset = safe_u(field + UPROPERTY_OFFSET)
                            if (size, dim) == (4, 1) and offset is not None:
                                if 0x40 <= offset < 0x4000 and offset % 4 == 0:
                                    return offset
                    field = safe_u(field + UFIELD_NEXT)
                owner = safe_u(owner + USTRUCT_SUPER)
            return None

        for actor in actors:
            if not _valid_ptr(actor):
                continue
            cls = safe_u(actor + UOBJECT_CLASS)
            if not _valid_ptr(cls):
                continue
            bot_type = native_bot_base(cls)
            if bot_type is None:
                continue
            result["recognized_bot_controllers"] += 1
            if cls not in bot_pawn_fields:
                bot_pawn_fields[cls] = find_pawn_offset(cls)
            offset = bot_pawn_fields[cls]
            pawn = safe_u(actor + offset) if offset is not None else None
            if _valid_ptr(pawn):
                pawn_class = safe_u(pawn + UOBJECT_CLASS)
                if not _valid_ptr(pawn_class):
                    pawn = None
            if pawn:
                result["possessed_bot_pawns"] += 1
            if len(result["bot_controllers"]) < MAX_BOTS_REPORTED:
                result["bot_controllers"].append({
                    "controller": f"0x{actor:08X}",
                    "class": class_name(cls),
                    "bot_family": bot_type,
                    "pawn": f"0x{pawn:08X}" if pawn else None,
                })
            else:
                result["truncated"] = True

        result["status"] = "native_actor_census_completed"
    except (OSError, ValueError, RuntimeError, TypeError, struct.error) as exc:
        result["status"] = "native_actor_scan_unavailable"
        result["reason"] = f"{type(exc).__name__}: {exc}"
    return result
