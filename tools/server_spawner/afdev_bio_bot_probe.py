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
    invoke_addbots,
    process_alive,
    log=print,
    publish=None,
    timeout=55.0,
):
    """Wait for a real player then call the original GameInfo.AddBots once.

    The loader supplies a separate signature-checked ProcessEvent invoker.
    Finishing that call is NOT evidence a usable or replicated bot spawned.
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

    def checkpoint(status, **values):
        result.update(values)
        result["status"] = status
        if publish is not None:
            publish(dict(result))
        return result

    checkpoint("checking_authoritative_game_info")
    log(
        "[AFDEV-BIO-BOT] Starting opt-in Bio probe: "
        f"mode=0x{plan.mode_id:04X} game={plan.game_class} "
        f"map={plan.map_name} requested={plan.requested_bots}"
    )
    game_info = int(authority.get("game_info") or 0)
    if not game_info:
        return checkpoint("missing_game_info")
    game_class = read_u32(hproc, game_info + 0x34)
    if not game_class:
        return checkpoint("missing_game_class")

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
        return checkpoint("num_players_unverified")
    off = int(counter["offset"])
    if not 0x40 <= off < 0x4000 or off % 4:
        return checkpoint("num_players_offset_invalid")

    deadline = time.monotonic() + max(0.0, min(float(timeout), 120.0))
    checkpoint("waiting_for_real_player", native_numplayers_offset=off)
    last_players = None
    while time.monotonic() < deadline and process_alive(hproc):
        players = int(read_u32(hproc, game_info + off))
        if players != last_players:
            log(f"[AFDEV-BIO-BOT] Native GameInfo.NumPlayers={players}")
            last_players = players
            checkpoint("waiting_for_real_player", observed_native_players=players)
        if players > 128:
            return checkpoint("invalid_native_player_count")
        if 1 <= players < plan.max_players:
            checkpoint("real_player_observed", players_before=players)
            break
        if players >= plan.max_players:
            return checkpoint("match_full")
        time.sleep(0.3)
    else:
        return checkpoint("waiting_for_real_player_timed_out")

    # Earlier live test proved UTGameEngine::Exec("ADDBOTS 1") returned 1
    # without changing NumPlayers. Do not replay that ineffective path.
    # Invoke the *reflected UFunction on authoritative GameInfo* only after
    # the exact-build native signature check passes in the separate invoker.
    if invoke_addbots is None:
        return checkpoint("native_addbots_invoker_missing")
    checkpoint("preflight_native_gameinfo_addbots")
    try:
        native = invoke_addbots(game_info)
    except ValueError as exc:
        log(f"[AFDEV-BIO-BOT] Native function preflight BLOCKED: {exc}")
        return checkpoint("native_addbots_signature_blocked", reason=str(exc))
    checkpoint("native_process_event_completed_unverified", native_call=native)
    log(
        "[AFDEV-BIO-BOT] GameInfo.AddBots(1) ProcessEvent returned. "
        "Actual bot spawning, replication and infection remain unverified."
    )
    # Keep a bounded observation window for delayed changes to GameInfo.
    observations = []
    for _ in range(8):
        if not process_alive(hproc):
            break
        observations.append(int(read_u32(hproc, game_info + off)))
        time.sleep(0.25)
    players_after = observations[-1] if observations else None
    count_increased = any(
        v > int(result["players_before"]) for v in observations
    )
    status = (
        "native_addbots_player_count_increased_unverified"
        if count_increased else
        "native_addbots_no_player_count_increase"
    )
    log(
        f"[AFDEV-BIO-BOT] Native AddBots result: status={status} "
        f"players_before={result['players_before']} players_after={players_after}; "
        "controller/pawn replication and mutation AI still need live proof"
    )
    return checkpoint(
        status,
        players_after=players_after,
        player_count_observations=observations,
        native_player_count_increased=count_increased,
    )
