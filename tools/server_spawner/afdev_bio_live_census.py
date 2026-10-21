#!/usr/bin/env python3
"""Read-only Bio bot / pawn diagnosis on an already-running AFDEV server.

Windows: py -3.12 tools/server_spawner/afdev_bio_live_census.py \
    --ready-file "C:\\...\\room-1-slot-0\\SESSION_READY.json"

No restart, game-thread injection, remote allocation, or process write access.
Only OpenProcess(PROCESS_VM_READ|PROCESS_QUERY_LIMITED_INFORMATION) and
ReadProcessMemory are required; safe against stale/mismatched ready files.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time

try:
    from .afdev_bio_native_census import (
        GNAMES_PTR_VA, GNAMES_COUNT_VA, UOBJECT_CLASS, UOBJECT_NAME,
        UWORLD_LEVEL, ULEVEL_ACTORS, scan_native_bot_controllers,
    )
    from .afdev_bio_script_probe import inspect_live_game_scripts
except ImportError:
    from afdev_bio_native_census import (
        GNAMES_PTR_VA, GNAMES_COUNT_VA, UOBJECT_CLASS, UOBJECT_NAME,
        UWORLD_LEVEL, ULEVEL_ACTORS, scan_native_bot_controllers,
    )
    from afdev_bio_script_probe import inspect_live_game_scripts

GWORLD_GLOBAL = 0x02066BF8
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _u32(read_remote, address):
    return struct.unpack("<I", read_remote(None, address, 4))[0]


def find_authoritative_gameinfo(hproc, gworld, target_class, *,
                                read_u32, read_remote):
    """Find the exact GameInfo *actor* from GWorld's current level actor list.

    Uses only an active level's TArray and GNames; never guesses an object
    address or invokes UE3. A nonunique/mismatched class fails closed.
    """
    if not 0x10000 <= gworld < 0x7FFF0000 or gworld % 4:
        raise ValueError("invalid native world pointer")
    if target_class not in ("TGBioMatch", "TGBio2Match", "TGSVGame"):
        raise ValueError("unsupported native game class")
    names = read_u32(hproc, GNAMES_PTR_VA)
    count_names = read_u32(hproc, GNAMES_COUNT_VA)
    level = read_u32(hproc, gworld + UWORLD_LEVEL)
    if not 0x10000 <= names < 0x7FFF0000 or not 0 < count_names < 1000000:
        raise ValueError("unverified FName table")
    if not 0x10000 <= level < 0x7FFF0000:
        raise ValueError("unverified GWorld.PersistentLevel")
    actors, count, max_count = struct.unpack(
        "<III", read_remote(hproc, level + ULEVEL_ACTORS, 12)
    )
    if not 0 < count <= max_count <= 65536:
        raise ValueError("invalid level actor array")
    if actors < 0x10000 or actors % 4:
        raise ValueError("invalid level actor buffer")
    pointers = struct.unpack(
        "<" + "I" * count, read_remote(hproc, actors, 4 * count)
    )
    decoded = {}

    def class_name(actor):
        try:
            if not 0x10000 <= actor < 0x7FFF0000:
                return None
            cls = read_u32(hproc, actor + UOBJECT_CLASS)
            if not 0x10000 <= cls < 0x7FFF0000:
                return None
            idx = read_u32(hproc, cls + UOBJECT_NAME)
            if not 0 <= idx < count_names:
                return None
            if idx not in decoded:
                ptr = read_u32(hproc, names + 4 * idx)
                value = read_remote(hproc, ptr + 16, 80)
                name = value.split(b"\x00", 1)[0]
                decoded[idx] = (
                    name.decode("ascii", "strict") if 0 < len(name) <= 64
                    else None
                )
            return decoded[idx]
        except (OSError, ValueError, RuntimeError, UnicodeDecodeError):
            return None

    matches = [addr for addr in pointers if class_name(addr) == target_class]
    if len(matches) != 1:
        raise ValueError(
            f"expected one native {target_class} GameInfo actor, found {len(matches)}"
        )
    return matches[0]


def capture_live_snapshot(ready_file: Path, *, include_scripts=False) -> dict:
    """Observe precisely one session; no process modifications."""
    if os.name != "nt":
        raise RuntimeError("run this tool on the Windows host running AFDEV")
    raw = ready_file.read_bytes()
    if len(raw) > 65536:
        raise ValueError("SESSION_READY.json unexpectedly large")
    ready = json.loads(raw)
    if not isinstance(ready, dict) or ready.get("ready") is not True:
        raise ValueError("native session is not marked ready")
    mode = ready.get("mode_id")
    game = ready.get("game")
    if type(mode) is not int or mode not in (516, 521):
        raise ValueError("not a supported Bio mode")
    expected = "TGBioGame.TGBioMatch" if mode == 516 else "TGBio2Game.TGBio2Match"
    if game != expected:
        raise ValueError("mode and GameInfo do not match")
    pid = ready.get("pid")
    gworld = ready.get("gworld")
    if type(pid) is not int or pid < 1:
        raise ValueError("invalid ready file AFDEV PID")
    if type(gworld) is not int or not 0x10000 <= gworld < 0x7FFF0000:
        raise ValueError("invalid ready file GWorld")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.ReadProcessMemory.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel32.ReadProcessMemory.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(
        PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        raise OSError(ctypes.get_last_error(), "Cannot open this AFDEV process read-only")
    try:
        def read_remote(_hproc, address, size):
            if (
                type(address) is not int or type(size) is not int
                or address < 0x10000 or address >= 0x7FFF0000
                or not 0 < size <= 1048576 or address + size > 0x7FFF0000
            ):
                raise ValueError("unsafe remote read")
            buffer = ctypes.create_string_buffer(size)
            nread = ctypes.c_size_t()
            ok = kernel32.ReadProcessMemory(
                handle, ctypes.c_void_p(address), buffer, size,
                ctypes.byref(nread)
            )
            if not ok or nread.value != size:
                raise OSError(
                    ctypes.get_last_error(),
                    f"Cannot read complete native region at 0x{address:08X}"
                )
            return buffer.raw

        def read_u32(_hproc, address):
            return struct.unpack("<I", read_remote(None, address, 4))[0]

        live_world = read_u32(None, GWORLD_GLOBAL)
        if live_world != gworld:
            raise ValueError(
                "GWorld does not match SESSION_READY.json: session changed"
            )
        game_info = find_authoritative_gameinfo(
            None, gworld, expected.rsplit(".", 1)[-1],
            read_u32=read_u32, read_remote=read_remote
        )
        census = scan_native_bot_controllers(
            None, gworld, game_info, read_u32=read_u32,
            read_remote=read_remote
        )
        if census.get("status") != "native_actor_census_completed":
            raise ValueError(
                "native actor census could not be completed: "
                + str(census.get("status"))
            )
        scripts = inspect_live_game_scripts(
            None, game_info,
            read_u32=read_u32, read_remote=read_remote,
            include_bytecode=include_scripts,
        )
        return {
            "script_inventory": scripts,
            "schema": 1,
            "capture": "live_read_only",
            "captured_at_unix": time.time(),
            "instance_id": ready.get("instance_id"),
            "mode_id": mode,
            "game_class": game,
            "map": ready.get("map"),
            "pid": pid,
            "gworld": f"0x{gworld:08X}",
            "game_info": f"0x{game_info:08X}",
            "census": census,
        }
    finally:
        kernel32.CloseHandle(handle)


def discover_ready_files(temp_path: Path) -> list[Path]:
    """Newest rooms first; exact AFDEV PID/world are checked at capture time."""
    found = []
    try:
        for runtime in temp_path.glob("assaultfire-ds-*"):
            if not runtime.is_dir():
                continue
            for file in runtime.glob("room-*-slot-*/SESSION_READY.json"):
                if file.is_file():
                    found.append((file.stat().st_mtime_ns, file))
    except OSError as exc:
        raise RuntimeError("cannot search DS runtime directories") from exc
    found.sort(key=lambda item: item[0], reverse=True)
    return [p for _, p in found[:64]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--ready-file", type=Path)
    selection.add_argument(
        "--latest", action="store_true",
        help="Find a live AFDEV room under the current Windows TEMP directory",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--include-scripts", action="store_true",
        help="Also export exact live script bytecode in hex for offline analysis",
    )
    args = parser.parse_args(argv)
    candidates = (
        discover_ready_files(Path(tempfile.gettempdir()))
        if args.latest else [args.ready_file]
    )
    if not candidates:
        print("[AFDEV-BIO-LIVE] UNAVAILABLE: no DS SESSION_READY.json found",
              file=sys.stderr)
        return 2
    snapshot = None
    reasons = []
    for ready in candidates:
        try:
            snapshot = capture_live_snapshot(
                ready, include_scripts=args.include_scripts
            )
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
            reasons.append(f"{ready.name}: {type(exc).__name__}: {exc}")
            continue
        print(f"[AFDEV-BIO-LIVE] Read-only capture from {ready}", file=sys.stderr)
        break
    if snapshot is None:
        print(
            "[AFDEV-BIO-LIVE] UNAVAILABLE: no matching live AFDEV session; "
            + "; ".join(reasons[:3]), file=sys.stderr,
        )
        return 2
    encoded = json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        # Explicit output path, no automatic file changes to user's game.
        args.output.write_text(encoded, encoding="utf-8")
        print(f"[AFDEV-BIO-LIVE] Saved report to {args.output}")
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
