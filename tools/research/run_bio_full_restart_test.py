"""Launch the isolated full Bio restart experiment with explicit child settings."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[2]
    server = root / "server" / "assaultfire_server_v143b.py"
    loader = root / "tools" / "server_spawner" / "AFDevLoader_v48_spawner_multi_instance.py"
    if os.name != "nt":
        raise SystemExit("This experiment requires Windows and the original PH AFDEV server.")
    if not server.is_file() or not loader.is_file():
        raise SystemExit("Run this file from a complete af-emulator checkout.")
    if "AF_BIO_PC_FULL_BIO_RESTART_PROBE" not in loader.read_text(encoding="utf-8-sig"):
        raise SystemExit("Update feature/intelligent-match-bots: loader lacks full Bio initialization.")
    env = os.environ.copy()
    flags = {
        "AF_BIO_BOT_COUNT": "1",
        "AF_BIO_PLAYER_CONTROLLER_PROBE": "1",
        "AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE": "1",
        "AF_BIO_PC_TEAM_SETUP_PROBE": "1",
        "AF_BIO_PC_EARLY_LOGIN_SETUP": "1",
        "AF_BIO_PC_WEAPON_BOOTSTRAP": "0",
        "AF_BIO_PC_ROUND_RESPAWN_PROBE": "1",
        "AF_BIO_PC_ZOMBIE_REVIVE_PROBE": "1",
        "AF_BIO_PC_ORIGINAL_BASE_RESTART_PROBE": "1",
        "AF_BIO_PC_SEQUENCED_RESTART_PROBE": "1",
        "AF_BIO_PC_FULL_BIO_RESTART_PROBE": "1",
        "AF_BIO_NATIVE_PAWN_PROBE": "0",
        "AF_BIO_NATIVE_INVENTORY_PROBE": "0",
        "AF_BIO_BOT_RESTART": "0",
    }
    env.update(flags)
    candidate = root.parent / "Binaries" / "Win32"
    if not env.get("AF_GAME_DIR") and (candidate / "TGame_AFDEV.exe").is_file():
        env["AF_GAME_DIR"] = str(candidate)
        env.setdefault("AF_CLIENT_ROOT", str(root.parent))
    print("[BIO] Full original Bio restart EXPERIMENT; gameplay verification pending.", flush=True)
    print("[BIO] One human round recovery, then one base + Bio restart attempt; weapons OFF.", flush=True)
    print("[BIO] Effective child settings: " + " ".join(f"{k}={v}" for k, v in flags.items()), flush=True)
    print("[BIO] Stop on crash or incomplete mutant; no automatic retries.", flush=True)
    try:
        return subprocess.call([sys.executable, str(server), "--server-only"], cwd=root, env=env)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
