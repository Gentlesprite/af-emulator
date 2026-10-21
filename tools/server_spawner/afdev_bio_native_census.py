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
        "bot_controllers": [], "bio_player_controllers": [], "truncated": False,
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
        derived_cache = {}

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

        def derives_from(clsptr, base_name):
            key = (clsptr, base_name)
            if key in derived_cache:
                return derived_cache[key]
            cur, seen_classes, matched = clsptr, set(), False
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(cur) or cur in seen_classes:
                    break
                seen_classes.add(cur)
                if class_name(cur) == base_name:
                    matched = True
                    break
                cur = safe_u(cur + USTRUCT_SUPER)
            derived_cache[key] = matched
            return matched

        def class_ancestry(clsptr):
            """Bounded authoritative UClass.Super chain; never guess inheritance."""
            names_found, visited, cur = [], set(), clsptr
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(cur) or cur in visited:
                    break
                visited.add(cur)
                label = class_name(cur)
                if not label:
                    break
                names_found.append(label)
                cur = safe_u(cur + USTRUCT_SUPER)
            return names_found

        property_offsets = {}

        def property_offset(cls, prop_name, expected_class):
            # Read-only metadata walk, including inherited properties; never
            # invoke the FName constructor while inspecting a running match.
            key = (cls, prop_name, expected_class)
            if key in property_offsets:
                return property_offsets[key]
            owner, owners_seen = cls, set()
            answer = None
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(owner) or owner in owners_seen:
                    break
                owners_seen.add(owner)
                field, fields_seen = safe_u(owner + USTRUCT_CHILDREN), set()
                for _ in range(4096):
                    if not _valid_ptr(field) or field in fields_seen:
                        break
                    fields_seen.add(field)
                    if class_name(field) == prop_name:
                        propclass = safe_u(field + UOBJECT_CLASS)
                        if class_name(propclass) == expected_class:
                            size = safe_u(field + 0x44)
                            dim = safe_u(field + 0x40)
                            offset = safe_u(field + UPROPERTY_OFFSET)
                            if (size, dim) == (4, 1) and offset is not None:
                                if 0x40 <= offset < 0x4000 and offset % 4 == 0:
                                    answer = offset
                                    break
                    field = safe_u(field + UFIELD_NEXT)
                if answer is not None:
                    break
                owner = safe_u(owner + USTRUCT_SUPER)
            property_offsets[key] = answer
            return answer

        fields_cache = {}

        def reflected_field(cls, name, type_name, size):
            """Return (offset, field UObject pointer) for a verified UE3 field."""
            key = (cls, name, type_name, size)
            if key in fields_cache:
                return fields_cache[key]
            owner, visited = cls, set()
            found = None
            for _ in range(MAX_CLASS_CHAIN):
                if not _valid_ptr(owner) or owner in visited:
                    break
                visited.add(owner)
                field, seen = safe_u(owner + USTRUCT_CHILDREN), set()
                for _ in range(4096):
                    if not _valid_ptr(field) or field in seen:
                        break
                    seen.add(field)
                    if (
                        class_name(field) == name
                        and class_name(safe_u(field + UOBJECT_CLASS)) == type_name
                        and safe_u(field + 0x40) == 1
                        and safe_u(field + 0x44) == size
                    ):
                        off = safe_u(field + UPROPERTY_OFFSET)
                        if off is not None and 0 <= off < 0x4000 and off % 4 == 0:
                            found = (off, field)
                            break
                    field = safe_u(field + UFIELD_NEXT)
                if found is not None:
                    break
                owner = safe_u(owner + USTRUCT_SUPER)
            fields_cache[key] = found
            return found

        def read_pri_equipment(pri):
            """Only count equipped item IDs, never dump private inventory IDs."""
            if not _valid_ptr(pri):
                return {"status": "unavailable"}
            cls = safe_u(pri + UOBJECT_CLASS)
            a = reflected_field(cls, "CharInfo", "StructProperty", 232)
            if a is None:
                return {"status": "CharInfo_not_reflected"}
            struct_a = safe_u(a[1] + 0x84)
            if class_name(struct_a) != "AvatarCharInfo":
                return {"status": "unexpected_CharInfo_struct"}
            b = reflected_field(struct_a, "CharData", "StructProperty", 52)
            if b is None:
                return {"status": "CharData_not_reflected"}
            struct_b = safe_u(b[1] + 0x84)
            if class_name(struct_b) != "AvatarCharData":
                return {"status": "unexpected_CharData_struct"}
            z = reflected_field(struct_b, "ItemEquipItemIDs", "ArrayProperty", 12)
            if z is None:
                return {"status": "ItemEquipItemIDs_not_reflected"}
            total_offset = a[0] + b[0] + z[0]
            if total_offset > 0x4000:
                return {"status": "invalid_array_offset"}
            try:
                addr, num, maximum = struct.unpack(
                    "<III", read_remote(hproc, pri + total_offset, 12)
                )
            except (OSError, ValueError, RuntimeError, struct.error):
                return {"status": "array_unreadable"}
            if num > maximum or maximum > 4096:
                return {"status": "array_metadata_invalid"}
            if num > 0 and not _valid_ptr(addr):
                return {"status": "array_pointer_invalid"}
            return {
                "status": "read_only_array_count",
                "offset": total_offset,
                "count": num,
                "capacity": maximum,
            }

        def read_pri_match_state(pri):
            """Read the original PRI's team and bag identifiers, never UIN.

            This determines whether Bio's invalid Teams[-1] is associated
            with a missing/invalid TeamInfo or arises later in game rules.
            All offsets are located through exact UE3 UProperty reflection.
            """
            if not _valid_ptr(pri):
                return {"status": "unavailable"}
            pri_cls = safe_u(pri + UOBJECT_CLASS)
            if not _valid_ptr(pri_cls):
                return {"status": "invalid_pri_class"}
            state = {"status": "read_only_pri_match_state"}
            team_field = reflected_field(
                pri_cls, "Team", "ObjectProperty", 4
            )
            if team_field is None:
                state["team_status"] = "property_not_reflected"
            else:
                raw_team = safe_u(pri + team_field[0])
                if raw_team == 0:
                    state.update({
                        "team_status": "null", "team_class": None,
                        "team_index": None,
                    })
                elif _valid_ptr(raw_team):
                    team_cls = safe_u(raw_team + UOBJECT_CLASS)
                    if _valid_ptr(team_cls) and derives_from(team_cls, "TeamInfo"):
                        index_field = reflected_field(
                            team_cls, "TeamIndex", "IntProperty", 4
                        )
                        if index_field is None:
                            state["team_status"] = "team_index_not_reflected"
                        else:
                            try:
                                raw = read_remote(
                                    hproc, raw_team + index_field[0], 4
                                )
                                state["team_index"] = struct.unpack("<i", raw)[0]
                                state["team_status"] = "reflected_team_index"
                            except (OSError, RuntimeError, ValueError, struct.error):
                                state["team_status"] = "team_index_unreadable"
                        state["team_class"] = class_name(team_cls)
                        if state.get("team_status") == "reflected_team_index":
                            state["team_pointer"] = f"0x{raw_team:08X}"
                    else:
                        state["team_status"] = "unexpected_team_class"
                else:
                    state["team_status"] = "invalid_team_pointer"
            bag_field = reflected_field(
                pri_cls, "iCurBagID", "IntProperty", 4
            )
            if bag_field is not None:
                try:
                    raw = read_remote(
                        hproc, pri + bag_field[0], 4
                    )
                    state["bag_id"] = struct.unpack("<i", raw)[0]
                except (OSError, RuntimeError, ValueError, struct.error):
                    state["bag_id"] = None
            else:
                state["bag_id"] = None
            return state

        def actor_location(actor, cls):
            """Read-only native Actor.Location for spawn-distance diagnostics.

            An arbitrary first TGBioZombieStart is not equivalent to the
            original ChoosePlayerStart for the current team/round. Capture
            real positions without teleporting or editing the actor.
            """
            field = reflected_field(cls, "Location", "StructProperty", 12)
            if field is None:
                return None
            try:
                coords = struct.unpack(
                    "<fff", read_remote(hproc, actor + field[0], 12)
                )
                if not all(abs(x) < 10000000 for x in coords):
                    return None
                return [round(x, 2) for x in coords]
            except (OSError, ValueError, RuntimeError, struct.error):
                return None

        def actor_lifecycle_fields(actor, cls):
            """Read validated original UE3 Actor death/destruction state."""
            if not _valid_ptr(actor) or not _valid_ptr(cls):
                return {"status": "invalid_actor"}
            info = {"status": "read_only_actor_lifecycle"}
            for field_name in ("bDeleteMe", "bPendingDelete", "bTearOff"):
                ref = reflected_field(cls, field_name, "BoolProperty", 4)
                if ref is None:
                    info[field_name] = None
                    continue
                mask = safe_u(ref[1] + 0x84)
                storage = safe_u(actor + ref[0])
                info[field_name] = (
                    bool(storage & mask)
                    if storage is not None and mask is not None
                    and mask > 0 and mask & (mask - 1) == 0
                    else None
                )
            lifespan = reflected_field(cls, "LifeSpan", "FloatProperty", 4)
            if lifespan is not None:
                try:
                    raw = read_remote(hproc, actor + lifespan[0], 4)
                    value = struct.unpack("<f", raw)[0]
                    info["lifespan_seconds"] = (
                        round(value, 4)
                        if 0 <= value < 1000000 else None
                    )
                except (OSError, RuntimeError, ValueError, struct.error):
                    info["lifespan_seconds"] = None
            health = reflected_field(cls, "Health", "IntProperty", 4)
            if health is not None:
                try:
                    raw = read_remote(hproc, actor + health[0], 4)
                    info["health"] = struct.unpack("<i", raw)[0]
                except (OSError, RuntimeError, ValueError, struct.error):
                    info["health"] = None
            return info

        game_class = safe_u(game_info + UOBJECT_CLASS)
        default_pawn_offset = property_offset(
            game_class, "DefaultPawnClass", "ClassProperty"
        )
        result["gameinfo_default_pawn_class_property_offset"] = default_pawn_offset
        result["gameinfo_default_pawn_class"] = (
            class_name(safe_u(game_info + default_pawn_offset))
            if default_pawn_offset is not None else None
        )
        # TGGame.AddDefaultInventoryEx iterates the original GameInfo
        # DefaultInventory class array. Capture only validated class names
        # and the bounded count, not user-owned loadouts or item identifiers.
        defaults = {"status": "not_reflected", "count": None, "classes": []}
        array_field = reflected_field(
            game_class, "DefaultInventory", "ArrayProperty", 12
        )
        if array_field is not None:
            try:
                data, num, capacity = struct.unpack(
                    "<III", read_remote(hproc, game_info + array_field[0], 12)
                )
                defaults["property_offset"] = array_field[0]
                defaults["raw_count"] = num
                defaults["raw_capacity"] = capacity
                if num > capacity:
                    defaults["status"] = "invalid_original_inventory_array"
                elif capacity > 64:
                    defaults["status"] = "unsupported_large_default_inventory_array"
                elif num and not _valid_ptr(data):
                    defaults["status"] = "unreadable_original_inventory_array"
                else:
                    ptrs = (
                        struct.unpack("<" + "I" * num,
                                      read_remote(hproc, data, num * 4))
                        if num else ()
                    )
                    classes = []
                    for ref in ptrs:
                        if not _valid_ptr(ref) or not derives_from(ref, "Inventory"):
                            classes = []
                            defaults["status"] = "invalid_original_inventory_class"
                            break
                        classes.append(class_name(ref))
                    else:
                        defaults["status"] = "verified_original_class_list"
                    defaults["count"] = num
                    defaults["classes"] = classes
            except (OSError, ValueError, RuntimeError, struct.error):
                defaults["status"] = "original_inventory_array_unreadable"
        result["gameinfo_default_inventory"] = defaults

        # A failed RestartPlayer may mean no PlayerStart exists, the Pawn
        # spawn itself failed, or the Pawn exists but was never possessed.
        # Classify the same authoritative actor array without writing or
        # calling any UE3 function. Do not infer a spawn-failure *cause*
        # from these counts alone.
        result["spawn_environment"] = {
            "player_start_count": 0,
            "pawn_actor_count": 0,
            "unpossessed_pawn_count": 0,
            "player_start_examples": [],
            "pawn_examples": [],
        }
        for actor in actors:
            if not _valid_ptr(actor):
                continue
            cls = safe_u(actor + UOBJECT_CLASS)
            if not _valid_ptr(cls):
                continue
            environment = result["spawn_environment"]
            # Native player-controller lifecycles cannot be inferred from the
            # stock TGTeamBot actor census. Observe real Bio controllers
            # separately, including a sessionless experimental controller.
            if derives_from(cls, "TGBioPlayerController"):
                pawn_off = property_offset(cls, "Pawn", "ObjectProperty")
                pri_off = property_offset(
                    cls, "PlayerReplicationInfo", "ObjectProperty"
                )
                session_off = property_offset(cls, "Player", "ObjectProperty")
                pc_pawn = safe_u(actor + pawn_off) if pawn_off is not None else None
                pc_pri = safe_u(actor + pri_off) if pri_off is not None else None
                pc_player = safe_u(actor + session_off) if session_off is not None else None
                # TGGame.RestartPlayer and TGTeamGame.RestartPlayer check this
                # exact original boolean: a sessionless spawned PC may wait
                # forever for a client load-completion signal.
                loading_flag = reflected_field(
                    cls, "bWaitingLoadingProcessComplete", "BoolProperty", 4
                )
                loading_state = None
                if loading_flag is not None:
                    word = safe_u(actor + loading_flag[0])
                    mask = safe_u(loading_flag[1] + 0x84)
                    if (
                        word is not None and mask is not None and mask > 0
                        and mask & (mask - 1) == 0
                    ):
                        loading_state = bool(word & mask)
                if len(result["bio_player_controllers"]) < 16:
                    result["bio_player_controllers"].append({
                        "controller": f"0x{actor:08X}",
                        "class": class_name(cls),
                        "class_chain": class_ancestry(cls),
                        "pawn": f"0x{pc_pawn:08X}" if _valid_ptr(pc_pawn) else None,
                        "has_player_replication_info": _valid_ptr(pc_pri),
                        "has_session_player_object": _valid_ptr(pc_player),
                        "player_object_property_reflected": session_off is not None,
                        "waiting_for_client_load_complete": loading_state,
                        "waiting_for_client_load_property_reflected": loading_flag is not None,
                        "pri_match_state": read_pri_match_state(pc_pri),
                        # Read-only equipment array *count*, not account,
                        # weapon IDs or copied human inventory. This explains
                        # whether a sessionless Bio PRI has any original loadout
                        # data before trying a future server-side equip path.
                        "pri_equipment": read_pri_equipment(pc_pri),
                        "pri_class_chain": (
                            class_ancestry(safe_u(pc_pri + UOBJECT_CLASS))
                            if _valid_ptr(pc_pri) else []
                        ),
                        "lifecycle": actor_lifecycle_fields(actor, cls),
                    })
            if derives_from(cls, "PlayerStart"):
                environment["player_start_count"] += 1
                if len(environment["player_start_examples"]) < 8:
                    environment["player_start_examples"].append({
                        "actor": f"0x{actor:08X}",
                        "class": class_name(cls),
                        "location": actor_location(actor, cls),
                    })
            if derives_from(cls, "Pawn"):
                environment["pawn_actor_count"] += 1
                owner_off = property_offset(cls, "Controller", "ObjectProperty")
                owner = safe_u(actor + owner_off) if owner_off is not None else None
                if owner_off is not None and owner == 0:
                    environment["unpossessed_pawn_count"] += 1
                if len(environment["pawn_examples"]) < 12:
                    human_pri = None
                    if _valid_ptr(owner):
                        owner_cls = safe_u(owner + UOBJECT_CLASS)
                        poff = property_offset(
                            owner_cls, "PlayerReplicationInfo", "ObjectProperty"
                        )
                        if poff is not None:
                            human_pri = safe_u(owner + poff)
                    weapon_off = property_offset(cls, "Weapon", "ObjectProperty")
                    weapon = safe_u(actor + weapon_off) if weapon_off is not None else None
                    weapon_cls = safe_u(weapon + UOBJECT_CLASS) if _valid_ptr(weapon) else None
                    inventory_off = property_offset(
                        cls, "InvManager", "ObjectProperty"
                    )
                    if inventory_off is None:
                        inventory_off = property_offset(
                            cls, "InventoryManager", "ObjectProperty"
                        )
                    inventory = safe_u(actor + inventory_off) if inventory_off is not None else None
                    inventory_cls = safe_u(inventory + UOBJECT_CLASS) if _valid_ptr(inventory) else None
                    chain_off = property_offset(
                        inventory_cls, "InventoryChain", "ObjectProperty"
                    ) if _valid_ptr(inventory_cls) else None
                    chain = safe_u(inventory + chain_off) if (
                        _valid_ptr(inventory) and chain_off is not None
                    ) else None
                    chain_cls = safe_u(chain + UOBJECT_CLASS) if _valid_ptr(chain) else None
                    environment["pawn_examples"].append({
                        "pawn": f"0x{actor:08X}",
                        "class": class_name(cls),
                        "location": actor_location(actor, cls),
                        "lifecycle": actor_lifecycle_fields(actor, cls),
                        "controller_property_offset": owner_off,
                        "controller_raw_pointer": (
                            f"0x{owner:08X}" if owner is not None else None
                        ),
                        "weapon_property_offset": weapon_off,
                        "weapon_pointer": (
                            f"0x{weapon:08X}" if _valid_ptr(weapon_cls) else None
                        ),
                        "weapon_class": (
                            class_name(weapon_cls) if _valid_ptr(weapon_cls) else None
                        ),
                        "inventory_property_offset": inventory_off,
                        "inventory_manager_pointer": (
                            f"0x{inventory:08X}" if _valid_ptr(inventory_cls) else None
                        ),
                        "inventory_manager_class": (
                            class_name(inventory_cls) if _valid_ptr(inventory_cls) else None
                        ),
                        "inventory_manager_class_chain": (
                            class_ancestry(inventory_cls) if _valid_ptr(inventory_cls) else []
                        ),
                        "inventory_chain_property_offset": chain_off,
                        "inventory_chain_pointer": (
                            f"0x{chain:08X}" if _valid_ptr(chain_cls) else None
                        ),
                        "inventory_chain_class": (
                            class_name(chain_cls) if _valid_ptr(chain_cls) else None
                        ),
                        "controller_pri_loadout": read_pri_equipment(human_pri),
                        "controller_pri_match_state": read_pri_match_state(human_pri),
                        "controller_class_chain": class_ancestry(
                            safe_u(owner + UOBJECT_CLASS)
                        ) if _valid_ptr(owner) else [],
                    })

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
                bot_pawn_fields[cls] = property_offset(cls, "Pawn", "ObjectProperty")
            offset = bot_pawn_fields[cls]
            pawn_raw = safe_u(actor + offset) if offset is not None else None
            pawn = pawn_raw if _valid_ptr(pawn_raw) else None
            pawn_class_name = None
            if pawn:
                pawn_class = safe_u(pawn + UOBJECT_CLASS)
                if not _valid_ptr(pawn_class):
                    pawn = None
                else:
                    pawn_class_name = class_name(pawn_class)
            if pawn:
                result["possessed_bot_pawns"] += 1
            pri_off = property_offset(cls, "PlayerReplicationInfo", "ObjectProperty")
            pri_raw = safe_u(actor + pri_off) if pri_off is not None else None
            pri_cls = safe_u(pri_raw + UOBJECT_CLASS) if _valid_ptr(pri_raw) else None
            pawn_class_off = property_offset(cls, "PawnClass", "ClassProperty")
            pawn_class = (
                safe_u(actor + pawn_class_off)
                if pawn_class_off is not None else None
            )
            # Expose only raw PRI boolean storage and the reflected bitmask.
            # A nonzero raw DWORD alone is NOT a true Boolean in UE3 since
            # several BoolProperty fields can share the same storage word.
            pri_flags = {}
            if _valid_ptr(pri_raw) and _valid_ptr(pri_cls):
                for flag in (
                    "bBot", "bWaitingPlayer", "bOutOfLives",
                    "bOnlySpectator", "bIsSpectator", "bDead",
                ):
                    field_off = property_offset(pri_cls, flag, "BoolProperty")
                    if field_off is None:
                        continue
                    raw_word = safe_u(pri_raw + field_off)
                    reflected = reflected_field(pri_cls, flag, "BoolProperty", 4)
                    mask = safe_u(reflected[1] + 0x84) if reflected else None
                    # The original exact-build UE3 UBoolProperty stores the
                    # bitmask at +0x84; reject invalid/multi-bit values.
                    valid_mask = (
                        mask is not None and mask > 0
                        and mask & (mask - 1) == 0
                    )
                    pri_flags[flag] = {
                        "offset": field_off,
                        "raw_word": (
                            f"0x{raw_word:08X}" if raw_word is not None else None
                        ),
                        "bitmask": f"0x{mask:08X}" if valid_mask else None,
                        "value": bool(raw_word & mask) if (
                            raw_word is not None and valid_mask
                        ) else None,
                    }
            if len(result["bot_controllers"]) < MAX_BOTS_REPORTED:
                result["bot_controllers"].append({
                    "controller": f"0x{actor:08X}",
                    "class": class_name(cls),
                    "lifecycle": actor_lifecycle_fields(actor, cls),
                    "bot_family": bot_type,
                    "controller_class_chain": class_ancestry(cls),
                    "is_bio_player_controller_subclass": derives_from(
                        cls, "TGBioPlayerController"
                    ),
                    "pawn": f"0x{pawn:08X}" if pawn else None,
                    "pawn_class": pawn_class_name,
                    "pawn_in_active_actor_array": (
                        pawn in actors if pawn else False
                    ),
                    "pawn_property_offset": offset,
                    "pawn_raw_pointer": (
                        f"0x{pawn_raw:08X}" if pawn_raw is not None else None
                    ),
                    "pawn_status": (
                        "property_not_found" if offset is None else
                        "unreadable_property" if pawn_raw is None else
                        "not_possessed" if pawn_raw == 0 else
                        "invalid_pawn_object" if not pawn else
                        "possessed"
                    ),
                    "pri_property_offset": pri_off,
                    "pri_pointer": (
                        f"0x{pri_raw:08X}" if _valid_ptr(pri_cls) else None
                    ),
                    "pri_class": class_name(pri_cls) if _valid_ptr(pri_cls) else None,
                    "pri_class_chain": class_ancestry(pri_cls) if _valid_ptr(pri_cls) else [],
                    "pri_raw_boolean_fields": pri_flags,
                    "pri_loadout": read_pri_equipment(pri_raw),
                    "pri_match_state": read_pri_match_state(pri_raw),
                    "controller_pawn_class_property_offset": pawn_class_off,
                    "controller_pawn_class": (
                        class_name(pawn_class) if _valid_ptr(pawn_class) else None
                    ),
                })
            else:
                result["truncated"] = True

        result["status"] = "native_actor_census_completed"
    except (OSError, ValueError, RuntimeError, TypeError, struct.error) as exc:
        result["status"] = "native_actor_scan_unavailable"
        result["reason"] = f"{type(exc).__name__}: {exc}"
    return result
