"""Verify the original UE3 PVP default-bag fallback before accepting bag -1.

TGPVPGame.AddInventoryFor uses -1 as the unset-bag sentinel. The real
UnrealScript EX_JumpIfNot / EX_IntConst(-1) / EX_Let / EX_StructMember path
selects BagCharData.DefaultBagIndex. The UFunction and every referenced
UProperty are resolved from the running game; no bag IDs are fabricated,
and no UObject fields are written from Python.
"""
from __future__ import annotations

import struct

# The schema matches the original 32-bit UE3 PH executable.
UFUNC_SCRIPT_PTR = 0x54
UFUNC_SCRIPT_LENGTH = 0x58
MAX_SCRIPT = 8192
MIN_SCRIPT = 1500


class BagFallbackPreflightError(ValueError):
    pass


def _validate_property(hproc, address, name, *, read_u32, read_remote,
                       object_name):
    if not 0x10000 <= address < 0x7FFF0000 or address % 4:
        return False
    if object_name(address) != name:
        return False
    try:
        cls = int(read_u32(hproc, address + 0x34))
    except (OSError, RuntimeError, ValueError):
        return False
    return object_name(cls) == "IntProperty"


def verify_native_default_bag_fallback(hproc, signature, *, read_u32,
                                       read_remote, object_name):
    """Prove this *loaded* UFunction handles bag==-1 with default selection.

    This checks actual token positions and references rather than a lone -1
    string or assumed fixed absolute UProperty addresses. The reflected
    original PVP UFunction signature must be checked by the caller first.
    """
    if (
        not isinstance(signature, dict)
        or signature.get("declaring_class") != "TGPVPGame"
        or signature.get("name") != "AddInventoryFor"
        or signature.get("parms_size") != 4
    ):
        raise BagFallbackPreflightError("not the verified original PVP inventory function")
    fn = signature["function"]
    size = int(read_u32(hproc, fn + UFUNC_SCRIPT_LENGTH))
    script_ptr = int(read_u32(hproc, fn + UFUNC_SCRIPT_PTR))
    if not MIN_SCRIPT <= size <= MAX_SCRIPT or not 0x10000 <= script_ptr < 0x7FFF0000:
        raise BagFallbackPreflightError("original inventory bytecode unavailable")
    buf = read_remote(hproc, script_ptr, size)
    if len(buf) != size:
        raise BagFallbackPreflightError("truncated native UnrealScript body")
    candidates = []
    marker = bytes.fromhex("1DFFFFFFFF160F")
    scan = 0
    while True:
        at = buf.find(marker, scan)
        if at < 0:
            break
        scan = at + 1
        if at < 40 or at + 36 >= size:
            continue
        # EX_JumpIfNot 0x07, native integer equals 0x9A, EX_LocalVariable,
        # followed by the engine's 8-byte serialized UObject property operands.
        if (buf[at - 34] != 0x07 or buf[at - 31] != 0x9A
            or buf[at - 30] != 0x19 or buf[at - 20:at - 18] != b"\x09\x00"
            or buf[at - 10:at - 8] != b"\x00\x01"
            or buf[at + 7] != 0x00 or buf[at + 16] != 0x35):
            continue
        branch_target = struct.unpack_from("<H", buf, at - 33)[0]
        if not at < branch_target < size:
            continue
        getter_a = struct.unpack_from("<Q", buf, at - 18)[0]
        getter_b = struct.unpack_from("<Q", buf, at - 8)[0]
        destination = struct.unpack_from("<Q", buf, at + 8)[0]
        default_bag = struct.unpack_from("<Q", buf, at + 17)[0]
        struct_type = struct.unpack_from("<Q", buf, at + 25)[0]
        if getter_a != getter_b:
            continue
        if not _validate_property(
            hproc, getter_a, "iCurBagID",
            read_u32=read_u32, read_remote=read_remote, object_name=object_name
        ):
            continue
        if not _validate_property(
            hproc, destination, "DesiredBagIndex",
            read_u32=read_u32, read_remote=read_remote, object_name=object_name
        ):
            continue
        if not _validate_property(
            hproc, default_bag, "DefaultBagIndex",
            read_u32=read_u32, read_remote=read_remote, object_name=object_name
        ):
            continue
        if object_name(struct_type) != "BagCharData":
            continue
        candidates.append({
            "sentinel_offset": at,
            "branch_target": branch_target,
            "default_bag_source": "BagCharData.DefaultBagIndex",
            "destination": "DesiredBagIndex",
            "comparison": "iCurBagID == -1",
        })
    if len(candidates) != 1:
        raise BagFallbackPreflightError(
            "original -1 default-bag branch not uniquely verified"
        )
    return {
        "status": "verified_native_default_bag_fallback",
        "original_function": "TGPVPGame.AddInventoryFor",
        "branch": candidates[0],
    }
