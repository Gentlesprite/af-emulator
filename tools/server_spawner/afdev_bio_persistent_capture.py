"""Persistent, read-only Bio bot evidence, independent of temporary DS rooms.

The DS spawner deletes room temp directories during teardown; this helper
stores bounded diagnostics in the repository's gitignored runtime/ tree.
This module does not execute Unreal functions or modify a game process.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

try:
    from .afdev_bio_script_probe import inspect_live_game_scripts
    from .afdev_bio_script_symbols import resolve_script_references
    from .afdev_bio_native_census import scan_native_bot_controllers
    from .afdev_bio_controller_compat import inspect_bio_controller_path
except ImportError:
    from afdev_bio_script_probe import inspect_live_game_scripts
    from afdev_bio_script_symbols import resolve_script_references
    from afdev_bio_native_census import scan_native_bot_controllers
    from afdev_bio_controller_compat import inspect_bio_controller_path


def _safe_identifier(identifier):
    text = str(identifier or "unknown")
    return re.sub(r"[^a-zA-Z0-9_-]", "_", text)[:72]


def persist_bio_evidence(
    *,
    hproc, gworld, game_info, pid, instance_id, mode_id, map_name,
    read_u32, read_remote, repo_root, bot_probe=None,
):
    """Capture GameInfo scripts and actor census once without touching UE3.

    Each section captures its own error rather than dropping all evidence
    after one unreadable region; only disk errors abort persistence.
    """
    if type(pid) is not int or pid <= 0:
        raise ValueError("expected real positive AFDEV PID")
    if type(mode_id) is not int or mode_id not in (516, 521):
        raise ValueError("only original Bio modes can be captured")
    if not (isinstance(gworld, int) and 0x10000 <= gworld < 0x7FFF0000):
        raise ValueError("invalid GWorld pointer")
    if not (isinstance(game_info, int) and 0x10000 <= game_info < 0x7FFF0000):
        raise ValueError("invalid GameInfo pointer")

    now = datetime.now(timezone.utc)
    evidence = {
        "schema": 1,
        "source": "AFDEV_LIVE_READ_ONLY",
        "capture_utc": now.isoformat(),
        "pid": pid,
        "gworld": f"0x{gworld:08X}",
        "game_info": f"0x{game_info:08X}",
        "instance_id": str(instance_id),
        "mode_id": mode_id,
        "map": str(map_name),
        "bot_probe": bot_probe,
    }

    try:
        evidence["script_inventory"] = inspect_live_game_scripts(
            hproc, game_info, read_u32=read_u32, read_remote=read_remote,
            include_bytecode=True,
        )
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        evidence["script_capture_error"] = f"{type(exc).__name__}: {exc}"

    if "script_inventory" in evidence:
        try:
            evidence["script_symbol_references"] = resolve_script_references(
                hproc, evidence["script_inventory"],
                read_u32=read_u32, read_remote=read_remote,
            )
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            evidence["script_symbols_error"] = (
                f"{type(exc).__name__}: {exc}"
            )

    try:
        evidence["native_census"] = scan_native_bot_controllers(
            hproc, gworld, game_info, read_u32=read_u32,
            read_remote=read_remote,
        )
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        evidence["native_census_error"] = f"{type(exc).__name__}: {exc}"

    # The legitimate Bio controller (not the generic TGTeamBot) owns the
    # missing client-loading / inventory lifecycle. Preserve its original
    # UFunction bodies for offline analysis without trying to call them.
    try:
        pcs = (evidence.get("native_census") or {}).get("bio_player_controllers", [])
        sessionless = [
            row for row in pcs
            if row.get("class") == "TGBioPlayerController"
            and row.get("has_player_replication_info") is True
            and row.get("has_session_player_object") is False
        ]
        if len(sessionless) == 1:
            controller = int(sessionless[0]["controller"], 16)
            if not 0x10000 <= controller < 0x7FFF0000 or controller % 4:
                raise ValueError("unverified original Bio PlayerController address")
            evidence["bio_controller_script_inventory"] = inspect_live_game_scripts(
                hproc, controller, read_u32=read_u32,
                read_remote=read_remote, include_bytecode=True,
            )
            evidence["bio_controller_script_symbols"] = resolve_script_references(
                hproc, evidence["bio_controller_script_inventory"],
                read_u32=read_u32, read_remote=read_remote,
            )
        else:
            evidence["bio_controller_script_status"] = (
                "no_unique_sessionless_original_bio_controller"
            )
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        evidence["bio_controller_script_error"] = (
            f"{type(exc).__name__}: {exc}"
        )

    try:
        evidence["original_controller_compatibility"] = inspect_bio_controller_path(
            hproc, game_info, read_u32=read_u32, read_remote=read_remote,
        )
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        evidence["controller_compatibility_error"] = (
            f"{type(exc).__name__}: {exc}"
        )

    dest = Path(repo_root) / "runtime" / "bio-bot-captures"
    dest.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%d-%H%M%S-%f")
    path = dest / (
        "BIO_NATIVE_%s_PID%d_%s.json"
        % (_safe_identifier(instance_id), pid, stamp)
    )
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path
