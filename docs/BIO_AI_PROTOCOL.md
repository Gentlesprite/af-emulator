# Advanced Bio AI — hybrid Python / authoritative UE3 contract

**Branch:** `feature/intelligent-match-bots`  
**Status (2026-10-21):** Python tactical planner and offline input/output sidecar implemented. **Native bot spawning, native observation export, and native execution of intents are not yet verified or connected.** This is not a working in-match AI release.

## Boundaries

`TGBioGame.TGBioMatch` (ModeId 516) and `TGBio2Game.TGBio2Match` (ModeId 521) alone own the match rules. UE3 performs player/controller/pawn spawning, hit detection, firearm use, movement, infection, hero selection, deaths, replication, and round changes. The Python planner **must not** manufacture fake lobby/ZONE users, inject synthetic UDP player traffic, overwrite pawn positions or apply infection/damage.

The proposed integration has three separate parts:

1. **UE3 observer (not implemented):** export true bot/controller identities, per-bot line-of-sight contacts, actor positions/roles and confirmed walkable navigation graph to a private per-room JSON snapshot.
2. **Python planner (implemented):** take those bounded observations, remember recent threats, choose defense or pursuit, and emit short-lived tactical intents (`hold`, `move`, `fire`, `melee`).
3. **UE3 actuator (not implemented):** after validating controller identity, visibility, intent freshness and gameplay rules, translate intents into the game’s **existing** movement/path following/weapon/infection methods. No public server-controlled actor manipulation is added until its original native entry points and ABI are verified.

The existing `AF_BIO_BOT_COUNT=1` native `GameInfo.AddBots` probe remains the prerequisite: **there is no reason to execute Python intents without a confirmed native bot actor**.

## Advanced behavior already implemented (planning level)

- Human: delay before firing, acquire visible infected targets, retreat toward verified defensible cover when threatened, prefer elevated positions and human allies, avoid risky exposed navigation edges, and hold positions without a verified path.
- Zombie: remember a visible survivor’s last location for at most 3.5 seconds, pursue via validated map edges, prioritize nearby/isolated targets, and request native melee only within a conservative distance and with current UE3 line of sight.
- Adaptation: clear target memory on round change or native human/zombie role transition; react to native stuck detection by avoiding the previously failed waypoint for four seconds.
- Fairness: no perfect aim or client input spoofing, no location tracking behind walls, no firing at contacts merely present in a global player list. The native actuator will ultimately apply weapon spread and server-side eligibility.
- Multi-bot: each native controller identity gets independent threat memory; output is stable-order and limited to 16 bots per room.

The numeric timing/distance weights are initial design values, **not game-verified tuning**. They will be adjusted once Bio movement/combat is observable in a stock match.

## Strict snapshot contract

The private per-room **native producer** must atomically write JSON, with values derived from the *actual running AFDEV instance*:

```json
{
  "schema": 1,
  "source": "AFDEV_NATIVE",
  "native_bot_controller_verified": true,
  "mode_id": 516,
  "game_class": "TGBioGame.TGBioMatch",
  "map": "Bio-Capital_4_Main",
  "instance_id": "room-1-slot-0",
  "round_id": "round-1",
  "frame": 44,
  "native_time": 12.25,
  "verified_bot_ids": ["native-bot-controller-1"],
  "bot_observations": [
    {
      "bot_id": "native-bot-controller-1",
      "role": "human",
      "position": [0, 0, 0],
      "alive": true,
      "health": 1.0,
      "ammo": 1.0,
      "under_attack": false,
      "stuck": false,
      "enemies": [
        {
          "id": "native-zombie-controller-2",
          "role": "zombie",
          "position": [350, 0, 0],
          "visible": true,
          "threat": 0.75
        }
      ],
      "allies": []
    }
  ],
  "navigation": {
    "nodes": [
      {"id": "A", "position": [0, 0, 0], "cover": 0.5, "elevated": false},
      {"id": "B", "position": [125, 0, 0], "cover": 0.9, "elevated": true}
    ],
    "edges": [
      {"from": "A", "to": "B", "cost": 125, "exposed": false},
      {"from": "B", "to": "A", "cost": 125, "exposed": false}
    ]
  }
}
```

This is an **illustrative fake geometry fixture**, not a claim these coordinates or navigation points exist in Horror City. `visible` must be evaluated **separately for each native bot**, not shared from another client's view. `threat` and `stuck` must also be grounded in UE3 telemetry. The observer must not set `native_bot_controller_verified` from a `NumBots` counter alone.

Unknown GameInfo, game mode, missing verified actor identities, spoofed observations, excess contacts or nodes, unconnected navigation, and stale frames cause the Python worker to reject or hold rather than invent a movement path.

## Running the planner locally (offline only)

With Python 3.10+ (no package installation), and a **synthetic** snapshot saved as `native.json`:

```powershell
py -3.12 .\tools\server_spawner\afdev_bio_ai_worker.py --snapshot .\native.json --intents .\intents.json --once
```

Use `--watch` to process subsequent atomic snapshot updates, retaining role and target memory between frames. Output is a local file only:

```json
{
  "schema": 1,
  "source": "AF_BIO_AI_PYTHON",
  "instance_id": "room-1-slot-0",
  "round_id": "round-1",
  "frame": 44,
  "native_time": 12.25,
  "expires_at_native_time": 12.65,
  "status": "PLANNED_NOT_APPLIED",
  "native_actuator_attached": false,
  "intents": [
    {
      "bot_id": "native-bot-controller-1",
      "role": "human",
      "action": "fire",
      "reason": "visible_infected",
      "target_id": "native-zombie-controller-2",
      "waypoint": null
    }
  ]
}
```

The example action is *illustrative*, not a guaranteed planner choice at the first observation: the actual planner uses a reaction delay and defensive positioning. Nothing in this JSON drives AFDEV yet. An eventual native actuator **must** independently verify that a target remains valid and visible, has an eligible bot controller, and has not expired.

## What must happen before actual in-game Advanced AI testing

1. **Next necessary live test:** validate the new original `GameInfo.AddBots(1)` call in one isolated Mutation → Horror City match. Report both `GameInfo.NumPlayers` and `GameInfo.NumBots`, a real controller/pawn identity, and whether the stock client shows that bot. Avoid running the Advanced AI sidecar during this test.
2. Verify UE3 actor navigation/perception and bot possession after conversion from human to infected.
3. Implement and verify native **read-only** observer/telemetry export.
4. Implement and verify native **actuator** with authoritative movement, LOS, shooting, and infection checks.
5. Only then connect the Python worker into the per-room lifecycle and tune advanced tactics against actual game observations.

See [Native Bio bot investigation](NATIVE_BOTS_RESEARCH.md) for the current exact-build ProcessEvent preflight and original PH dump evidence.
