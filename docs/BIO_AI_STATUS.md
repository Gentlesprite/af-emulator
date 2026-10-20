# Advanced Bio bots — development handover

Branch: `feature/intelligent-match-bots`  
Last development session: 2026-10-21  
Stable `main`: **untouched**. All changes remain experimental.

## Target

Real native Assault Fire Bio/Mutation participants with the original AFDEV dedicated server controlling UE3 actors, navigation, weapons, hit detection and infection, plus an **Advanced** Python tactical brain. Mode 516 (`TGBioGame.TGBioMatch`) is the primary live target, with Mode 521 (`TGBio2Game.TGBio2Match`) after it works.

## What has actually been completed

| Milestone | State | Verification |
| --- | --- | --- |
| Native `GameInfo.AddBots(1)` signature-checked `ProcessEvent` | Implemented, live result pending | Exact-build PH dump; offline parameter and x86-stub checks only |
| Separate native `NumPlayers` and `NumBots` observations | Implemented, live result pending | Dump confirms offsets 0x240 and 0x244; synthetic counter checks |
| Read-only UE3 actor census | Implemented, live result pending | Original dump: safely inspected 46 actors, no bot; synthetic reflected `TGBot` + `Pawn` scenario: detected 1 controller, 1 pawn |
| Native census immediately and ~3 s after `AddBots` | Implemented, live result pending | No genuine mutation spawn tested after this update |
| Advanced Python tactical brain | Implemented, offline verified | Reaction delay, human fire/defense, zombie chase/melee, infection role switch, threat memory |
| Validated nav graph routing | Implemented, offline verified | Alternate path after stuck waypoint, no graph path => hold, no unseen enemy tracking |
| Per-room native telemetry to Python intent worker | Implemented, **not attached to UE3** | JSON fixture and one-shot worker checks |
| Python intent gate | Implemented, offline verified | Rejects invalid target/role, stale frame, unverified bot identity, unsafe navigation and weapon range |
| Native UE3 telemetry exporter (bot positions, LOS, map nav graph) | **Blocked** | Requires live actor/controller/pawn and verified observation calls |
| Native UE3 intent actuator (movement/shoot/infect) | **Blocked** | No original bot actuator call validated on a live Mutation native controller |
| Live Bio AI in retail client | **Not demonstrated** | Native spawn must work before Python AI can control any bot |

## Definitive evidence

**User's first real Bio test**: Mode 516, `Bio-Capital_4_Main`, AFDEV native process loaded and one player joined. The former `UTGameEngine::Exec("ADDBOTS 1")` returned 1 but `NumPlayers` stayed 1, `NumBots` was not checked, and no bot appeared in-game. The uploaded report shows native GameInfo reflects `AddBots=true`, `AddBot=true`, `CanAddBotInThisGameMode=true`, and `ServerAddBots=false`. This first test **did not use** the newer direct `ProcessEvent` code.

**Saved original Windows full dump (read-only)**: exact-build `UObject::ProcessEvent` at `0x00483440` returns with `ret 0x0C`; `UTGame.AddBots(int Num)` has four-byte params, flags `0x20202`, script length 162. `TGGame.AddBot` has a separate 36-byte four-parameter-plus-return signature. UProperty field offset is +0x60, not old catalog +0x68. `GameInfo.NumPlayers` offset +0x240, `GameInfo.NumBots` +0x244.

**Native AI methods found in original dump (do not invoke until verified live)**:

| Original UE3 UFunction | Params size | Parameters, exact order | Important safety limit |
| --- | ---: | --- | --- |
| `Controller.MoveTo` | 24 | Vector NewDestination, Object ViewFocus, Float DestinationOffset, Bool bShouldWalk | Latent: requires correct UE3 script state; not safe to invoke blindly from an external trampoline |
| `Controller.MoveToward` | 20 | Object NewTarget, Object ViewFocus, Float DestinationOffset, Bool bUseStrafing, Bool bShouldWalk | Latent; requires verified actor target and controller state |
| `Controller.FindPathTo` | 24 | Vector aPoint, Int MaxPathLength, Bool bReturnPartial, Object ReturnValue | Actual map navigation and result lifetime not yet verified in Bio |
| `Controller.SetDestinationPosition` | 16 | Vector Dest, Bool bOffsetFromBase | Setting a destination is not proof that locomotion will occur |
| `UTBot.FireWeaponAt` | 8 | Object A, Bool ReturnValue | Requires real native `UTBot`, weapon and LOS check |
| `TGPlayerController.StartFire` | 1 | Byte FireModeNum | PlayerController implementation; **not proven** usable by bot actors |
| `TGGame.CanAddBotInThisGameMode` | 8 | Int ModeId, Bool ReturnValue | Mode 516 return value unknown; method name alone does not establish support |

These are *observed signatures*, not implemented native calls or verified playable behavior.

## Current branch files

- `tools/server_spawner/afdev_bio_direct_spawn.py`: strict exact-build direct `AddBots` preflight and x86 call builder.
- `tools/server_spawner/afdev_bio_bot_probe.py`: one-bot native probe and player/bot count + actor census reporting.
- `tools/server_spawner/afdev_bio_native_census.py`: **read-only**, bounded native actor and Pawn introspection.
- `tools/server_spawner/afdev_bio_ai_nav.py`: route and cover planner.
- `tools/server_spawner/afdev_bio_ai_brain.py`: Advanced human/zombie decisions.
- `tools/server_spawner/afdev_bio_ai_actuator_gate.py`: validates Python intents against the native observation before publication.
- `tools/server_spawner/afdev_bio_ai_worker.py`: per-room read-only JSON source to short-lived dry-run intent output.
- `tools/server_spawner/AFDevLoader_v48_spawner_multi_instance.py`, `server/assaultfire_ds_spawner.py` and `server/assaultfire_ds_diagnostics.py`: opt-in experiment, checkpoint reporting and bounded logs.
- `docs/NATIVE_BOTS_RESEARCH.md` and `docs/BIO_AI_PROTOCOL.md`: research and integration interface.

## Next action **requires one user-run Windows live test**

This is the irreducible blocker; there is **no available Windows native game process** accessible from the Linux NiZhanTest MCP and the uploaded files are from the **earlier** nonfunctional `UTGameEngine::Exec` attempt.

Run the updated feature branch with `AF_BIO_BOT_COUNT=1` in an isolated `--server-only` Mutation → Horror City match. The experimental native ProcessEvent invocation can crash AFDEV; stop if it does. Read the final `[DS-SPAWNER] BIO-BOT` lines and the live `SESSION_READY.json.bio-bot-probe.json`. The result now reports **native player count, bot count, newly observed `TGBot/UTBot/TGTeamBot` actors, and possessed pawns**. Don't run the Advanced Python sidecar against the game yet.

If the actor census finds genuine native bot controller + pawn, the next task is to establish native LOS/navigation observations and safe movement/fire commands before connecting Python intents. If counters change but no controller/pawn appears, debug the engine's AddBot/replication and mode eligibility first. If the call crashes, use the preserved `loader.log` to isolate the exact failing call; do not force arbitrary offsets.

## Ground rules

Don't create fake ZONE sessions to masquerade as bots. Don't claim the Python AI is playing in matches until a real UE3 bot pawn is independently observed. Never merge speculative game-thread trampolines into stable main or modify the retail client/server executable without isolated verification. Avoid needless repeated live tests.

## Subsequent native-evidence milestone (same session)

The fully read-only actor census was corrected so **all** class/property name resolution comes from bounded `ReadProcessMemory` and the original `GNames` table. It no longer invokes an injected `FName` constructor or suspends the game thread.

Focused synthetic original-layout check: a `TGBot` class inheriting an `UTBot`-family class with a reflected `Pawn` object property produced `recognized_bot_controllers=1` and `possessed_bot_pawns=1` without any write callbacks.

The complete one-bot probe state machine was checked offline with mocked native reads. Simulated `GameInfo.NumBots: 0→1`, native `TGBot` count `0→1` and possessed pawn `0→1` appeared in the generated report while `confirmed_spawned_bots=0` appropriately remained **unconfirmed pending retail-client evidence**. The same program records one immediate and one delayed actor census to detect short-lived native actors.

The Advanced Python worker also now runs its proposed actions through `afdev_bio_ai_actuator_gate.py`. Offline checks demonstrated role switching (human fire → zombie pursuit → melee), rejection of unverified target IDs, nav waypoint checks, stale frame refusal and dry-run output only.

**Native movement/fire is still disabled intentionally.** Original dump signatures for `Controller.MoveTo/MoveToward` are *latent*, so they cannot safely be treated as ordinary independent `ProcessEvent` calls from an external game-thread trampoline. The user-selected Advanced intelligence remains a planner, not yet a live AFDEV actor controller.
