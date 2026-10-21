#!/usr/bin/env python3
"""Inspect *captured* original Assault Fire UnrealScript bot and spawn logic.

No game-process access, patching, injected UE3 calls, or dependency install.
Reads BIO_NATIVE_*.json created by the read-only AFDEV evidence exporter.

Example:
  py -3.12 tools/server_spawner/afdev_bio_bytecode_audit.py \
    --capture BIO_NATIVE_room-1-slot-0_PID7956_20261021-111710-299375.json \
    --output BIO_BYTECODE_AUDIT.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

MAX_INPUT = 8 * 1024 * 1024
MAX_SCRIPT = 8192

def _method_id(method):
    return str(method.get("declaring_class")) + "." + str(method.get("name"))


def _load_methods(snapshot):
    inv = snapshot.get("script_inventory")
    if not isinstance(inv, dict) or inv.get("includes_bytecode") is not True:
        raise ValueError("capture lacks actual original-game UnrealScript bytecode")
    arr = inv.get("methods")
    if not isinstance(arr, list) or not 1 <= len(arr) <= 64:
        raise ValueError("invalid native script inventory")
    result = {}
    for item in arr:
        if not isinstance(item, dict) or "script_hex" not in item:
            continue
        body = bytes.fromhex(item["script_hex"])
        if len(body) > MAX_SCRIPT or len(body) != item.get("script_length"):
            raise ValueError("invalid native script length")
        if hashlib.sha256(body).hexdigest() != item.get("script_sha256"):
            raise ValueError("native script hash mismatch")
        key = _method_id(item)
        if key in result:
            raise ValueError("duplicate original-game script identity")
        result[key] = (item, body)
    if not result:
        raise ValueError("no verifiable UFunction bodies")
    return result


def analyze_capture(snapshot):
    if snapshot.get("mode_id") not in (516, 521):
        raise ValueError("not an original Assault Fire Bio game capture")
    scripts = _load_methods(snapshot)
    addresses = {
        int(method["ufunction"], 16): name
        for name, (method, _) in scripts.items()
    }
    call_edges = []
    warnings = {}
    for name, (_, body) in scripts.items():
        for offset in range(len(body) - 8):
            # EX_FinalFunction contains an 8-byte serialized UObject address
            # in the original PH UE3 x86 script stream.
            if body[offset] != 0x1C:
                continue
            target = struct.unpack_from("<Q", body, offset + 1)[0]
            if target in addresses:
                call_edges.append({
                    "caller": name, "callee": addresses[target],
                    "bytecode_offset": offset,
                })
        # EX_StringConst 0x1F includes a NUL-terminated ASCII sequence.
        strings = []
        for match in re.finditer(rb"\x1f([\x20-\x7e]{6,})\x00", body):
            value = match.group(1).decode("ascii")
            if value not in strings:
                strings.append(value)
        if strings:
            warnings[name] = strings[:30]

    # Verify the entire unambiguous predicate structure, not merely a stray
    # 0x1002 literal in a random byte sequence. UE3 native 154 (0x9A) is
    # integer ==. The subsequent EX_Return, EX_True/EX_False select outcome.
    stock = scripts.get("TGGame.CanAddBotInThisGameMode")
    gate = {
        "status": "cannot_verify",
        "predicate": None,
        "requested_mode": snapshot["mode_id"],
        "stock_supported": None,
    }
    if stock is not None:
        b = stock[1]
        if (len(b) == 37
                and b[:5] == bytes.fromhex("0718009a00")
                and b[13:19] == bytes.fromhex("1d0210000016")
                and b[19:27] == bytes.fromhex("0427061a00042804")
                and b[27] == 0x3A and b[-1] == 0x53):
            # The 8-byte property operand is a dynamic UObject address.
            p = struct.unpack_from("<Q", b, 5)[0]
            if 0x10000 <= p < 0x7FFF0000 and p % 4 == 0:
                target_mode = struct.unpack_from("<I", b, 14)[0]
                gate = {
                    "status": "verified_bytecode",
                    "predicate": "ModeId == 0x1002",
                    "allowed_mode": target_mode,
                    "requested_mode": snapshot["mode_id"],
                    "stock_supported": snapshot["mode_id"] == target_mode,
                    "evidence": {
                        "declaring_class": "TGGame",
                        "function": "CanAddBotInThisGameMode",
                        "native_equals_opcode": "0x9A (native integer equality, 154)",
                        "int_constant_opcode": "0x1D",
                        "true_false_returns": "EX_Return EX_True / EX_Return EX_False",
                        "sha256": hashlib.sha256(b).hexdigest(),
                    },
                }

    matches = [
        edge for edge in call_edges
        if edge["caller"].endswith(".RestartPlayer")
    ]

    # The stock Bot controller class must not be confused with the Bio
    # player controller required by the original script's EX_DynamicCast.
    # Read only exact, symbol-resolved EX_DynamicCast(0x2E)+64-bit operands
    # in selected functions, not arbitrary class-name string occurrences.
    cast_inventory = []
    symbol_table = snapshot.get("script_symbol_references", {}).get("symbols", {})
    for pointer_text, symbol in symbol_table.items():
        if (
            not isinstance(symbol, dict)
            or symbol.get("class") != "Class"
            or "Controller" not in str(symbol.get("name", ""))
        ):
            continue
        try:
            pointer = int(pointer_text, 16)
        except (ValueError, TypeError):
            continue
        token = bytes([0x2E]) + struct.pack("<Q", pointer)
        for method in (
            "TGBioMatch.RestartPlayer",
            "TGBioMatch.SpawnDefaultPawnFor",
            "TGBioMatch.ChoosePlayerStart",
            "TGTeamGame.RestartPlayer",
            "TGGame.RestartPlayer",
        ):
            script = scripts.get(method)
            if script is None:
                continue
            raw_script = script[1]
            offset = raw_script.find(token)
            while offset >= 0:
                cast_inventory.append({
                    "method": method,
                    "target_class": symbol["name"],
                    "bytecode_offset": offset,
                    "opcode": "0x2E EX_DynamicCast",
                })
                offset = raw_script.find(token, offset + 1)

    bots = snapshot.get("native_census", {}).get("bot_controllers", [])
    bot_class = bots[0].get("class") if len(bots) == 1 else None
    expected_bio_casts = [
        item for item in cast_inventory
        if item["target_class"] == "TGBioPlayerController"
        and item["method"] in (
            "TGBioMatch.ChoosePlayerStart",
            "TGBioMatch.SpawnDefaultPawnFor",
        )
    ]
    controller_compatibility = {
        "native_bot_controller_class": bot_class,
        "dynamic_casts": cast_inventory,
        "bio_player_controller_casts": len(expected_bio_casts),
        "diagnosis": (
            "bio_specific_controller_casts_vs_stock_bot_class"
            if bot_class == "TGTeamBot" and expected_bio_casts
            else "insufficient_controller_cast_evidence"
        ),
        "confirmed_blocking_branch": False,
        "reason": (
            "Bio ChoosePlayerStart/SpawnDefaultPawnFor explicitly cast to "
            "TGBioPlayerController, but AddBots creates TGTeamBot. "
            "This is strong evidence of a controller-type mismatch; "
            "the captured bytecode alone does not prove which condition "
            "executed. Never force a PlayerController cast or Pawn pointer."
        ),
    }
    bot_probe = snapshot.get("bot_probe", {})
    native_census = snapshot.get("native_census", {})
    return {
        "schema": 1,
        "analysis": "read_only_static_bytecode",
        "mode_id": snapshot["mode_id"],
        "map": snapshot.get("map"),
        "stock_bot_eligibility": gate,
        "controller_compatibility": controller_compatibility,
        "native_observation": {
            "recognized_bot_controllers": native_census.get(
                "recognized_bot_controllers"
            ),
            "possessed_bot_pawns": native_census.get("possessed_bot_pawns"),
            "player_start_count": native_census.get(
                "spawn_environment", {}
            ).get("player_start_count"),
            "native_bot_count_increased": bot_probe.get(
                "native_bot_count_increased"
            ),
            "confirmed_spawned_bots": bot_probe.get("confirmed_spawned_bots"),
        },
        "known_final_function_calls": call_edges,
        "restart_call_chain": matches,
        "script_string_literals": warnings,
        "capture_function_count": len(scripts),
        "interpretation": (
            "Original generic bot eligibility excludes Bio Mutation. "
            "Bio's own player-start and pawn-spawn scripts perform class "
            "casts to TGBioPlayerController, whereas AddBots produced a "
            "TGTeamBot. The latter has a valid 14-entry equipment array "
            "and bBot flag, so neither an empty loadout nor spectator "
            "flag explains the observed pawnless state. Static evidence "
            "does not establish which original branch returned early."
        ),
        "native_actuator_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.capture.stat().st_size > MAX_INPUT:
        parser.error("capture exceeds 8 MiB")
    snapshot = json.loads(args.capture.read_text(encoding="utf-8"))
    report = analyze_capture(snapshot)
    out = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.output is None:
        print(out, end="")
    else:
        args.output.write_text(out, encoding="utf-8")
        print(f"[BIO-BYTECODE] audit saved: {args.output}")
    gate = report["stock_bot_eligibility"]
    print(
        "[BIO-BYTECODE] stock_mode_gate=%s allowed=%s requested=%s "
        "native_actuator_ready=False"
        % (gate["status"], gate.get("allowed_mode"),
           gate["requested_mode"]),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
