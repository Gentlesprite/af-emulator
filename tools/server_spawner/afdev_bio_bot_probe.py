"""Opt-in native Bio bot probe for the original Assault Fire AFDEV server.

This module never manufactures players or modifies original game packages.
It only gates the original engine console path. No successful spawn is claimed
until the retail client and authoritative actor state prove it.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import time


BIO_GAME_CLASSES = {
    0x204: "TGBioGame.TGBioMatch",
    0x209: "TGBio2Game.TGBio2Match",
}
BIO_MAP_PREFIXES = {
    0x204: ("BIO-", "BIO2-"),
    0x209: ("BIO2-",),
}


@dataclass(frozen=True)
class BioBotPlan:
    mode_id: int
    game_class: str
    map_name: str
    max_players: int
    requested_bots: int


def plan_from_environment(mode_id, game_class, map_name, max_players, environ=None):
    """Only explicit opt-in on the intended authoritative Bio world can run."""
    if environ is None:
        environ = os.environ
    mode_id = int(mode_id)
    if mode_id not in BIO_GAME_CLASSES:
        return None
    raw = str(environ.get("AF_BIO_BOT_COUNT", "0")).strip()
    if raw == "0" or not raw:
        return None
    # Only one bot until stock Bio spawning and transformations are verified.
    if raw != "1":
        raise ValueError("AF_BIO_BOT_COUNT must be 0 or 1 in the experimental Bio probe")
    if str(game_class).casefold() != BIO_GAME_CLASSES[mode_id].casefold():
        raise ValueError("Bio bot probe: mismatched native GameInfo class")
    map_name = str(map_name).strip()
    if not map_name.upper().startswith(BIO_MAP_PREFIXES[mode_id]):
        raise ValueError("Bio bot probe: mismatched Bio map prefix")
    max_players = int(max_players)
    if max_players < 2:
        raise ValueError("Bio bot probe: must reserve at least one real player slot")
    return BioBotPlan(mode_id, BIO_GAME_CLASSES[mode_id], map_name, max_players, 1)


def run_native_probe(
    plan,
    *,
    hproc,
    hthread,
    authority,
    construct_fname,
    find_field,
    read_u32,
    exec_command,
    process_alive,
    log=print,
    timeout=55.0,
):
    """Wait for a real player, then make one unverified native ADD BOTS request.

    Caller supplies only existing AFDEV loader helpers. The *return* from an
    Exec command is not evidence of a spawned bot, replicated pawn, or AI.
    """
    result = {
        "mode_id": plan.mode_id,
        "game_class": plan.game_class,
        "map": plan.map_name,
        "requested_bots": plan.requested_bots,
        "status": "not_attempted",
        "confirmed_spawned_bots": 0,
        "reflection": {},
    }

    game_info = int(authority.get("game_info") or 0)
    if not game_info:
        result["status"] = "missing_game_info"
        return result
    game_class = read_u32(hproc, game_info + 0x34)
    if not game_class:
        result["status"] = "missing_game_class"
        return result

    # Existing PH reflection helpers traverse the full class inheritance
    # chain, including the base Engine.GameInfo properties.
    names = (
        "NumPlayers",
        "AddBot",
        "AddBots",
        "ServerAddBots",
        "CanAddBotInThisGameMode",
    )
    props = {}
    for name in names:
        fname = construct_fname(hproc, hthread, name)
        fld = find_field(hproc, game_class, fname)
        result["reflection"][name] = bool(fld)
        if name == "NumPlayers":
            props[name] = fld
    counter = props.get("NumPlayers")
    if not counter or counter["array_dim"] != 1 or counter["element_size"] != 4:
        log("[AFDEV-BIO-BOT] NumPlayers not reflected as a scalar int; no spawn request")
        result["status"] = "num_players_unverified"
        return result
    off = int(counter["offset"])
    if not 0x40 <= off < 0x4000 or off % 4:
        result["status"] = "num_players_offset_invalid"
        return result

    deadline = time.monotonic() + max(0.0, min(float(timeout), 120.0))
    last_players = None
    while time.monotonic() < deadline and process_alive(hproc):
        players = int(read_u32(hproc, game_info + off))
        if players != last_players:
            log(f"[AFDEV-BIO-BOT] Native GameInfo.NumPlayers={players}")
            last_players = players
        if 1 <= players < plan.max_players:
            result["players_before"] = players
            break
        if players >= plan.max_players:
            result["status"] = "match_full"
            return result
        time.sleep(0.3)
    else:
        result["status"] = "waiting_for_real_player_timed_out"
        return result

    # GETALL is a diagnostic read of the stock UObject registry. It may be
    # unhandled or have no entries; either outcome is evidence, not failure.
    # The engine may not route ADDBOTS to GameInfo in true dedicated mode.
    # This is deliberately a *single* opt-in request, not a repeated retry.
    log("[AFDEV-BIO-BOT] Querying stock UTBot pawn references before native request")
    before = exec_command("GETALL TGBot Pawn")
    log("[AFDEV-BIO-BOT] Requesting ADDBOTS 1 through native GameEngine::Exec")
    command_result = exec_command("ADDBOTS 1")
    log(f"[AFDEV-BIO-BOT] ADDBOTS returned {command_result!r}; spawn NOT verified")
    time.sleep(1.0)
    after = exec_command("GETALL TGBot Pawn")
    result.update({
        "status": "native_command_sent_unverified",
        "console_result": command_result,
        "getall_before_result": before,
        "getall_after_result": after,
    })
    return result
