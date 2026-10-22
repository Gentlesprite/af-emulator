# Advanced Bio bots — development handover

Branch: `feature/intelligent-match-bots`  
Last development session: 2026-10-21  
Stable `main`: **untouched**. All changes remain experimental.

## Target

Real native Assault Fire Bio/Mutation participants with the original AFDEV dedicated server controlling UE3 actors, navigation, weapons, hit detection and infection, plus an **Advanced** Python tactical brain. Mode 516 (`TGBioGame.TGBioMatch`) is the primary live target, with Mode 521 (`TGBio2Game.TGBio2Match`) after it works.

## What has actually been completed

| Milestone | State | Verification |
| --- | --- | --- |
| Native `GameInfo.AddBots(1)` signature-checked `ProcessEvent` | **Live verified: controller created** | Mode 516: native `NumBots` 0→1, `TGTeamBot` actor confirmed in two real matches; Pawn missing |
| Separate native `NumPlayers` and `NumBots` observations | **Live verified** | Both real Bio runs: `NumPlayers` 1→1, `NumBots` 0→1 |
| Read-only UE3 actor census | **Live verified; expanded** | Native `TGTeamBot` and `TGBioPlayerReplicationInfo` read from real game; `Pawn` pointer remained null |
| Native census immediately and ~3 s after `AddBots` | **Live verified** | Real Bio mode: no possessed Pawn after either `AddBots` or opt-in `RestartPlayer` |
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

## Live breakthrough: original Bio spawned TGTeamBot but not Pawn (2026-10-21 10:54 local)

The user supplied two Assault Fire screenshots, backend ZONE log, `SESSION_READY.json.bio-bot-probe(1).json` and `loader(9).log` from the exact branch with direct native `GameInfo.AddBots`.

**Verified observed live facts**:
- Mutation ModeId **516**, Horror City `Bio-Capital_4_Main`, true authoritative `TGBioGame.TGBioMatch` GameInfo.
- `GameInfo.AddBots(1)` through `UObject::ProcessEvent` completed without crashing; the reflected UFunction matched the expected one-int ABI.
- `GameInfo.NumPlayers` remained 1; **`GameInfo.NumBots` increased 0 → 1**.
- Actor-array census: 92 → 105 → 112 actors; recognized bots **0 → 1**; live **`TGTeamBot` controller at `0x19043800`** at both post-call checkpoints.
- **0 possessed Pawn pointers**. The gameplay screenshot shows a second scoreboard entry `Cathode` marked `Dead`. This appears consistent with bot player-state replication, but its actual identity has not been independently correlated with the native controller. No AI locomotion/combat is proven.
- The problem is now **native bot controller → Pawn creation/possession**, not `AddBots` command dispatch. Ignore unrelated `0xFF02` ZONE packets for this stage.

**Implemented after receiving this live evidence**:
- The native census now reports the actual reflected `Pawn` property offset, raw pointer, whether the property was absent/zero/unreadable, optional `PlayerReplicationInfo` pointer and class, and original `GameInfo.DefaultPawnClass`, all read-only.
- New `afdev_bio_restart.py` validates the native `RestartPlayer(NewPlayer)` UFunction on this exact build (nonlatent, one 4-byte ObjectProperty at offset zero, script thunk `0x0048DB10`). Original 584-MiB process dump **successfully validated** the `TGTeamGame.RestartPlayer` ABI: 235 script bytes, `0x20002` flags, 4-byte parameter.
- The existing native UE3 trampoline was reused for two recognized functions. One **separate**, opt-in recovery call asks the *original* `GameInfo.RestartPlayer(TGTeamBot)` to find a valid spawn/pawn; no fake human user or direct pawn position manipulation.
- Strict recovery gate: `AF_BIO_BOT_RESTART=1` **and** `AF_BIO_BOT_COUNT=1`; exactly one `TGTeamBot` controller, no possessed pawn, `NumBots==1`, reflected `Pawn` property with a **genuine null** pointer and valid `PlayerReplicationInfo`, plus exact UFunction ABI. If any requirement fails, it only logs `restart_status=blocked_invalid_native_bot_state` (or a diagnostic reason). No repeated restarts.
- A completed native RestartPlayer request is **not** spawn proof. The loader takes immediate/delayed read-only actor census snapshots and logs `native_restart_pawn_observed_unverified` or `native_restart_no_pawn_observed`; retail-client visibility and behavior still need independent proof.

### Next experimental local test — restart ONLY, once

On the feature branch in the same administrator PowerShell that launches your established `--server-only` command:

```powershell
$env:AF_BIO_BOT_COUNT = '1'
$env:AF_BIO_BOT_RESTART = '1'
py -3.12 .\\server\\assaultfire_server_v143b.py --server-only
```

Create **Mutation → Horror City** (Mode 516, Map 39, at least two slots) and enter normally. Watch `[DS-SPAWNER] BIO-BOT ... restart=...`. The report is beside your live `SESSION_READY.json` as `SESSION_READY.json.bio-bot-probe.json`. **Stop and provide the loader log if AFDEV crashes**; never force or repeatedly invoke RestartPlayer. The `RestartPlayer` call remains experimental and could trigger unsuitable Bio state transitions. Do not start the Python Advanced AI sidecar; the native Pawn activation must be confirmed first.

To revert this experimental restart without changing files, remove `AF_BIO_BOT_RESTART` and restart the server. The one-bot creation experiment itself remains controlled separately by `AF_BIO_BOT_COUNT`.

## Second live Bio test — original RestartPlayer did not create a Pawn (2026-10-21, 11:14–11:15)

User-supplied Mutation/Horror City screenshots and `SESSION_READY.json.bio-bot-probe(2).json` plus `loader(10).log` establish:

- `GameInfo.AddBots(1)` succeeded **again**: `NumBots 0→1`; genuine `TGTeamBot` actor `0x19063800` with native `TGBioPlayerReplicationInfo` at `0x24082800`.
- Bot controller's real reflected `Pawn` property at +472 (`0x1D8`) was **exactly null** at every observation; this is not just failure to find the property. `PRI` property was +476 (`0x1DC`).
- `GameInfo.DefaultPawnClass` resolved to `TGBioPlayerPawn_Content`; the native class exists.
- Opt-in original `GameInfo.RestartPlayer(NewPlayer=TGTeamBot)` finished its verified 4-byte argument native `ProcessEvent` trampoline; reflected flags `0x820002`, but **no Pawn was possessed** in four follow-up samples over roughly 2.3 seconds.
- The actor count after `RestartPlayer` advanced 113→115, without a Pawn pointer on the bot; these two additional actors have **not** been identified and must not be called Pawn spawns.
- Retail screenshot showed bot scoreboard entry **Aspect** marked `Dead`, consistent with a replication-only bot but not independently cross-linked to controller address.
- ZONE `0xFF02` messages are not direct evidence about UE3 pawn spawning.

**Next task is to locate the native spawn blockage**, not invoke `RestartPlayer` repeatedly or force `Pawn` pointers. The code now records UE3 `PlayerStart` and `Pawn` actor populations, the bot controller's `PawnClass`, GameInfo's `DefaultPawnClass`, the pawn pointer status and raw replication flag storage. It also reports which UnrealScript class declares the actual `RestartPlayer` UFunction, because the active Bio override may differ from the original TGTeamGame script.

**Progress without restarting a match:** `tools/server_spawner/afdev_bio_live_census.py` is a standalone no-install Python 3.12 diagnostic which opens the exact AFDEV PID and GWorld from `SESSION_READY.json` with **Windows read-only process access** and locates the live `TGBioMatch` actor from the original UE3 actor list. It does not start, restart, patch, suspend, or inject anything. Verification against the original Windows dump: correctly discovered the exact historical `TGSVGame` GameInfo actor, four original `TGIFPlayerStart` actors and one possessed `TGSVPlayerPawn`. A new live Bio run is still required to observe Horror City's own classes if the old AFDEV process has ended.

With the **existing game/DS still running** from the root of the feature branch:

```powershell
py -3.12 .\\tools\\server_spawner\\afdev_bio_live_census.py `
  --ready-file "C:\\Users\\Admin\\AppData\\Local\\Temp\\assaultfire-ds-hv8bm_de\\room-1-slot-0\\SESSION_READY.json" `
  --output .\\BIO_LIVE_DIAGNOSTIC.json
```

Run only while that PID exists; if it has exited, the script will report unavailable and perform **no action**. Send `BIO_LIVE_DIAGNOSTIC.json`. That evidence should determine if the missing piece is available PlayerStart actors, a Pawn spawned but not possessed, or missing controller/PRI attributes; it still cannot conclusively distinguish every UnrealScript early-return branch.

**Active status:** genuine native bot controller and PRI **verified**; live Pawn absent even after one original RestartPlayer; Advanced Python AI **offline only**, not controlling a live character. `main` and the native ServerMove patch remain untouched.

## Third live Bio diagnostic and next read-only investigation (2026-10-21, 11:31)

The user supplied the full new `loader(20261021-073052).log`, `SESSION_READY(6).json`, `SESSION_READY.json.bio-bot-probe(3).json`, a gameplay screenshot, and a complete pasted terminal session. Their attempted live-census command failed because it addressed the **previous**, deleted `assaultfire-ds-hv8bm_de` runtime folder; the new server startup explicitly advertised `assaultfire-ds-joxbvbhm`. This is a runtime-path issue, not evidence of a failed scan.

The new run reconfirms: a genuine `TGTeamBot` controller and `TGBioPlayerReplicationInfo`, `NumBots` 0→1, `Pawn` strictly null before and after original `RestartPlayer`, and a retail scoreboard entry named Enigma marked dead. Crucially, the expanded scan shows **36** native Bio spawn points (`TGBioPlayerStart` and `TGBioZombieStart`), plus **one correctly possessed human `TGBioPlayerPawn_Content`**. Thus the map does contain spawn positions and the pawn class can spawn at least for humans; the issue is specifically in the bot lifecycle/eligibility, not the absence of the native map assets. Shared PRI BoolProperty raw DWORDs (`0x40` at the same `+520` storage) are **not decoded flags**: multiple properties share a word and require their individual bitmasks before any `bBot`/`bIsSpectator` conclusions.

Original `TGTeamGame.RestartPlayer` in the historical dump was 235 script bytes; the **actual live Bio** `RestartPlayer` logged **1204 script bytes**, flags `0x00820002`. This is compelling evidence the Bio game executes a materially different override; do not bypass it with an unverified generic parent call or force-fill the Pawn pointer. The `RestartPlayer` trampoline completed but no new Pawn was created; adding more restarts is not useful.

**Implemented now:** an optional read-only live UnrealScript exporter in `afdev_bio_script_probe.py` and integrated `afdev_bio_live_census.py`. It traverses the actual class hierarchy and exports bounded metadata for `RestartPlayer`, `SpawnDefaultPawnFor`, `ChoosePlayerStart`, `CanAddBotInThisGameMode`, `AddBot`, `AddBots`, etc. With `--include-scripts`, the same tool writes their exact live script bytes as hex for offline analysis. No game-thread suspension, remote writes, spawning, or code injection are performed. Correctly handles byte-aligned (not necessarily 4-byte-aligned) `FNameEntry` and script byte buffers. Validated on the stored PH dump: recovered **19 original UE3 methods**, with byte lengths matching their reflected script lengths, including inherited `TGGame` and `GameInfo` implementations.

The live-census CLI supports **`--latest`**, which scans the bounded current TEMP `assaultfire-ds-*` directories and requires the `SESSION_READY.json` PID and GWorld to match the *currently running* AFDEV process; this eliminates stale path copy/paste from prior runs. Stop if no valid process is found; do not restart a match just for this investigation.

**Next evidence collection, if current AFDEV process is still running** (feature branch refreshed first):

```powershell
git pull --ff-only origin feature/intelligent-match-bots
py -3.12 .\\tools\\server_spawner\\afdev_bio_live_census.py --latest --include-scripts --output .\\BIO_LIVE_DIAGNOSTIC.json
```

Send `BIO_LIVE_DIAGNOSTIC.json`. It contains the *loaded* Bio-specific function bodies for diagnosis and the latest Pawn/PRI/spawn-point census. It may be larger than the earlier diagnostics because it includes bytecode hex, but remains bounded. No new match test is needed if the game is still running; otherwise the next game session must stay alive while the read-only command executes.

**Current status:** Native bot controller creation and PRI replication verified; Bio Pawn creation still fails; the Python Advanced AI is standalone and must not be wired into gameplay until the UE3 Pawn/possession barrier is solved.

## Fourth checkpoint: diagnostic files disappearing on room teardown (2026-10-21)

The latest user-run command was:

```powershell
py -3.12 .\\tools\\server_spawner\\afdev_bio_live_census.py --latest --include-scripts --output .\\BIO_LIVE_DIAGNOSTIC.json
```

It returned `[AFDEV-BIO-LIVE] UNAVAILABLE: no DS SESSION_READY.json found`.

**Verified cause in server source:** `server/assaultfire_ds_spawner.py` deletes a released room's temporary IPC directory in `_stop_allocation()` with `shutil.rmtree(p["dir"])`, and deletes a temporary DS runtime root at shutdown. Thus a late `--latest` invocation has no `SESSION_READY.json` to discover. This is not evidence that UE3 bot spawning has regressed, but does mean a diagnostic cannot recover an exited process's state.

**Fix implemented** on `feature/intelligent-match-bots`:

- New `tools/server_spawner/afdev_bio_persistent_capture.py` reads the authoritative live GameInfo UnrealScript body inventory and bounded UE3 actor/Pawn census **once inside the already-running AFDEV loader**, after the existing one-bot probe. It also embeds the full `bot_probe` result. This is read-only; it performs no extra native function calls, patching, movement, or process suspensions.
- Evidence is written atomically to `<repo>/runtime/bio-bot-captures/BIO_NATIVE_<instance>_PID<pid>_<timestamp>.json`. The repository's `.gitignore` ignores `runtime/`. DS spawner temp-room cleanup does not remove this file.
- `server/assaultfire_ds_spawner.py` now reports `persistent_capture=<exact path>` in its regular `BIO-BOT` console status. The AFDEV loader also prints `[AFDEV-BIO-BOT] PERSISTENT SCRIPT/PAWN CAPTURE: <path>`.
- Independent offline validation: parsed the changed Python files, checked non-Bio mode fail-closed, and used the saved Windows UE3 full dump as the actual read-only memory fixture. The new helper created its atomic JSON file, embedded 19 original UnrealScript methods with bytecode, retained bot probe metadata and a successful UE3 actor census; it left no `.tmp` files.

**Next single isolated test:** pull the latest branch, set `AF_BIO_BOT_COUNT=1`, remove the ineffective `AF_BIO_BOT_RESTART` variable (if present), and start the user's usual `py -3.12 .\\server\\assaultfire_server_v143b.py --server-only`. Enter Mutation/Horror City as usual. No second diagnostic command is necessary. After native bot probe finishes, check `runtime/bio-bot-captures` and upload the newest `BIO_NATIVE_*.json` file. It remains present even if the room closes. If the process crashes before capture, use its loader log.

**Blocking development work:** Recover and analyze the **live Bio `RestartPlayer`** and pawn spawning bytecode from that saved file to establish the actual early-return branch; only then decide whether a verified native bot spawn fix is safe. The Advanced AI sidecar remains disconnected from live actor control.

## Fifth live run — persistent original Bio capture confirmed (2026-10-21, 15:17 local)

User's real Mutation/Horror City screenshot and uploaded `SESSION_READY(7).json`, `SESSION_READY.json.bio-bot-probe(4).json`, `BRIDGE_STATE(10).json`, `loader(20261021-111656).log`, and ZONE log confirm:

- Dedicated AFDEV process PID **7956** was ready and relaying at UDP 7777. Original game `TGBioGame.TGBioMatch` loaded `Bio-Capital_4_Main`, mode 516.
- Reflected `GameInfo.AddBots(1)` completed. `NumBots: 0 → 1`, and one original `TGTeamBot` controller (`0x19773800`) was observed alongside a `TGBioPlayerReplicationInfo` (`0x246F2800`).
- Its reflected Pawn pointer remained exactly **0** at offset +472; no possessed bot Pawn was observed. The 36 Bio spawn-point actors and one real human `TGBioPlayerPawn_Content` were present. The in-game scoreboard lists **Evolution** as dead; the screenshot does not independently correlate that name to the bot controller.
- The new automatic **persistent read-only capture succeeded**, recording this exact local path:
  `D:\\AssaultFirePH - Copy\\af-emulator-main Original\\runtime\\bio-bot-captures\\BIO_NATIVE_room-1-slot-0_PID7956_20261021-111710-299375.json`.
- That **actual `BIO_NATIVE_*.json` file has not yet been uploaded to the conversation**. The uploaded probe report references its path but contains **no live UFunction script bytecode**. Neither the latest log nor screenshot can establish which Bio UnrealScript conditional blocks Pawn creation. Do not make more speculative native calls.
- The connected Windows remote-desktop device was offline when checked, so it could not be read remotely.

**Next required step (no new game test):** upload the exact persistent `BIO_NATIVE_room-1-slot-0_PID7956_20261021-111710-299375.json` file from `runtime/bio-bot-captures`. Analyze the captured `script_inventory.methods` entries for `TGBioMatch.RestartPlayer`, `SpawnDefaultPawnFor`, `ChoosePlayerStart`, `AddBot`, eligibility checks and inherited override resolution. Only implement native spawn activation after verifying the branch from this loaded original-bytecode evidence. The Advanced Python AI stays in dry-run, non-actuating mode.

## Original live Bio UnrealScript capture analyzed (2026-10-21)

**Artifact actually provided:** `BIO_NATIVE_room-1-slot-0_PID7956_20261021-111710-299375.json` (~54.6 KB). This is the previously missing **read-only original runtime bytecode capture**: 24 verified UFunction bodies with byte lengths and SHA-256 hashes. The GameInfo hierarchy includes `TGBioMatch → TGRoundMatch → TGTeamGame → TGPVPGame → TGGame → UTGame → ... → GameInfo`.

**Confirmed critical mode gate in original `TGGame.CanAddBotInThisGameMode`:**

- Original 37-byte UFunction body has a complete `EX_JumpIfNot` conditional containing native opcode `0x9A` (**native 154, integer equality**), an `EX_IntConst` value `0x00001002` (**4098**), and separate `EX_Return EX_True` versus `EX_Return EX_False` paths.
- The matching original predicate is `ModeId == 0x1002`. Bio Mutation's actual `ModeId` is `0x0204` (**516**), so **stock general bot eligibility excludes Bio Mutation**. This has been strictly verified from bytecode structure and the saved script SHA, not merely guessed from a function name.
- This explains why `GameInfo.AddBots(1)` can create a real `TGTeamBot` and `TGBioPlayerReplicationInfo` while no bot Pawn exists, but is **not in itself a proven causal execution trace** of the Pawn failure. The forced `AddBots` call bypasses normal eligibility and may omit Bio-specific initialization.
- Do **not** spoof mode ID 4098 to pass this check: that would misrepresent Bio match rules to game logic. A genuine Bio bot implementation must handle the player/controller/Pawn/PRI lifecycle and infection semantics inside mode 516.

**Original function call chain verified by matching exact captured UFunction addresses inside `EX_FinalFunction` instructions:**

```text
TGBioMatch.RestartPlayer
  -> TGTeamGame.RestartPlayer
  -> TGPVPGame.RestartPlayer
  -> TGGame.RestartPlayer
        -> UTGame.RestartPlayer
              -> GameInfo.RestartPlayer
```

These are **static references**, not proof that every conditional reaches the next call at runtime. The `TGGame.RestartPlayer` bytecode includes original log strings stating the client is not loading-complete and spectator mode cannot spawn a Pawn; those are plausible early exits for a synthetic native bot controller. The actual runtime branch or individual reflected bit masks were not captured. `TGBioMatch.RestartPlayer` itself is 1,204 script bytes. `TGBioMatch.SpawnDefaultPawnFor` is a separate original 2,014-byte implementation containing engine spawn and alternate-start attempts. The Bio runtime has 36 original spawnpoint actors and a fully spawned human Pawn, but bot `Controller.Pawn == NULL`.

**Implemented** `tools/server_spawner/afdev_bio_bytecode_audit.py` on `feature/intelligent-match-bots`. This no-dependency, offline-only script validates exported method lengths, hashes, the exact mode-gate bytecode pattern, original known inter-function call references and human-readable error literals; it intentionally never invokes, patches, or modifies UE3.

To reproduce on an uploaded persistent capture:

```powershell
py -3.12 .\\tools\\server_spawner\\afdev_bio_bytecode_audit.py --capture .\\BIO_NATIVE_room-1-slot-0_PID7956_20261021-111710-299375.json --output .\\BIO_BYTECODE_AUDIT.json
```

**Next engineering direction (still unimplemented, not a live-test request):** Recover live UBoolProperty masks for the replicated bot's `bBot`, `bWaitingPlayer`, `bOnlySpectator`, `bIsSpectator`, and `bOutOfLives` state, plus the runtime return branch from original `TGGame.RestartPlayer`. Confirm which guard exits before `UTGame.RestartPlayer` and the Bio `SpawnDefaultPawnFor` call. Build a Bio-specific, authoritative Pawn creation/possession path rather than repeatedly forcing stock `AddBots` or `RestartPlayer`; only then activate the Advanced Python AI.

**No in-game successful Bio bot Pawn, movement, infection or combat has been proven yet.** The Python advanced tactical planner remains **dry-run only**.

## Native PRI flags and missing-equipment hypothesis narrowed (2026-10-21)

**Definitive original UE3 BoolProperty metadata, recovered read-only from the saved PH Windows dump:**

All five original `PlayerReplicationInfo` flags reside at offset `+0x208` (520) and use a distinct `UBoolProperty.BitMask` at field offset `+0x84`:

| Flag | Original bit mask | Value for supplied Bio `TGTeamBot` PRI raw DWORD `0x40` |
| --- | --- | --- |
| `bBot` | `0x40` | **true** |
| `bIsSpectator` | `0x02` | false |
| `bOnlySpectator` | `0x04` | false |
| `bWaitingPlayer` | `0x08` | false |
| `bOutOfLives` | `0x20` | false |

Thus the captured Bio `TGTeamBot` **was correctly marked as a bot**, not as a spectator, waiting player, or out-of-lives. Do not attempt to override these flags. This interpretation depends on the verified same-build property layout; it does not by itself isolate all Bio-specific guards.

**Important original runtime source evidence:** The captured `TGGame.RestartPlayer` contains string messages and references to these guards: `TGPlayerController.bWaitingLoadingProcessComplete`, `PlayerReplicationInfo.bOnlySpectator`, `TGPlayerReplicationInfo.CharInfo`, `AvatarCharInfo.CharData`, `AvatarCharData.ItemEquipItemIDs`, `TGPlayerReplicationInfo.Uin`, and `bCanDirectlyConnectDS`. Static references are not proof of a particular branch executing on the bot.

The nested original `ItemEquipItemIDs` array resides at the verified reflected layout:

```text
TGPlayerReplicationInfo.CharInfo       +0x760, StructProperty(AvatarCharInfo)
AvatarCharInfo.CharData                 +0x044, StructProperty(AvatarCharData)
AvatarCharData.ItemEquipItemIDs         +0x01C, ArrayProperty FScriptArray
                                             total PRI-relative +0x7C0
```

A focused read-only check of the **saved original PVE dump** found its genuine player `TGSVPlayerPawn`'s controller/PRI equipment array at `+0x7C0` with **16 entries** (capacity 17). This is **not proof** that the Bio bot's inventory is empty; the previously captured `BIO_NATIVE_*.json` did not include the bot's equipment-array metadata.

**Implemented native census enhancement** on this feature branch: it reads `UBoolProperty.BitMask` at +0x84 and reports decoded true/false for each bot PRI flag, then resolves the three struct/array properties by *name, owning class and reflected type* before counting `ItemEquipItemIDs` for both actual human Pawn controllers and bot controllers. It reads only the array header (count/capacity) and **never copies private inventory IDs**, writes to game memory, or invokes UE3 functions. On the original dump, the full reflected nested count passed with `count=16`, `capacity=17`.

The persistent capture now also contains bounded named UnrealScript UObject references through `afdev_bio_script_symbols.py`. Original Windows-dump verification resolved **58 valid UObject/property names**, including the exact `TGGame.RestartPlayer` guard inputs. This gives much more diagnostic value on the next live Bio capture.

**Next required check:** one new Mutation/Horror City match with `AF_BIO_BOT_COUNT=1`, `AF_BIO_BOT_RESTART` unset, using the updated feature branch. Upload the automatically saved newest `runtime/bio-bot-captures/BIO_NATIVE_*.json`. Confirm `native_census.bot_controllers[0].pri_loadout.count`, `spawn_environment.pawn_examples[0].controller_pri_loadout.count`, decoded PRI masks, and resolved live `script_symbol_references`. If native bot loadout is uninitialized relative to the human's, the next implementation must initialize the missing original bot state through a verified UE3 path rather than spoofing human clients or forcing Pawn pointers.

**Current state:** stock general bot eligibility rejects mode 516 (requires 4098), native `TGTeamBot` creation works, but Bio Pawn/possession is still blocked. Advanced Python tactics remain dry-run.

## Sixth live Bio run — exact original controller-type incompatibility identified (2026-10-21, 15:47)

**Uploaded original evidence:** `BIO_NATIVE_room-1-slot-0_PID10792_20261021-114739-774695.json` (88,206 bytes), screenshot and `Pasted text(20261021-114651).txt`. The live capture contains **24 original UFunction scripts**, **149 named UObject/field symbols resolved from 153 candidates**, and the real server's actor census.

**Native engine observation:**
- Bio mode 516 on `Bio-Capital_4_Main`; `GameInfo.AddBots(1)` completed, `NumBots 0→1`, one `TGTeamBot` at `0x18FE3800`, `TGBioPlayerReplicationInfo` at `0x23D62800`.
- The replicated bot is **bBot=true**, **bIsSpectator=false**, **bOnlySpectator=false**, **bWaitingPlayer=false**, **bOutOfLives=false**, but **bDead=true**. That matches the user's *Enigma / Dead* scoreboard screenshot; do not conflate this with a healthy spawned pawn.
- The bot's `CharInfo.CharData.ItemEquipItemIDs` array is **populated**, count **14**, capacity **17**. The real human's corresponding array has **22**, capacity **40**. A completely missing loadout therefore does **not** explain the bot's failure; the differences in equipment identity/validity were not established (private IDs were intentionally never collected).
- The native bot's `Controller.Pawn` pointer is exactly **null** and **no unpossessed Pawn actor exists**. Bio's default Pawn is valid (`TGBioPlayerPawn_Content`), and the human has a possessed Pawn. There are 36 Bio native spawn points.

**New decisive script evidence:**
- The actual loaded `TGBioMatch.SpawnDefaultPawnFor` (2,014 script bytes, SHA-256 `85def262...` in prior run, relocated binary layout in latest run) contains **two exact `EX_DynamicCast (0x2E)` operands targeting UClass `TGBioPlayerController`**, at script byte offsets **6** and **153**.
- The actual loaded `TGBioMatch.ChoosePlayerStart` (1,583 bytes) contains another **two exact `TGBioPlayerController` dynamic-cast operands**, at offsets **40** and **71**.
- Actual `TGTeamGame.RestartPlayer` references a `TGTeamPlayerController` cast, and `TGGame.RestartPlayer` a `TGPlayerController` cast; `TGBioMatch.RestartPlayer` also has a general `PlayerController` cast at offset **1088**.
- **But** original stock `AddBots` instantiates **`TGTeamBot`** (AIController family), not `TGBioPlayerController` (player-controller family). Bio-specific spawning code's explicit controller casts are thus a strong direct **controller-type mismatch** and a more plausible structural cause than a nonexistent map, empty equipment, or spectator PRI flags.
- These are validated opcode-and-pointer matches from the user's complete original-script evidence, **not** proof of the exact runtime branch. A full original UE3 interpreter trace has not been captured. Do not overwrite class pointers, fake inheritance, or force-call latent movement to bypass this incompatibility.

**Engineering changes pushed:**
- The offline, no-install `afdev_bio_bytecode_audit.py` now reports every verified `EX_DynamicCast` to Bio/player-controller types found in the important loaded scripts, and flags `bio_specific_controller_casts_vs_stock_bot_class` as a class compatibility warning, distinct from a *confirmed blocking execution branch*.
- The next read-only native census will collect the **actual UClass.Super ancestry** of the bot and human Pawn controller and report `is_bio_player_controller_subclass`, so future captures can establish original inheritance compatibility directly. No game writes or new ProcessEvent calls were added.

**Immediate development consequence:** Stop trying the unchanged generic `AddBots`+Bio `RestartPlayer` path as though it could spawn a playable Mutation bot. A successful implementation needs a *Bio-compatible authoritative actor lifecycle* (controller creation, Team/PRI integration, Pawn spawn/possession, infection/mutation role transition, replication, movement and combat). Any base-class restart bypass remains speculative and should not be dispatched without reflected ABI checks and isolated risk-gated testing. The Advanced Python AI planner is still off the native game actuator path.

The latest uploaded evidence has been analyzed: **do not request the user re-run this same unchanged test**. Wait until a concrete new native-compatible spawn mechanism is implemented or an additional specific runtime observation becomes indispensable.

## Seventh milestone — opt-in original base GameInfo Pawn experiment (2026-10-21)

The earlier live Bio Mode 516 reports show that ordinary AddBots creates a genuine pawnless TGTeamBot and PRI. The original TGBioMatch SpawnDefaultPawnFor and ChoosePlayerStart scripts contain explicit TGBioPlayerController casts; the original Bio RestartPlayer attempt was ineffective. This experiment does NOT pretend the stock generic path is playable.

New files: tools/server_spawner/afdev_bio_pawn_activation.py validates exact reflected original UFunction declarations and class ancestry; tools/server_spawner/afdev_bio_activation_runner.py implements a one-shot, fail-closed state machine.

Verified against the original PH AFDEV Windows memory dump:
- Base GameInfo.SpawnDefaultPawnFor(NewPlayer, StartSpot) takes 12 bytes: two ObjectProperty pointers at offsets 0 and 4 and an ObjectProperty Pawn return at offset 8. Original UFunction flags 0x00820002, script length 286, generic script thunk 0x0048DB10. The reflected original UFunction is at 0x146472A0 in the historical dump.
- Inherited UTBot.Possess(aPawn, bVehicleTransition=false) has exactly two properties at offsets 0 and 4, with an 8-byte parameter struct, flags 0x00020002, script length 316 and thunk 0x0048DB10. Original reflected UFunction is at 0x20BAEB60 in the historical dump.
- Both exact reflected signatures passed a read-only original-dump verification. Offline mocked state-machine checks passed both the successful native possession observation and null-Pawn fail-closed cases. All modified Python files passed syntax parsing.

Implementation: if and ONLY if AF_BIO_NATIVE_PAWN_PROBE=1, after the existing one-bot AddBots probe reports a genuine TGTeamBot, run a separately gated activation. Require ModeId 516, one native TGTeamBot deriving from UTBot (not TGBioPlayerController), correct PRI bBot=true and no spectator status, NumBots=1, Pawn exactly null, and a native TGBioPlayerStart. Call original BASE GameInfo.SpawnDefaultPawnFor ONCE with the correct 12-byte parameter layout. If it returns an authoritative unpossessed TGBioPlayerPawn_Content actor, call the original inherited UTBot.Possess ONCE with exact 8-byte parameters. Re-read the bot/Pawn actor census. Stop after any failed gate, null return, or mismatched actor. Do not force actor/class pointers or execute latent movement.

The original game files, stable main and retail client remain unchanged. The default flag is OFF. Server BIO-BOT console and persistent runtime/bio-bot-captures/BIO_NATIVE_*.json contain the activation stage and outcome. A native possession pointer observation does not yet establish retail-client replication or working Advanced Python combat/infection AI.

NEXT NECESSARY SINGLE LIVE TEST (experimental native game-thread calls may crash AFDEV; use an isolated room and stop if it crashes):
    git switch feature/intelligent-match-bots
    git pull --ff-only origin feature/intelligent-match-bots
    $env:AF_BIO_BOT_COUNT = '1'
    $env:AF_BIO_NATIVE_PAWN_PROBE = '1'
    Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
    py -3.12 .\server\assaultfire_server_v143b.py --server-only

Create a single Mutation / Horror City match, enter normally and observe one BIO-BOT pawn_activation=<status>. Upload the newest persistent BIO_NATIVE_*.json and AFDEV loader log, especially if the native process exits. Do not re-run until the outcome is analyzed. Turn experiment off afterward with Remove-Item Env:AF_BIO_NATIVE_PAWN_PROBE -ErrorAction SilentlyContinue.

Current status: base Pawn spawn and inherited bot possession preflights/dispatcher implemented and offline verified. REAL Bio Pawn spawning and Advanced AI ACTUATION are not yet confirmed.

Additional original-dump verification: the *actual* TGTeamBot UClass at 0x20A59000 inherits TGTeamBot → TGBot → UTBot → UDKBot → AIController → Controller → Actor → Object. This validates the selected native UTBot.Possess method's inheritance, without fabricating a controller type. The activation runner also recognizes an already-possessed returned Bio Pawn and does not call Possess twice. No live Bio success is claimed from these static/offline checks.

## Eighth live run — AddBots blocked by misclassified x86 resume EIP (2026-10-21 16:41–16:42 local)

User supplied the actual BIO_NATIVE_room-1-slot-0_PID9896_20261021-124143-956671.json, LaunchPlaintext(20261021-124210).log, and screenshot showing only one real player. This is a NEW pre-dispatch regression, not proof the experimental base Pawn activation failed:

- Real mode 516 / Bio-Capital_4_Main / TGBioMatch loaded. Native GameInfo.NumPlayers reached 1; GameInfo.NumBots was still 0.
- bot_probe.status=native_addbots_signature_blocked, reason='invalid resume_eip pointer'. No UFunction AddBots was dispatched; actor census recognized_bot_controllers=0 and possessed_bot_pawns=0. pawn_activation.status=blocked_stock_bot_not_verified, correctly skipping the new base Pawn/UTBot possession experiment.
- AFDEV did not provide evidence of successful bot/Pawn spawning. The screenshot's one-player scoreboard is expected when the prerequisite AddBots call never executes.
- Root cause in afdev_bio_direct_spawn.build_addbots_trampoline: the same _ptr validator (requiring 4-byte UObject alignment) was incorrectly applied to resume_eip. Machine-code EIP is BYTE addressed and often points to an unaligned x86 instruction. E.g. 0x00654321 is a legitimate instruction address but not a valid aligned UObject pointer.

Fix committed on feature/intelligent-match-bots: retain strict 4-byte alignment for UObject and parameter/data pointers; permit a byte-aligned resume EIP within valid 32-bit user space. The loader now calls _verify_bio_resume_eip before modifying the thread's EIP: query VirtualQueryEx to require the original instruction is inside committed executable memory, reject PAGE_NOACCESS/PAGE_GUARD and uncommitted/nonexecutables, verify the byte can be read via ReadProcessMemory, and log the exact verified original EIP and page protection. If preflight fails, native game-thread redirect never occurs.

Verification: fetched updated source from the feature branch; Python AST parsed the loader and module; three aligned/unaligned instruction EIP trampoline tests passed, invalid data/null EIP were rejected, and the mocked exact VirtualQueryEx gate accepted a legal odd EIP but rejected nonexecutable, guard and uncommitted memory. The new patch has NOT yet been tested live on Windows.

NEXT LIVE TEST: Refresh feature/intelligent-match-bots; continue to use AF_BIO_BOT_COUNT=1 and AF_BIO_NATIVE_PAWN_PROBE=1, AF_BIO_BOT_RESTART unset, then launch the usual py -3.12 .\\server\\assaultfire_server_v143b.py --server-only. In an isolated Mutation/Horror City room, watch [AFDEV-BIO-BOT] AddBots verified game-thread EIP and [DS-SPAWNER] BIO-BOT ... pawn_activation=...; upload the newest persistent runtime/bio-bot-captures/BIO_NATIVE_*.json and the AFDEV loader log. Stop rather than repeating if the native process crashes.

Current truth: no bot spawned in the latest run because the EIP validation blocked AddBots entirely. The new native base-GameInfo Pawn experiment remains implemented/opt-in, but UNTESTED by this run. Advanced Python AI remains disconnected.

## Ninth live observation: visible Bio bot is unarmed/abnormal and disappears (2026-10-21)

**User observation:** the latest original Mutation/Horror City screenshot visibly contains a second human-shaped actor (red-tinted, awkward movement/pose) alongside the real player's melee weapon. The user explicitly reported the bot had **no weapons**, **behaved weirdly**, and **left the game** afterward. The screenshot alone does not establish whether the native UE3 Pawn was destroyed, unpossessed, removed from game rules, or merely disappeared from the retail client's scoreboard. The actual newest `BIO_NATIVE_*.json`/loader logs for this successful-visible run have not yet been provided in this chat; do not invent the original `pawn_activation` result.

**Likely architectural context, not a proven crash or event trace:** the original game-mode controller is `TGBioPlayerController`, but the existing synthetic `TGTeamBot` is an `AIController` family object. The feature's original base `GameInfo.SpawnDefaultPawnFor` plus `UTBot.Possess` can potentially produce a replicated native Pawn, but this bypasses Bio-specific `RestartPlayer`, equip/inventory initialization, spawn rules, infection state, and player lifecycle. It is not safe to repeatedly force spawn or fake `Pawn.Weapon` pointers merely because the retail client briefly renders the Pawn.

**Read-only diagnostic milestone, no mutation/weapon hack yet:**
- `afdev_bio_native_census.py` now inspects the reflected `Pawn.Weapon` and `Pawn.InvManager/InventoryManager` UObject properties, reporting the actual object/class for both human and bot Pawns. It also reports whether the bot's claimed Pawn remains in the authoritative persistent level actor array. All metadata is derived from original UE3 reflection, not borrowed offsets.
- Original AFDEV process-dump validation: the saved `TGSVPlayerPawn` correctly resolved `Weapon = TGWeap_QBS09_Content`, `WeaponPropertyOffset = 984`, `InventoryManager = TGSVPlayerInventoryManager`, `InventoryManagerOffset = 980`. This verifies the general UE3 Pawn/weapon introspection, **not** the current Bio bot's weapon.
- New `tools/server_spawner/afdev_bio_lifecycle.py` is a **passive** bounded 0–120-second recorder. It samples at elapsed seconds 0,1,2,4,7,11,16,22,30,45,60,90,120, then stops. It records native GameInfo `NumBots/NumPlayers`, live actor counts, each bot's controller/Pawn/PRI flags/equipped-item count, Pawn active-array membership, Weapon and InventoryManager class, and loss/transformation events. It never invokes UE3 functions, writes game memory, causes a respawn or changes AI. Its incremental atomic JSON file is saved to gitignored `runtime/bio-bot-captures/BIO_LIFECYCLE_<room>_PID<...>.json` and survives temporary DS room cleanup.
- The existing AFDEV loader now starts this recorder after its initial native bot probe, while the process is still alive, and saves a final status on exit. The standard server log and per-room bot probe JSON expose `lifecycle_capture` with the exact path.
- Focused mocked timeline verification passed transitions for weapon created, Pawn pointer lost, PRI bDead changed, native controller disappeared, `NumBots` dropped and unexpected-free retention. All changed Python files passed AST syntax verification.

**Next necessary test** (one isolated Bio/Horror City match using the existing feature branch behavior): keep `AF_BIO_BOT_COUNT=1`, `AF_BIO_NATIVE_PAWN_PROBE=1`, `AF_BIO_BOT_RESTART` unset; wait until the bot disappears or one minute passes, then upload the latest **BOTH** `runtime/bio-bot-captures/BIO_LIFECYCLE_*.json` and `BIO_NATIVE_*.json` plus AFDEV loader log if available. Stop if AFDEV crashes; do not repeatedly spawn bots. The timeline will separate server-side controller destruction from Pawn loss, death transition, or a client-side-only disappearance, and reveal original inventory/weapon initialization status. Once that native source is proven, fix the actual Bio-specific inventory/lifecycle logic and only then engage the Advanced Python AI.

## Tenth live observation — actual native bot death/removal timeline (2026-10-21)

**Evidence read directly from user uploads:**

- `BIO_LIFECYCLE_room-1-slot-0_PID10244_20261021-130939-241423.json` and `BIO_NATIVE_room-1-slot-0_PID10244_20261021-130938-796411.json`.
- Original Bio mode **516**, map `Bio-Capital_4_Main`, game `TGBioMatch`, AFDEV PID **10244**.
- `UTGame.AddBots(1)` dispatched through the original ProcessEvent, `GameInfo.NumBots` became **1**. The NEW original-base `GameInfo.SpawnDefaultPawnFor` returned a valid `TGBioPlayerPawn_Content` and the original `UTBot.Possess` completed; **both authoritative Actor.Controller and Controller.Pawn agree** on `TGTeamBot=0x19103800` / `Pawn=0x24591400`. Retail screenshot independently showed the bot model; this proves native Pawn/possession and actual client visibility (not attack/movement correctness).
- Immediately after possession, Pawn's genuine `TGBioPlayerInventoryManager` exists at `0x2510FC80`, PRI's equipped-item array has **14 entries**, but **Pawn.Weapon is genuinely null**. Meanwhile the human has an initialized `TGWeap_QBS09_Content` and its own inventory manager. Every observed living bot sample through **11.031 seconds** retained a null Weapon, a possessed Pawn, `bBot=true`, **`bDead=false`**.
- Native time series: at `0.016, 1.437, 2.875, 4.266, 7.656, 11.031` seconds, bot count 1, controllers 1, Pawn count 2. At **16.469 seconds**, bot controller no longer exists, `GameInfo.NumBots` drops **1→0**, while total native Pawn count remains **2**. At **22.781 seconds**, total native Pawn count drops **2→1**. This rules out a mere client UI/scoreboard disappearance; controller removed first, Pawn subsequently removed.
- The user observed the bot **died and left**. Since no sample covered the interval from 11.031 to 16.469 seconds, original `bDead` was never caught changing to true. **Do not claim death caused removal or cleanup caused death** without additional live evidence. Infection/round transition timing near 15 seconds is plausible but **not confirmed** from these captures.
- Current Advanced Python AI remains disconnected; default engine bot does not have a weapon or verified shooting/locomotion, despite Pawn replication.

**Changes pushed (read-only, no native mutation):**

1. `afdev_bio_native_census.py` now recovers the original UE3 **Pawn.Health, Actor.LifeSpan, bDeleteMe, bPendingDelete and bTearOff** through exactly typed reflected UProperty metadata. On the saved 584-MiB original AFDEV full dump, it correctly returned `Health=200`, `LifeSpan=0`, `bDeleteMe=false`, `bPendingDelete=false`, `bTearOff=false` for a real `TGSVPlayerPawn`.
2. `afdev_bio_lifecycle.py` now intensively samples elapsed 9–22 seconds (up to one sample per loader second) and remembers the original bot Pawn pointer even **after the TGTeamBot controller vanishes**. It separately records Pawn owner, active actor membership, health, destruction/lifespan, weapon and inventory state, controller destruction flags, counts, and each transition.
3. Offline simulated snapshots of **Pawn health 100→0, controller deleted while Pawn remains, then Pawn actor disappears** passed with distinct `tracked_pawn_health_changed`, `controller_disappeared`, `tracked_pawn_owner_changed`, `tracked_pawn_disappeared` and `num_bots_changed` events. All touched Python files passed AST parsing.

**Next necessary ONE isolated live test:** Pull `feature/intelligent-match-bots`, run current `AF_BIO_BOT_COUNT=1`, `AF_BIO_NATIVE_PAWN_PROBE=1`, `AF_BIO_BOT_RESTART` unset, launch `py -3.12 .\\server\\assaultfire_server_v143b.py --server-only`, and enter Mutation/Horror City. Observe until bot disappears or 30 seconds after its native spawn; upload **new** `BIO_LIFECYCLE_*.json` and `BIO_NATIVE_*.json`. Stop if AFDEV crashes. This is not another test of whether SpawnDefaultPawnFor works (it DOES); the sole question is whether original Pawn Health hits zero, destruction flags or lifespan change before `NumBots` drops, or whether round rules explicitly destroy the controller first. Do not repeatedly respawn as a workaround.

**Next implementation after that classification:** use original Bio-compatible inventory/spawn/death lifecycle rather than direct synthetic pointer edits or magic weapon IDs; only then activate native/advanced AI weapons, movement, infection and combat.

## Eleventh live run — original plaintext AFDEV proves forced suicide and invalid Bio teardown (2026-10-21 17:24 local)

**Exact supplied artifacts:** `BIO_NATIVE_room-1-slot-0_PID4152_20261021-132423-964262.json`, `BIO_LIFECYCLE_room-1-slot-0_PID4152_20261021-132424-611524.json`, **`LaunchPlaintext(20261021-132520).log` from the genuine AFDEV dedicated-server runtime** (the log explicitly says `NetMode=NM_DedicatedServer`, includes all native Bio event/AI script traces).

**Attribution and event sequence from original engine log:**
- `17:24:17.961`: stock `AddBots` executed inherited `TGRoundMatch.AddBot → TGGame.AddBot → UTGame.AddBot`; UE3 logged `Bot Family ID LIAM`, 14 Avatar entries, and `added bot`.
- `17:24:19.466`, `20.527`, `22.176`: ordinary Bio `ChoosePlayerStart` produced **None for TGTeamBot_0**, `GameInfo.RestartPlayer` failed, and original `TGBioMatch.AddFunctionalItemFor`, `TGBioMatch.AddInventoryFor`, `TGPVPGame.AddInventoryFor` repeatedly accessed None `PlayerPawn`.
- `17:24:22.673`: the feature's base GameInfo fallback created `TGBioPlayerPawn_Content_1`. At `17:24:23.328` it inherited `TGBioPlayerReplicationInfo_1` and the nickname `Enigma`; **`TGPawn.NotifyTeamChanged` logged `Team=UTTeamInfo_1`**. Therefore do NOT assume the initial bot Team pointer was null merely because a later round script indexes Teams[-1].
- From `17:24:23` to `17:24:39`, the real engine `UTBot.ChooseAttackMode`, `FightEnemy`, `OnlyHaveMeleeWeapon`, and `ClearShot` repeatedly logged `Accessed None 'Weapon'` on `TGTeamBot_0`. The native census independently showed a real `TGBioPlayerInventoryManager`, **14 equipped entry IDs**, but `Pawn.Weapon == NULL`. Original human initialization successfully `AddInventory` and `SetCurrentWeapon`; forced bot setup never completed the original Bio controller/weapon path.
- `17:24:38.332`: normal Bio infection stage converted the HUMAN player into `TGBioTerminator_Content_0` with `TGBioWeap_TerminatorClaw_Content_0`.
- `17:24:39.699`: Bio logged **twice** `Killed: damageType = DmgType_Suicided`, `KilledPawn = TGBioPlayerPawn_Content_1`, `KilledTeamLeftCount=0`; then `DirectEndRound`. The script generated `TGBioMatch.Teams out of bounds (-1/2)` and later `(2/2)`, `Accessed None 'PC'` in `TGBioMatch.TurnToZombie` and `TGBioPlayerPawn.PlayDying`. It emitted DropOut UIN **0**, `illegal DropOutPRI.iCurBagID=-1`, and `0, Logout Controller` at `17:24:39.700`.
- Native timeline confirms the same: `TGTeamBot=0x19D03800` had a correctly possessed `Pawn=0x24D61400`, `Health=100`, `bDead=false`, and **no Weapon** through the `13.98s` sample; at **15.922s** the controller and `NumBots=1` disappeared and the tracked Pawn had **Health=0**; the Pawn itself remained until **22.25s**. This is **an actual server-side suicide/death, round handling and logout sequence**, not a UI/replication-only disappearance.
- **Causal limit:** the log proves **suicide damage**, invalid team-index **during round ending**, and failed `TGBioPlayerController`-specific transitions. It does not identify the original source statement that first applied `DmgType_Suicided`. Team `UTTeamInfo_1` was present immediately after spawn, so the `-1` index may be calculated in round scoring rather than the initial PRI; do not patch an unverified team pointer or synthesize account UINs to hide the failure.

**Engineering changes in this milestone (all read-only, no further native game-thread calls):**
1. `afdev_bio_native_census.py` now resolves `PlayerReplicationInfo.Team` (reflected `ObjectProperty`, original +0x204), the referenced `TeamInfo.TeamIndex` (reflected `IntProperty`, original +0x1e8), and `TGPlayerReplicationInfo.iCurBagID` (reflected signed `IntProperty`, original +0xbd4), for bot and human separately. No identifying UIN, bag contents or credential data are read. Invalid/unreflected memory fails closed.
2. `afdev_bio_lifecycle.py` now records bot PRI team index, team validity/status, and current bag ID over time; flags transitions individually from Pawn death/controller destruction.
3. `afdev_bio_script_probe.py` expands the captured exact original `TGBioMatch` function bodies to include `Killed`, `DirectEndRound`, `GenericEndRound`, `TurnToZombie`, `AddInventoryFor`, `AddFunctionalItemFor`, `ChangeTeam`, `SetTeam`, `PickTeam`, and defaults. The bounded inventory maximum increases from 24 to **64**.
4. `afdev_bio_script_symbols.py` additionally resolves original named UObject/field references for round, death, infection and team assignment.
5. Original game offline checks: the 584-MiB historical PH dump's **real player** resolves `UTTeamInfo`, `TeamIndex=0`, `iCurBagID=0`, and 16 equipped entries through reflected properties, while the expanded original-game script inventory returns **32 functions**, including inherited `Killed` and `ChangeTeam`. All changed Python files passed AST parsing.

**Next development milestone:** The generic `TGTeamBot`'s original UE3 AIController lineage does not satisfy Bio's `TGBioPlayerController` casts/role-specific equipment and infection paths. Investigate a *verified native Bio-compatible player-controller lifecycle*, including actual team/PRI, valid per-player bag, spawned/equipped Weapon, infection conversions and death handling. The new read-only fields and exact script bodies will distinguish missing team from a Bio-specific invalid index. No repeated native `AddBots → base SpawnDefaultPawnFor → UTBot.Possess` test is needed without a substantive change to game compatibility. **Advanced Python combat tactics remain offline.**

## Twelfth milestone — one original PVP inventory initialization experiment ready (2026-10-21)

Following the original plaintext suicide/Team[-1] report, static reflected original Windows game inspection showed:
- The actual stock original `TGPVPGame.AddInventoryFor(PlayerPawn)` UnrealScript UFunction is declared on the TGPVPGame superclass, has exactly one 4-byte ObjectProperty Pawn parameter at offset 0, flags `0x00020802`, 1,771-byte script body, original UE3 interpreter thunk `0x0048DB10`; the saved full Windows dump's reflected UFunction `0x208CAD40` passed strict exact-signature validation. This script explicitly casts its Pawn to `TGPawn` and its PRI to `TGPVPPlayerReplicationInfo` and uses a `TGInventoryManager`; unlike original `TGBioMatch.RestartPlayer` it does not start with a cast to `TGBioPlayerController`. Static compatibility is not proof it will equip a weapon in live Bio.
- The original `InventoryManager.InventoryChain` is a reflected ObjectProperty (offset `0x1D4` on the saved original build) separate from `Pawn.Weapon`; the original saved PVE human's `InventoryChain` resolves to a real `TGWeap_QBS09_Content`. This distinguishes *creation* from *selection/equipping*.
- Other inherited methods, `Pawn.AddDefaultInventory` and `TGPawn.AddDefaultInventory`, contain only 3 bytes of UnrealScript in the original dump (effectively no meaningful weapon creation). The alternate `UTGame.AddDefaultInventory` in that original PVE instance has a DefaultInventory array of **253 entries**. Do not blindly invoke either as a weapon workaround.

**Changes pushed on feature/intelligent-match-bots:**

1. `afdev_bio_native_census.py` now captures Pawn inventory-manager UClass inheritance and reflected `InventoryChain` actor pointer/class. Bot PRI UClass ancestry is recorded, in addition to the previously added typed `TeamInfo.TeamIndex`, `TGPlayerReplicationInfo.iCurBagID`, health, weapon and flags.
2. New `tools/server_spawner/afdev_bio_inventory_activation.py`: an explicitly opted-in, **ONE CALL MAX** invocation of the original `TGPVPGame.AddInventoryFor(PlayerPawn)`. Only runs after a genuinely possessed `TGTeamBot`/Pawn has been verified, with real `TGBioPlayerReplicationInfo` deriving from `TGPVPPlayerReplicationInfo`, original `TGBioPlayerInventoryManager` deriving from `TGInventoryManager`, valid original team index 0/1 and active bag index 0–4, 1–64 original inventory entries, health >0, no current Weapon, no existing InventoryChain, bBot true, bDead false, and exact original UFunction ABI. **Bad bag -1 or TeamIndex -1 blocks invocation**; never fabricate UIN, alter bag/Team fields, insert actor pointers or invent weapon IDs. If preflight passes, the already verified game-thread ProcessEvent trampoline invokes the original inherited function once and then re-censuses genuine inventory-chain and Weapon actors.
3. Loader only runs the new stage when `AF_BIO_NATIVE_INVENTORY_PROBE=1` **and** `AF_BIO_NATIVE_PAWN_PROBE=1` has observed genuine Pawn possession. Otherwise it records `blocked_no_verified_native_bio_pawn`. The inventory flag is OFF by default. `server/assaultfire_ds_spawner.py` now logs `inventory_activation` and `weapon_native_observed`. The existing `SESSION_READY.json.bio-bot-probe.json` and persistent `BIO_NATIVE_*.json` retain the full state checkpoints.
4. `afdev_bio_lifecycle.py` records inventory chain class/pointer changes independently of Weapon, through death and controller removal. No looped respawn, AI input or tick-level memory writes were added.
5. Offline checks: all four touched Python files syntax parse. Saved original AFDEV memory dump confirmed exactly matching `TGPVPGame.AddInventoryFor` UFunction ABI. Mocked authoritative actor/PRI test allowed **one original inventory call**, reported `native_inventory_created_weapon_unselected` if only the chain changed, and made **zero calls** for invalid bag -1 or invalid team -1.

**NEXT NECESSARY LIVE TEST** (isolated room; can still crash or leave due to original invalid Bio lifecycle; stop if crashes). From repo root after pulling `feature/intelligent-match-bots`:

```powershell
$env:AF_BIO_BOT_COUNT = '1'
$env:AF_BIO_NATIVE_PAWN_PROBE = '1'
$env:AF_BIO_NATIVE_INVENTORY_PROBE = '1'
Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
py -3.12 .\\server\\assaultfire_server_v143b.py --server-only
```

Enter Mutation / Horror City once. Watch for `BIO-BOT ... inventory_activation=...`, capture the latest **both** `runtime/bio-bot-captures/BIO_NATIVE_*.json` and `BIO_LIFECYCLE_*.json` and optionally new `LaunchPlaintext*.log`; stop after one run or on native process crash. Interpret precisely:
- `blocked_invalid_original_bag`: bot's per-match bag was never initialized; cannot safely grant inventory until original bag setup is reconstructed.
- `blocked_invalid_original_team`: TeamInfo/TeamIndex missing or invalid before inventory; repair actual Bio team assignment first.
- `original_inventory_returned_no_native_weapon`: function returned but original game failed to add an inventory actor; examine original bag-to-weapon mapping or Bio subclass gate.
- `native_inventory_created_weapon_unselected`: genuine native Weapon actor is in InventoryChain, but none was selected; investigate original native SetCurrentWeapon with valid actor instead of spawning more.
- `native_weapon_equipped_client_unverified`: genuine server Pawn.Weapon exists, but replication/shooting must still be verified separately.
- `native_inventory_preflight_or_call_failed`: engine signature/state or ProcessEvent failed; stop and inspect before retry.

**This milestone DOES NOT fix suicide or Bio round teardown.** The original log conclusively shows the generic TGTeamBot is suicided and then logged out when the Bio stage transitions; invalid Teams[-1]/Teams[2] and UIN=0 are still unaddressed. A playable intelligent bot requires a native Bio-compatible lifecycle and post-infection AI, not just weapons. This one targeted test is necessary to determine whether the existing authoritative Pawn can receive original inventory *before* attempting the more invasive controller/round work.

## Thirteenth live test — visible bot ghost after logout, inventory preflight false block repaired (2026-10-21 18:00 local)

**Original supplied evidence:** `LaunchPlaintext(20261021-140017).log`, `BIO_NATIVE_room-1-slot-0_PID2252_20261021-140041-751303.json`, `BIO_LIFECYCLE_room-1-slot-0_PID2252_20261021-140042-464884.json`, and two retail screenshots of `Cathode` before and after death/leave notification.

- New opt-in inventory call was **NOT executed**: `bot_probe.inventory_activation.status=blocked_invalid_original_bag`, `attempted_inventory_calls=0`. The original `TGTeamBot` possessed a real `TGBioPlayerPawn_Content` with 100 HP and native `TGBioPlayerInventoryManager`, but `Pawn.Weapon = None`, `InventoryManager.InventoryChain = None`, and `TGPlayerReplicationInfo.iCurBagID=-1`, despite 14 avatar inventory entries. Its **TeamInfo.TeamIndex=1** was valid; the real human had bag 0 and team 0.
- Native lifecycle samples show 100 HP and bot controller present through **12.4 seconds**. At **14.0s** bot Health is **0**, its `TGTeamBot` controller is no longer in the actor array and `NumBots=0`, while the original dead Pawn remains. At **15.609s** Pawn.Controller becomes zero; at **20.437s** the Pawn finally leaves the server's actor array. Thus for several seconds **after UI leave/death** the retail client can still render a *retained corpse Pawn*. The screenshots show the model in a running/awkward pose; original Bio `PlayDying` accesses an absent Bio `PC` when applied to synthetic `TGTeamBot`. This is a **Bio death-animation/controller compatibility failure** plus delayed legitimate engine corpse teardown, not a living bot after logout. Do not blindly destroy the actor during the original death handler.
- Original plaintext at `18:00:55.741` confirms **two Killed notifications for `TGBioPlayerPawn_Content_1` with `DmgType_Suicided`**, then `DirectEndRound`, invalid `Teams[-1/2]` and `Teams[2/2]` accesses, missing `PC` in `TGBioMatch.TurnToZombie` and `TGBioPlayerPawn.PlayDying`, account UIN 0, illegal dropout `iCurBagID=-1`, and genuine `Logout Controller`. The same two screenshots show duplicate Cathode killfeed entries and `Cathode Leave the match`, with the character temporarily remaining visible. **Still no confirmed live infection-compatible AI controller.**

**Crucial new original UnrealScript discovery / corrected safety gate:**
- The original `TGPVPGame.AddInventoryFor` 1,771-byte UFunction explicitly contains `EX_JumpIfNot` + native integer-equality against **`EX_IntConst(-1)`**, followed by `EX_Let` to `DesiredBagIndex` using `BagCharData.DefaultBagIndex`. Original runtime sample UFunction code branch: `iCurBagID == -1 ⇒ DesiredBagIndex = BagCharData.DefaultBagIndex`. This exact branch was independently verified at script sentinel offset **1380**, jump target **1467**, in both the user-uploaded live Bio script and the saved original full AFDEV Windows dump, despite relocated UProperty addresses. **-1 is the original unset-bag sentinel, not intrinsically an invalid input to this method.** Our earlier `bag < 0` gate was overprotective and prevented the very default-bag initializer it needed to invoke.
- Added `afdev_bio_default_bag_guard.py`: read-only fail-closed verification of the **currently loaded, actual engine UFunction**, including unique conditional token sequence, `iCurBagID` IntProperty references, `DesiredBagIndex`, `BagCharData.DefaultBagIndex`, owning script body and branch target. Never fabricate a bag ID, overwrite the PRI or patch original UFunction code.
- Updated `afdev_bio_inventory_activation.py`: accept **only `bag=-1`** if the exact original default-bag branch passes runtime verification. Other invalid bag values (e.g. `-2`) and unverified original bytecode still block **without any native ProcessEvent call**. Record `original_bag_id`, `original_bag_after`, and native InventoryChain versus actual `Pawn.Weapon`.
- Updated DS logs with `native_bag=old->new` and `weapon_native_observed`. No extra spawn, respawn, kill suppression, UIN spoof, direct field writes or class-pointer changes.

**Offline verification completed:** original AFDEV Windows dump verified `TGPVPGame.AddInventoryFor` signature and the exact -1 default-bag branch. The guarded one-shot runner produced a verified outcome on mock authoritative Pawn state; rejected -2 with zero native calls; rejected unverified branch with zero calls. Both changed Python files passed syntax parsing.

**NEXT ACTUAL TEST** (substantively different from the previous blocked run): pull `feature/intelligent-match-bots`, enable `AF_BIO_BOT_COUNT=1`, `AF_BIO_NATIVE_PAWN_PROBE=1`, and `AF_BIO_NATIVE_INVENTORY_PROBE=1`; leave `AF_BIO_BOT_RESTART` unset. One isolated Mutation / Horror City match only. Upload new `BIO_NATIVE_*.json`, `BIO_LIFECYCLE_*.json`, plus AFDEV plaintext if available. Check whether the original PVP inventory call sets `iCurBagID=-1 → 0..4` and creates InventoryChain/Weapon before Bio's infection/death transition. Stop if AFDEV crashes, do not retry automatically. **The generic TGTeamBot versus TGBioPlayerController death/infection incompatibility persists and is a separate next engineering blocker.**

## Fourteenth milestone — weapon fixed; generic bot death/logout is native Bio lifecycle incompatibility (2026-10-21)

**New actual user files:** `BIO_NATIVE_room-1-slot-0_PID7920_20261021-141725-019586.json`, `BIO_LIFECYCLE_room-1-slot-0_PID7920_20261021-141725-767759.json`, `LaunchPlaintext(20261021-141646).log`.

**Verified native inventory improvement (not a proposed fix):** one original `TGPVPGame.AddInventoryFor` call succeeded with the genuine default-bag branch, changing `iCurBagID` from **-1 to 0**, spawning an actual `TGWeap_AR15_Content` (the same valid UObject in `InventoryManager.InventoryChain` and `Pawn.Weapon`), alongside the original USP, HeartSeeker, and grenade weapons. The previous unarmed/Pawn.Weapon-null bug is fixed on the native server. The UI did not yet separately verify all combat and weapon replication.

**Persistent death/leave bug confirmed beyond doubt:** stock `TGTeamBot` and its `TGBioPlayerPawn_Content` remain in-world at health **100** and with AR15 for 10.75s of captured time. After round infection transition at approximately **18:17:37.320**, `DmgType_Suicided` is logged twice, `TGBioMatch.Killed` calls `DirectEndRound` (KilledTeamLeftCount=0), `TGBioMatch.Teams` indexes `-1/2` and `2/2` (both invalid), `TGBioMatch.TurnToZombie` and `TGBioPlayerPawn.PlayDying` access missing `PC`, and the original game logs out the bot with account/UIN=0. The other real human successfully converts to `TGBioTerminator_Content` and receives `TGBioWeap_TerminatorClaw_Content`, proving mode-specific conversion works for proper players.

**Additional suspicious touch before death:** at **18:17:36.718** the authoritative server reports a contact targeting `TGBioPlayerPawn_Content_1`, `FinalDamage=243.0000`; during `TGPawn.TakeDamage` a `Controller` reference is null. This occurs <1s before the suicide/logout cascade and exceeds the bot's measured 100 HP. The log does NOT prove whether that touch is the precise source of the `DmgType_Suicided` notification or another infection/round script killed it at transition; preserve that causal distinction.

**Lifecycle states:** controller `0x20883800` vanishes and `NumBots` becomes 0 at the **12.375s** capture; original Pawn `0x24D71400` is still present at HP0, loses Controller by **14.0s**, and disappears from Actor array by **18.86s**. Thus the old screenshot with a moving-looking leftover character is a temporary dead corpse without a valid Bio controller, not a bot that has rejoined.

**Root architectural conflict:** `TGTeamBot -> TGBot -> UTBot -> UDKBot -> AIController`, whereas the real player's `TGBioPlayerController -> ... -> PlayerController`. UnrealScript is single inheritance: a generic bot cannot pass the original mode's `TGBioPlayerController` dynamic casts just by setting TeamIndex, its bag or Pawn. Previously suggested repeated AddBots/RestartPlayer/respawn, fabricated UIN, direct UObject.Class writes, manually spoofed Bio team assignment, instant corpse deletion or suppressing death are incorrect and must not be used.

**Safe migration groundwork pushed (NO new actors or ProcessEvent):**
- New `tools/server_spawner/afdev_bio_controller_compat.py` recovers the real GameInfo `PlayerControllerClass` via the reflected original `GameInfo.PlayerControllerClass` **ClassProperty** and checks its actual inheritance. It strictly preflights base `GameInfo.SpawnPlayerController(SpawnLocation: vector [12B], SpawnRotation: rotator [12B]) -> PlayerController [4B]`, parameter buffer **28B**, original script length 53, flags `0x00020002`. It does NOT call that function, nor `Login/PostLogin`/PRI methods: those require a legitimate player session lifecycle.
- The existing automatic persistent `BIO_NATIVE_*.json` read-only capture now records `original_controller_compatibility`, including the actual configured player-controller class, inheritance, and a verified original-game creation ABI. A typed failure is recorded without aborting other diagnostics.
- `afdev_bio_script_probe.py` also captures the exact original `SpawnPlayerController`, `PostLogin` and `BotLogin` script methods for future lifecycle reconstruction.
- **Offline proof:** read-only original 584-MiB AFDEV Win dump reports PVE GameInfo.PlayerControllerClass=`TGSVPlayerController`, offset `0x29c`, genuine PlayerController ancestry and exact **28B** `GameInfo.SpawnPlayerController` original ABI. Expanded original-script inventory captures 37 functions, includes `GameInfo.SpawnPlayerController` and three original `PostLogin` methods. All three modified Python modules pass syntax validation. The exact mode-516 runtime `TGBioPlayerController` default-class property is not yet captured because original full dump is from PVE, not Bio.

**Outstanding implementation (not complete):** A legitimate native `TGBioPlayerController` player/session/PRI path that Bio's `TurnToZombie`, `Killed`, `PlayDying`, `RestartPlayer`, `Logout` and real online membership can accept, controlled by the Python advanced tactical AI rather than a stock `AIController`. Just invoking `GameInfo.SpawnPlayerController` would create an uninitialized actor, not a playable bot; do not do so before original Login/PostLogin and player-session semantics are understood. No need to rerun the unchanged generic bot test; it is confirmed to die and leave even after equipment initialization. Next genuinely useful live test must involve a substantively different controller/lifecycle implementation, not another bag/respawn/AI attempt.

## Fifteenth milestone — separate original Bio PlayerController actor probe (2026-10-21, small-step continuation)

**Why the old path is retired for this experiment:** Stock `AddBots(1)` creates a genuine `TGTeamBot` inheriting from `AIController`, which cannot pass the original `TGBioMatch` methods' `TGBioPlayerController` casts. The existing base-Pawn fallback and verified AR15 inventory *work*, but at Bio infection transition the controller receives lethal damage/suicide, produces duplicate kills, breaks `TurnToZombie/PlayDying`, logs out and leaves a briefly visible dead Pawn. **Do not fix by repeated respawn or a fabricated UIN.**

**New isolated alternative (no stock `AddBots` or forced Pawn):**

1. `afdev_bio_native_census.py` now enumerates actual original `TGBioPlayerController` instances independently of bot AIControllers. For each, it records controller class ancestry, real `Controller.Pawn`, whether `PlayerReplicationInfo` exists, whether the original `Player` UPlayer/session object is present, native team state, and deletion/lifespan flags. It never copies an account UIN and never writes game memory.
2. `afdev_bio_player_controller_probe.py` is a strict one-shot stage. It requires Bio mode **516**, authoritative `TGBioMatch`, **one** authentic Bio human controller already possessing a Pawn and having a genuine PRI/session, `GameInfo.NumPlayers=1`, `NumBots=0`, no AI bot controllers, a real `TGBioPlayerStart`, and original `GameInfo.PlayerControllerClass == TGBioPlayerController`. It verifies the original reflected `GameInfo.SpawnPlayerController(SpawnLocation, SpawnRotation) -> PlayerController` UFunction (**28 bytes**, 53 script bytes, flags `0x00020002`) before calling it **once**. Its location/rotation are read from the original native PlayerStart Actor; no invented coordinates.
3. Exact original Windows AFDEV dump revealed **`Actor.Location` is `StructProperty(VectorNoCompress)`, 12 bytes at +0x54**, whereas Actor.Rotation is `StructProperty(Rotator)`, 12 bytes at +0x60. Initial preflight mistakenly allowed only `Vector`; commit fixed it to accept the proven original `VectorNoCompress` without loosening sizes or bypassing class reflection.
4. In the loader, `AF_BIO_PLAYER_CONTROLLER_PROBE=1` selects the **alternative path INSTEAD OF** stock `run_native_probe/AddBots`, while `AF_BIO_BOT_COUNT=1` still enforces the original map/mode room gate. Previous `AF_BIO_NATIVE_PAWN_PROBE`, `AF_BIO_NATIVE_INVENTORY_PROBE`, or `AF_BIO_BOT_RESTART` enabled at the same time are rejected **before launching AFDEV**. After the real player joins, wait up to 20 seconds for its authoritative Bio controller/PRI/session/Pawn, then create exactly one additional **sessionless** original Bio PlayerController actor. Never invoke fake `Login`, `PostLogin`, create PRI, attach a Pawn, fake Team/Account/UIN, or claim this makes a playable bot.
5. The ordinary persistent `BIO_NATIVE_*.json` includes `original_controller_compatibility`, the controller-only stage checkpoints and read-only native census. `BIO_LIFECYCLE_*.json` separately tracks native Bio player-controller appearance/disappearance, PRI/session/Team/Pawn changes, in addition to the old TGTeamBot time series.

**Offline validation:** Changed loader, census, controller probe and timeline modules all parsed under Python 3. Original AFDEV Win64-hosted x86 full dump still passes the entire native actor census. Original Unreal reflection confirms `Actor.Location: VectorNoCompress`, `Rotation: Rotator`. The isolated controller state-machine mock passed: one exact **28-byte** call after genuine human state; no fake PRI/session/Pawn and no confirmed playable bot; no human or wrong mode yields **zero** calls. The inherited `SpawnPlayerController` ABI had separately passed original-dump reflection in prior milestone. **Live Bio controller spawning NOT yet verified**; game-generated side effects on a new uninitialized controller are unknown.

**NEXT NECESSARY ISOLATED LIVE TEST, not a visible-bot test:**

```powershell
cd "D:\\AssaultFirePH - Copy\\af-emulator-main Original"
git switch feature/intelligent-match-bots
git pull --ff-only origin feature/intelligent-match-bots
$env:AF_BIO_BOT_COUNT = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PROBE = "1"
Remove-Item Env:AF_BIO_NATIVE_PAWN_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_NATIVE_INVENTORY_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
py -3.12 .\\server\\assaultfire_server_v143b.py --server-only
```

Enter **one isolated Mutation / Horror City** match as a real human. This experiment intentionally **does not spawn a second playable character**. Wait up to 20 seconds after ready, and inspect `[AFDEV-BIO-BOT] Bio controller-only stage: <status>`, `runtime/bio-bot-captures/BIO_NATIVE_*.json` and `BIO_LIFECYCLE_*.json`. If AFDEV crashes or an uninitialized actor causes unexpected gameplay, stop and do not retry. Key outcomes: `blocked_missing_authentic_bio_human_controller` indicates our session/PRI match gate; `blocked_not_verified_bio_controller_class` indicates native GameInfo config mismatch; `original_spawn_returned_null_controller` indicates failure to create an original actor; `original_bio_controller_created_sessionless` means **actor only** and needs further genuine player lifecycle investigation. None indicate advanced Python AI is controlling a playable Bio bot.

**Next implementation after live result:** inspect exact original `TGBioPlayerController` creation side effects and authenticated server-side Player/PRI binding; recover a mode-correct, distinct AI-controlled player lifecycle without forged sessions, rather than trying to coerce `TGTeamBot` through incompatible Bio death/infection code. Existing AR15/weapon initialization should only be reused after a legitimate Bio Pawn exists.

## Sixteenth live run / new opt-in native Bio Pawn stage (2026-10-21, 19:01–19:05)

**User files:** `BIO_NATIVE_room-1-slot-0_PID13056_20261021-150212-803445.json`, `BIO_LIFECYCLE_room-1-slot-0_PID13056_20261021-150213-495441.json`, `LaunchPlaintext(20261021-150358).log`. User observed a joined-looking second Bio player/controller but no character, including after another round.

**Actual native findings:**
- Original `GameInfo.SpawnPlayerController` was successfully called **once**, returning a genuine `TGBioPlayerController=0x2500D800` in mode 516 and a genuine **automatically created PRI**. Its `Controller.Pawn` stays NULL, `Player`/UPlayer session stays NULL, `PRI.Team` stays NULL, `iCurBagID=-1`, and `GameInfo.NumPlayers=1` and `NumBots=0`. In contrast the real human Bio PC at `0x23741800` has a real session, proper team 0 before infection, bag 0, genuine Pawn and equipped weapon.
- The earlier first-stage code erroneously reported `unexpected_native_controller_side_effect` merely because the engine created an original PRI automatically. **Fixed**: `original_bio_controller_created_with_pri_sessionless` now properly recognizes original engine automatic PRI creation, while requiring the session, Pawn and player count to remain unchanged.
- The dedicated-server plaintext repeats **165 times** `TGBioPlayerController_1: Server want to RestartPlayer, but Client is not loading complete.` including after infection/round transitions. The original scripted `TGGame.RestartPlayer` / `TGTeamGame.RestartPlayer` explicitly refer to `TGPlayerController.bWaitingLoadingProcessComplete`. With no genuine network UPlayer, the server cannot receive a client load-complete handshake. **Waiting for another round therefore will never initialize a Pawn via the normal network-client restart path.** These are sessionless engine actors, not legitimate connected players.
- New read-only native census reports `waiting_for_client_load_complete` and whether the corresponding original `BoolProperty` was actually reflected; lifecycle recorder tracks that state, Bio controller real-PRI/session transitions, and any later Pawn, its health/weapon, and destruction even after its controller is removed.

**New EXPERIMENTAL second-stage implementation, independently enabled only when the original controller probe is enabled:**
- New `tools/server_spawner/afdev_bio_player_pawn_probe.py`: from the separately verified original sessionless `TGBioPlayerController` + auto-PRI, require a real human PC still present, Bio mode 516, `NumPlayers=1`, `NumBots=0`, no legacy `TGTeamBot`, original loading flag reflected, and an actual `TGBioPlayerStart`. Invoke original *base* `GameInfo.SpawnDefaultPawnFor(NewPlayer, StartSpot)` **once** (12-byte ABI, 286 original script bytes, `0x00820002` flags), not Bio's loaded-client-dependent RestartPlayer. Verify its return is a true `TGBioPlayerPawn_Content` in the authoritative actor array. If unpossessed, invoke original **`TGPlayerController.Possess(inPawn, bVehicleTransition=false)`** **once**, checked against the exact 8-byte original UFunction parameters, 51 script bytes and flags `0x00020802`. Read back both `Controller.Pawn` and `Pawn.Controller`. No UPlayer/session allocation, invented UIN, fake credentials, copying an existing human session, forged `bWaitingLoadingProcessComplete` or direct UObject writes.
- The existing loader only executes this second stage with `AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE=1` **and** `AF_BIO_PLAYER_CONTROLLER_PROBE=1`, and forbids mixing with the old `AF_BIO_NATIVE_PAWN_PROBE`, `AF_BIO_NATIVE_INVENTORY_PROBE`, or `AF_BIO_BOT_RESTART`. The stage checkpoint is `bot_probe.bio_pc_pawn_activation`, and server console now prints `bio_pc_pawn_activation` plus `bio_pc_pawn_possessed`.
- Original AFDEV full process dump independently identified `TGPlayerController.Possess` UFunction, 8-byte `inPawn`/bool args, 51-byte script, flags `0x00020802`; original base GameInfo.SpawnDefaultPawnFor UFunction with 12-byte arguments had already been verified and successfully called against the earlier stock TGTeamBot. Changed Python sources passed AST parsing. Mock native actor/state machine passed one real-body invocation of each handler, null-spawn no possession, and unverified first-stage zero-call guards.

**NEXT NECESSARY LIVE TEST — substantively different from the last no-Pawn round wait:**
```powershell
cd "D:\\AssaultFirePH - Copy\\af-emulator-main Original"
git switch feature/intelligent-match-bots
git pull --ff-only origin feature/intelligent-match-bots
$env:AF_BIO_BOT_COUNT = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PROBE = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE = "1"
Remove-Item Env:AF_BIO_NATIVE_PAWN_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_NATIVE_INVENTORY_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
py -3.12 .\\server\\assaultfire_server_v143b.py --server-only
```
Enter **one isolated Mutation/Horror City match** only. This test **may crash AFDEV or create an uninitialized Pawn**; stop if it crashes and do not retry. The player-like controller still has no real UPlayer session or team. Observe the **first 5–10 seconds after the Bio controller/Pawn stage**, ideally before the infection transition, then collect latest `BIO_NATIVE_*.json`, `BIO_LIFECYCLE_*.json`, and original AFDEV plaintext log. Check for `bio_pc_pawn_activation=bio_pc_pawn_possession_observed_sessionless`. This would prove an original Bio PlayerController can possess an actual Pawn, NOT a functional player, network member, infection-safe character, or advanced AI bot. If null/not possessed, stop and analyze the original function outcome; no automatic repeat or respawn.

**Remaining blockers:** Original `TGBioMatch` team assignment, infection/mutation, legitimate virtual-controller lifecycle without an authenticated network UPlayer, real Pawn inventory initialization, and Python advanced tactical AI actuator. The existing generic TGTeamBot's suicide/logout behavior is not fixed. Do not present successful native Pawn possession as a playable bot until actual retail/client evidence proves it.

## Seventeenth milestone — prevent Pawn probe from operating after real-player lifecycle changes (2026-10-21)

**Development only; no new live AFDEV result.** The opt-in `afdev_bio_player_pawn_probe.py` now fails closed if its prerequisite real human Bio PlayerController disappears or loses its authentic UPlayer session/PRI/Pawn between first-stage controller creation and the second-stage Pawn experiment. The human must retain its exact native controller **and Pawn identities** from the original first-stage post-census, so a replacement controller or round-transition Pawn cannot accidentally satisfy a simple `NumPlayers==1` check.

After the single original `SpawnDefaultPawnFor` call, the stage **rechecks the same human's Pawn and session, both GameInfo player/bot counters, and the experimental Bio controller's sessionless/PRI identity**. After original Possess UFunction reflection it takes another fresh authoritative census **immediately before dispatching `TGPlayerController.Possess`**, requiring the human session/Pawn to remain intact, the target controller to remain sessionless/unpossessed and the newly spawned Pawn to remain unowned. A Bio round infection, logout, or otherwise changed authoritative state now reports `blocked_authentic_human_no_longer_ready` (before spawn) or `blocked_authority_changed_after_pawn_spawn` / `blocked_authority_changed_before_possess` (before possession); it does **not** continue into native possession. A final read-only check requires these invariants before reporting `native_pawn_possessed=true`. No network session, UIN, team, loading flag, inventory, or UObject field is forged.

**Verification:** GitHub source read-back confirmed all three new fail-closed guard statuses and original function call sites. Small offline guard-condition/syntax checks were completed, but the full source has not been executed against a live game process. There is **no live result** and no claim that the Pawn experiment succeeds. The Windows Desktop Commander connection was offline during this continuation. Do not infer live functionality from offline checks. Stable `main` remains unchanged.

**Next necessary run:** one isolated Mutation/Horror City test with `AF_BIO_BOT_COUNT=1`, `AF_BIO_PLAYER_CONTROLLER_PROBE=1`, and `AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE=1`, and the older `AF_BIO_NATIVE_PAWN_PROBE`, `AF_BIO_NATIVE_INVENTORY_PROBE`, `AF_BIO_BOT_RESTART` unset. Collect the new `BIO_NATIVE_*.json`, `BIO_LIFECYCLE_*.json`, and AFDEV plaintext log. Any status beginning with `blocked_` is diagnostic; do not retry or bypass the original gate. A sessionless Pawn observed is still **not** a verified network player, infection-capable bot, or connected Python AI.

## Eighteenth milestone — original Bio Pawn, zombie conversion, and next-round restart evidence (2026-10-21, 19:40 local)

**Authoritative new user run only:** PID **12848**, `BIO_LIFECYCLE_room-1-slot-0_PID12848_20261021-154027-506679.json` and `LaunchPlaintext(20261021-153958).log`. The older PID **13056** timeline was explicitly excluded from the new diagnosis.

**Native progression proven:**
- The original `TGBioPlayerController` **0x24F2F000** possessed human `TGBioPlayerPawn_Content` Pawn **0x24CC8C00**, health 100. `GameInfo.NumPlayers=1`, `NumBots=0`: this is still an **unconnected synthetic original controller**, not a registered network participant.
- The human Pawn had a genuine `TGBioPlayerInventoryManager` but `InventoryChain=NULL`, `Pawn.Weapon=NULL` in all initial eight passive samples. The original `TGBioPlayerReplicationInfo` had **Team=NULL**, `bWaitingLoadingProcessComplete=true`, and `Controller.Player/UPlayer=NULL`.
- At ~14.64 seconds the attacked human Pawn reached **health=-1900** and its original Bio controller remained present. By ~16.45 seconds, original Bio infection/death code produced a new `TGBioHulkZombie_Content` Pawn **0x25138C00**, **health 4000**, possessed by the SAME controller; its original `TGBioZombieInventoryManager` contained a live `TGBioWeap_HulkZombieClaw_Content` in both `InventoryChain` and `Pawn.Weapon`, and PRI.Team index became **1**. The attack in the AFDEV log named `TGBioDmgType_TerminatorClaw`; this establishes native mode conversion, not AI control.
- The original game logged `TGBioMatch.Killed: DirectEndRound` and `Accessed None 'Team'` during the human death. The temporarily missing initial Team is not harmless: round accounting can be incorrect even when infection creates a zombie successfully.
- At ~21.921 seconds the original round reset removed the zombie Pawn, reverted its PRI.Team to index **0** and left the Bio controller alive but **Pawn=NULL**, for the remainder of the captured next round. `TGBioPlayerController_1: Server want to RestartPlayer, but Client is not loading complete` reappears during `TGRoundMatch.ResetRoundLevel`, whereas the genuine authenticated human respawns successfully. No amount of waiting for the client handshake is possible with `UPlayer=NULL`.
- The `19:40:59` controller logout concerns the genuine human **10001**, not evidence that our sessionless Bio controller was kicked. `GameInfo.NumPlayers` remained **1**, and the original unconnected controller remained visible in census. At the final sample, GameInfo count read failed because the process was closing; do not interpret that single unreadable counter as a new bot.

**New safe diagnostics pushed on `feature/intelligent-match-bots` (do not mistake them for fixes):**
- Expanded original read-only census for **Bio PlayerControllers** to expose reflected PRI equipment **count/status** and PRI class ancestry. No account identifiers or item IDs are copied.
- Expanded bounded `BIO_LIFECYCLE_*.json` snapshots/events with Bio PC Team status, original bag ID and equipped-item count, to identify whether the weapon failure is lack of profile/loadout or an inventory function being skipped.
- Captured original sessionless `TGBioPlayerController` UFunction bytecode and valid symbol references in persistent `BIO_NATIVE_*.json`, alongside the established GameInfo scripts. No UnrealScript is executed by that evidence collector.
- Enhanced one-shot Bio PC/Pawn probe checkpoint with its observed weapon, inventory, team, loadout, waiting flag and session status, while keeping `native_bio_player_initialized=false` even if a Pawn exists.
- **No speculative `AddInventoryFor`, `RestartPlayer`, team override, fake UPlayer/session, client-load flag write, guessed weapon actor, or automatic round-respawn call** has been added. The pre-existing generic TGTeamBot inventory approach cannot be blindly reused when this Bio controller's real Team and loadout are absent.

**Verification status:** Source changes were pushed and read back through GitHub, with bounded original code paths inspected; new remote/runtime behavior has **not** been tested. Next engineering step is to inspect the newly saved original controller scripts and the original read-only Bio PRI loadout evidence from the next run before implementing a verified server-only team/loadout initializer and original round transition. The next gameplay test is **not** justified solely to confirm this diagnosis; run only after a materially new, ABI-verified native initialization approach is ready. Python Advanced AI remains offline and does not control the matched Pawn.

## Nineteenth milestone — opt-in server-side Bio round reset recovery (2026-10-21)

**Prior live evidence only:** PID 12848, no new Windows live run yet. The original Bio PlayerController 0x24F2F000 possessed a human Pawn without weapons, was infected into a real 4000 HP Hulk zombie with real Hulk claw, and became Pawn-less at the following original TGRoundMatch.ResetRoundLevel. Its Player/UPlayer remains absent and original bWaitingLoadingProcessComplete stays true.

**New implementation:** `tools/server_spawner/afdev_bio_pc_round_respawn.py`, invoked by the existing AFDEV loader only if all four explicit opt-in settings are provided: `AF_BIO_BOT_COUNT=1`; `AF_BIO_PLAYER_CONTROLLER_PROBE=1`; `AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE=1`; `AF_BIO_PC_ROUND_RESPAWN_PROBE=1`. Older `AF_BIO_NATIVE_PAWN_PROBE`, `AF_BIO_NATIVE_INVENTORY_PROBE` and `AF_BIO_BOT_RESTART` must remain unset.

The state machine requires (1) a previously verified original sessionless Bio controller/Pawn, (2) authoritative infection into `TGBioHulkZombie_Content` with the same controller and original Team 1, (3) natural engine round reset to Team 0 with Pawn NULL, (4) **two stable read-only observations** of the reset and genuine authenticated human still possessing a fresh original human Pawn with Team 0, (5) GameInfo.NumPlayers=1 / NumBots=0, and (6) a real `TGBioPlayerStart`. It makes **at most one** original `GameInfo.SpawnDefaultPawnFor(NewPlayer, StartSpot)` call using exact original 12-byte ABI, 286-byte script, flags 0x00820002. If needed and ownership remains unclaimed, it makes one original `TGPlayerController.Possess(inPawn, false)` with exact 8-byte ABI, 51-byte script, flags 0x00020802. All actor ownership is rechecked. Any altered session, team, human Pawn, mismatched actor or count fails closed. No fake UPlayer, team, inventory, UIN, loading-complete flag, forced restart loop, class modification, or repeated spawn.

**Verification:** GitHub branch source was pushed and read back. The Linux NiZhanTest MCP inspected original historical AFDEV Windows dump `/home/nzbuild/tgameafdevdump/TGame_AFDEV.DMP`. Python 3.12 syntax checks passed for updated AFDevLoader, native census and round-respawn module; minimal offline state-machine mock verified exactly one attempt after infection and stable reset. No live AFDEV test has yet validated the new round recovery, and no advanced Python AI currently controls this new PC.

**Additional original inventory ABI findings from the read-only dump:**
- `TGPVPGame.AddInventoryFor(PlayerPawn)`: 4B parameters, 1771B original script. It references original PVP PRI CharInfo, bag selection, and inventory list; never invoke it on a sessionless controller without a valid reflected loadout.
- `TGGame.AddDefaultInventoryEx(PlayerPawn, Count)`: 8B parameters, 763B script, flags 0x00024002. Original bytecode references GameInfo.DefaultInventory and InventoryManager class creation. Historical dump does not tell whether a live Bio 516 TGBioMatch actually configures defaults.
- `GameInfo.AddDefaultInventory(P)`: 4B parameters, 126B script, flags 0x00020802. Function existence is not proof of actual inventory.
- Added bounded read-only `gameinfo_default_inventory` count and original Inventory subclass names to native census, alongside prior Bio controller PRI equipment count. No weapon-creation code has been enabled for sessionless Bio PC.

**NEXT ISOLATED LIVE TEST:**

```powershell
cd "D:\AssaultFirePH - Copy\af-emulator-main Original"
git switch feature/intelligent-match-bots
git pull --ff-only origin feature/intelligent-match-bots
$env:AF_BIO_BOT_COUNT = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PROBE = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE = "1"
$env:AF_BIO_PC_ROUND_RESPAWN_PROBE = "1"
Remove-Item Env:AF_BIO_NATIVE_PAWN_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_NATIVE_INVENTORY_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
py -3.12 .\server\assaultfire_server_v143b.py --server-only
```

Enter one Mutation/Horror City match, infect the experimental human, and observe the next round. Stop after any crash or unexpected native effect; do not auto-retry. Collect the latest `BIO_NATIVE_*.json`, `BIO_LIFECYCLE_*.json`, and AFDEV plaintext. Watch `bio_pc_round_respawn.status` and `[AFDEV-BIO-BOT] One-shot round recovery:`. This is a new experiment, not a proven respawn fix. Human inventory and round-compatible Python AI remain unimplemented; do not interpret Pawn possession as a functional bot.

## Twentieth milestone — PID 3200 live login comparison; faster round recovery and server-owned weapon experiment (2026-10-21)

**Use ONLY most recent live attempt:** PID 3200, files `LaunchPlaintext(20261021-162224).log`, `BIO_NATIVE_room-1-slot-0_PID3200_20261021-162209-210696.json`, `BIO_LIFECYCLE_room-1-slot-0_PID3200_20261021-162209-990424.json`. The plaintext file concatenates **three separate runs** starting 19:29:11, 19:40:04 and 20:21:46; previous first two sections were discarded when diagnosing PID 3200.

### Real-player sequence proven by last log segment

- At **20:22:02.626** the server runs `TGGame::Login` for the real network client, creates `TGBioPlayerController_0`, and runs `TGGame::PostLogin`. The original game then receives two equipment sync-array segments. Real human PRI has **24 equipped/avatar entries**, team **UTTeamInfo_0**, bag **0**, and **UPlayer session present**.
- At **20:22:04.376** real network client reports `NotifyClientLoadingProcessComplete`, immediately followed by `ChoosePlayerStart`, `TGBioMatch.RestartPlayer` and native `TGBioPlayerPawn_Content` spawn. During **20:22:04.399–04.435** the original inventory system creates `TGWeap_QBS09_Content`, `TGWeap_CompoundBow_Content`, and `TGWeap_WJQworker_Content`.
- At **20:22:36.302** the next round `TGRoundMatch.ResetRoundLevel` calls `RestartPlayer` for BOTH controllers. Genuine human gets `ChoosePlayerStart` and a new original Pawn by **20:22:36.303**, with all 3 original weapons created by **20:22:36.335**. Experimental `TGBioPlayerController_1` is still rejected by `Server want to RestartPlayer, but Client is not loading complete`.
- PID 3200 lifecycle independently shows experimental PC **0x2578F000**, initial Pawn **0x255A8C00**, 100 HP and original inventory manager **without Weapon/InventoryChain**. Its PRI had **zero equipment items**, **bag -1**, **Team NULL**, **no UPlayer**, and waiting-loading-complete=true; none of the 24 real user equipment entries were present. After infection it became original 4000 HP Hulk zombie with native Hulk claw and Team 1. At round reset ~27.2 seconds it became Pawn NULL / Team 0 / bag 0. At ~34.1 seconds it possessed next-round human Pawn **0x259F8C00**, still **no weapon**. AFDEV plaintext confirms `TGBioPlayerPawn_Content_3` spawned at **20:22:41.245**, and its original `NotifyTeamChanged` initialization occurred at **20:22:42.495**. This is ~6 seconds slower than original login/player respawn.
- **Root cause:** the implementation previously bypassed legitimate `Login`/`PostLogin`/`NotifyClientLoadingProcessComplete` and had no original team or equipment synced into bot PRI. It is NOT a registered network player (`NumPlayers=1`, `NumBots=0`). Do not pretend direct `SpawnPlayerController` recreates a network login or clone a real UPlayer/UIN.

### Original AFDEV dump function evidence

The NiZhanTest read-only Win32 minidump UFunction/property scan confirmed exact original signatures:
- `TGGame.BotLogin(BotUin: string, BotName: string, TeamIndex: int)` has 28-byte parameters and 156-byte script, but this is part of the generic stock bot path; that path produces incompatible `TGTeamBot`, not a Bio `TGBioPlayerController`. **Do not call blindly.**
- `TGTeamGame.SetTeam(Other: Object, NewTeam: Object, bNewTeam: bool)` has 12-byte parameters, 563-byte script, flags `0x00020002`. Enables server-side assignment to an EXISTING native `UTTeamInfo_0` actor, independent of account sessions.
- `InventoryManager.CreateInventory(NewInventoryItemClass: Class, bDoNotActivate: bool, ReturnValue: Object)` has 12-byte parameters, 925-byte script, flags `0x00024102`.
- `TGInventoryManager.SwitchToBestWeapon(bForceADifferentWeapon: bool)` has 4-byte parameters, 299-byte script, flags `0x00024102`.

### Experimental branch implementation, OFF by default

**Faster round:** `afdev_bio_pc_round_respawn.py` now reuses the original `GameInfo.SpawnDefaultPawnFor` / `TGPlayerController.Possess` signatures that were exhaustively reflected and preflighted during the first spawn in the same PID. It rechecks UFunction vtable, script length, parameter count, flags and native thunk before dispatch, and **never guesses a stale function pointer**. After infection, loader polls at 0.2s rather than 1s until round reset; existing two-stable-census and original-human ownership checks remain. This may reduce but does not guarantee zero recovery latency, because safe original actor census and native ProcessEvent still take real time.

**Team:** new `afdev_bio_pc_team_setup.py`, only enabled with `AF_BIO_PC_TEAM_SETUP_PROBE=1`. Before the first Pawn, it requires a sessionless original Bio PC, genuine authenticated human, human PRI Team 0 of original `UTTeamInfo` class, an unchanged real human Pawn, no existing bot team, and `NumPlayers=1/NumBots=0`. It obtains **the original shared TeamInfo actor reference** through read-only UProperty reflection and calls original `TGTeamGame.SetTeam` ONCE; never copies UIN/client/login/player inventory or directly patches Team field. Verifies Team0 assignment and that the real player remains untouched. If team preflight fails, the loader blocks the subsequent Pawn experiment.

**Weapon:** new `afdev_bio_pc_weapon_bootstrap.py`, only enabled with `AF_BIO_PC_WEAPON_BOOTSTRAP=1` together with team and Pawn stages. It requires a real original human Pawn and already-owned original human weapon *UClass* from that Pawn's InventoryChain, plus a distinct genuine sessionless original Bio PC with Team0, an otherwise empty PRI equipment array, and a possessed human Pawn with a native `TGBioPlayerInventoryManager` but **no** Weapon/InventoryChain. Verifies source class inherits original `Weapon` and `Inventory` and is named `TGWeap_*`. It calls **original InventoryManager.CreateInventory** on the BOT'S OWN manager with a class reference (new independent inventory actor), not a copied weapon object, item ID, account record, login or session. If the new chain exists without a selected weapon, it conditionally invokes **original TGInventoryManager.SwitchToBestWeapon(false)** once with full ABI, ownership and team guards. Failures are reported; **weapons/equip remain unverified until a native live test**.

**Round-two inventory:** If the new round recovery observes a re-possessed human Pawn, loader invokes the same one-shot weapon bootstrap on that new Pawn, never a duplicate within a round. All experiments are strict opt-in.

**Persistent diagnostics:** New `runtime/bio-bot-captures/BIO_PROGRESS_<instance>_PID<id>.json` mirrors the live `bio_pc_team_setup`, `bio_pc_weapon_bootstrap`, `bio_pc_round_respawn` and `bio_pc_round_weapon_bootstrap` checkpoints. This file survives ephemeral session TEMP cleanup. Older `BIO_NATIVE_*` is only a point-in-time capture and must not be treated as final round outcome.

**Remaining unverified blockers:** weapon creation/selection might fail because the original inventory path requires other Bio match state; previous native census `gameinfo_default_inventory` reported `invalid_original_inventory_array`, now exports count/capacity for a trustworthy next diagnosis. The bot still has **no connected network session** and does not increment match player counters; it is not yet an initialized match participant, and Python tactical AI still has no Pawn actuator.

### Next one-match local test (risk: native calls can crash AFDEV)

```powershell
cd "D:\AssaultFirePH - Copy\af-emulator-main Original"
git switch feature/intelligent-match-bots
git pull --ff-only origin feature/intelligent-match-bots
$env:AF_BIO_BOT_COUNT = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PROBE = "1"
$env:AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE = "1"
$env:AF_BIO_PC_TEAM_SETUP_PROBE = "1"
$env:AF_BIO_PC_WEAPON_BOOTSTRAP = "1"
$env:AF_BIO_PC_ROUND_RESPAWN_PROBE = "1"
Remove-Item Env:AF_BIO_NATIVE_PAWN_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_NATIVE_INVENTORY_PROBE -ErrorAction SilentlyContinue
Remove-Item Env:AF_BIO_BOT_RESTART -ErrorAction SilentlyContinue
py -3.12 .\server\assaultfire_server_v143b.py --server-only
```

Enter one Mutation/Horror City match, note whether first-round bot has a weapon and whether round-two bot immediately returns armed. If the game crashes, hangs or unexpectedly affects the human session, stop; do not repeat automatically. Upload the NEW `BIO_PROGRESS_*.json`, `BIO_LIFECYCLE_*.json` and AFDEV plaintext from this same PID. If the progress file says `blocked_*` or `original_create_returned_no_bot_inventory`, diagnose the returned native state rather than bypass guards or impersonate a human session.

## Twenty-first milestone — PID 12256 original Overload/Terminator death is blocked on sessionless restart (2026-10-21)

**Authoritative newest run only:** PID **12256** with `BIO_NATIVE_room-1-slot-0_PID12256_20261021-170609-944306.json`, `BIO_PROGRESS_room-1-slot-0_PID12256.json`, `BIO_LIFECYCLE_room-1-slot-0_PID12256_20261021-170610-906799.json`, `LaunchPlaintext(20261021-170642).log`, and screenshot showing the dead `Overload` player in scoreboard. Older PID 3200 and 12848 timelines are not part of the newest runtime diagnosis.

### Verified, now working

`BIO_PROGRESS` reports native `TGTeamGame.SetTeam` successful (`original_bio_team_assigned_sessionless`); original Pawn equipped `TGWeap_QBS09_Content` by independently created inventory actor (`original_bio_weapon_equipped_unverified_client`). It also records the one-shot original human round-reset return `native_round_bio_pawn_possessed_sessionless` and successful subsequent bot-owned `TGWeap_QBS09_Content` equip in **round two**. Original human's UPlayer/PRI and loadout remain unchanged. The sessionless bot still has `PRI.equipment_count=0` and original `bWaitingLoadingProcessComplete=true`; having its own native weapon is NOT proof of network playability or tactical firing.

### NEW failure: mutant death, not round-two human respawn

At 21:07:20.771 the game itself spawns `TGBioTerminator_Content_1`, correctly assigns original `TGBioWeap_TerminatorClaw_Content`, and possesses it with `TGBioPlayerController_1`. At **21:07:24.128** the real player kills this Terminator with `TGDmgType_QBS09HeadShot`. Original `TGBioMatch.Killed` emits `No DirectEndRound`, `bPermanentDeath=False` and `Player dead, and is zombie camp,not killed by melee weapon, respawn`. The original zombie death effect time is **4.5 seconds**. At **21:07:28.582**, the normal restart is rejected with `Server want to RestartPlayer, but Client is not loading complete`, then the original Terminator Pawn is destroyed. Latest lifecycle confirms the same sessionless Bio controller **0x2503F000** persists with **Pawn=NULL** and **Team=1** after ~90.4 seconds; no zombie replacement appears. This is exactly the visible scoreboard state: dead `Overload`. The game wants to revive him in the same ongoing round, but this separate controller never received a true client loading handshake.

### New experimental one-shot zombie revival (OFF by default)

New `tools/server_spawner/afdev_bio_pc_zombie_revive.py`; loader adds `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1`. It requires a previously verified sessionless original Bio controller/human Pawn, then observes that SAME controller owning a genuine `TGBioTerminator_Content` with original mutant Team 1. It waits until the natural death-effect teardown leaves Pawn=NULL but original Team remains **1** and the only genuine human remains on Team 0, with unchanged UPlayer and Pawn. It requires **two consecutive stable observations**, `NumPlayers=1` and `NumBots=0`, then validates an original `TGBioZombieStart` actor and exact `TGBioMatch.SpawnDefaultPawnFor` UFunction ABI: **12-byte parameters, 2014 bytes of original script, flags 0x00820002**. Unlike `GameInfo.SpawnDefaultPawnFor` (which is human-biased), the original Bio override references `ZombieClass`, `ZombieType`, and PRI.Team. The one-shot call is strictly at GameThread through the same verified original `UObject.ProcessEvent` trampoline; returned actor must inherit `TGBioZombiePawn`, and it may receive exactly one validated original `TGPlayerController.Possess` (8 bytes, 51 script bytes, flags 0x00020802) only if unclaimed. Original controller and both participants are revalidated before native dispatches. Unexpected returned human actors are **never possessed**. No fake UPlayer, login, Team, client-completion flag, PRI equipment, UIN, or direct field changes. Outcomes persist to `runtime/bio-bot-captures/BIO_PROGRESS_*_PID*.json` as `bio_pc_zombie_revive`.

**Verification:** New zombie-revival module and updated loader passed Python 3.12 syntax checks on NiZhanTest; minimal offline state-machine mock verified that only a genuine observed Terminator → two stable Pawn-null mutant states can trigger ONE attempt. No new native AFDEV run proves the revival; it may fail closed or crash due to engine-specific UnrealScript behavior. Never interpret native Zombie Pawn existence alone as a working combat AI.

### Next isolated test

Reuse the preceding known environment settings from milestone 20, and add:
```powershell
$env:AF_BIO_PC_ZOMBIE_REVIVE_PROBE = "1"
```

Pull `feature/intelligent-match-bots` first. In Mutation, keep one genuine human client, let the sessionless bot become an Overload/Terminator, then kill it with a human firearm. Check whether a new original mutant Pawn appears after the game's 4.5-second death effect. Stop if AFDEV crashes or spawns unexpected actors; do not auto-retry. Capture new `BIO_PROGRESS_*.json`, matching new-PID `BIO_LIFECYCLE_*.json` and plaintext. If `original_zombie_spawn_returned_null`, `original_spawn_returned_non_zombie_actor`, or `blocked_*`, inspect original return/team/type before changing the call. Real bot targeting, shooting at mutants, navigation and tactical avoidance are still NOT implemented.

## Twenty-second milestone — PID 2184 exposed incomplete mutant revive, unsafe path disabled (2026-10-21)

**Use only PID 2184 and last session in the appended plaintext log (21:21–21:22); the same log contains an older 21:05 session.** Latest captures:
- `BIO_PROGRESS_room-1-slot-0_PID2184.json`
- `BIO_LIFECYCLE_room-1-slot-0_PID2184_20261021-172159-134094.json`
- `BIO_NATIVE_room-1-slot-0_PID2184_20261021-172158-342245.json`
- `LaunchPlaintext(20261021-172203).log`, screenshot showing an odd far-away Overload marker

**What really succeeded:** Original Team0 and the separate bot-owned human QBS09 remain good. Human round-two restart and re-equip confirmed. When the same controller became `TGBioTerminator_Content_1`, the normal Bio conversion gave **2016 HP** and original `TGBioWeap_TerminatorClaw_Content_1`. At **21:22:40.229** the genuine human shot and killed it, and the original Bio match scheduled a 4.5-second zombie death effect.

**What did NOT succeed:** At **21:22:44.575** experimental `TGBioMatch.SpawnDefaultPawnFor` selected `ZombieType_Terminator` and spawned `TGBioTerminator_Content_2`, then experimental `TGPlayerController.Possess` attached the sessionless controller. Latest `BIO_PROGRESS` claimed `original_mutant_revived_sessionless` but explicitly reported `zombie_weapon_class:null` and `zombie_weapon_observed:false`. The real read-only lifecycle at **48.984s** shows the resulting `TGBioTerminator_Content` has **only 100 HP**, not 2016, and no native weapon/inventory chain. It remains 100 HP through the end of sampling. This is a partly constructed original zombie, **not a successfully revived Overload**. The screenshot is consistent with a strange spawn/marker, but prior snapshots do not contain actual coordinates, so the exact location mismatch has NOT been independently established. The code had arbitrarily selected the first enumerated `TGBioZombieStart` rather than letting original round-aware `ChoosePlayerStart` decide.

**Root cause:** Original `TGGame.RestartPlayer` rejects the sessionless controller because `bWaitingLoadingProcessComplete=true` and `UPlayer=NULL`; direct `TGBioMatch.SpawnDefaultPawnFor` + `TGPlayerController.Possess` bypasses essential original zombie initialization (mutant HP, level, inventory and possibly placement). Do not patch client loading, fake a UPlayer, copy a human player or call incomplete zombie spawn repeatedly.

**Safety fix committed to `feature/intelligent-match-bots`:** The existing `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1` now does **read-only transition monitoring**. After observing genuine Terminator death with the mutant Team still 1 and two stable Pawn-null samples, it reports `blocked_partial_zombie_spawn_requires_original_restart` under persistent `bio_pc_zombie_revive`; **zero** `TGBioMatch.SpawnDefaultPawnFor` or `Possess` calls are issued. Its report also captures actual original Terminator HP, weapon class, inventory-chain class and (when available) location before death. Read-only native census now includes properly reflected `Actor.Location` for bounded `pawn_examples` and `player_start_examples` to diagnose the apparent out-of-place marker/starting point in a new capture. No client state, session, login, TeamInfo, inventory or Pawn memory is modified.

**Validation:** Original zombie-probe module and updated native census passed Python 3.12 syntax checks on NiZhanTest. The small standalone transition mock verified genuine Terminator → two natural Pawn-null samples → fail closed with **zero native calls**, preserving original HP and claw evidence. No fresh Windows gameplay run of this safety change yet.

**Next engineering target:** Reconstruct/verify the COMPLETE original `TGBioMatch.RestartPlayer` / `TGGame.RestartPlayer` and `TurnToZombie` responsibilities from original UnrealScript (including `CurZombieInfo`, `ZombieBaseInfo`, authoritative Bio weapon-giving function and `ChoosePlayerStart`). Build a server-only bot restart routine using those original mechanisms, not an uninitialized Pawn. Only then re-enable any mutant spawn. In the meantime the bot may remain dead as mutant (old behavior), but the experiment no longer introduces a misleading 100-HP clawless Overload. The human combat AI/targeting/shooting system is still not installed.

## Twenty-third milestone — initial Bio bot spawn synchronization during real client login (2026-10-21)

**User-reported bug:** bot's human Pawn appears *later* than the real player's human Pawn, even though they should start the same match together. From newest usable PID 2184 AFDEV log (**last run**, not the earlier appended 21:05 run), authentic player `TGBioPlayerPawn_Content_0` was created **21:21:50.017**, but sessionless bot `TGBioPlayerPawn_Content_1` appeared **21:21:54.516**, around **4.499 seconds late**; the bot received its independent QBS09 at **21:21:57.668**. Human completed the real client load at 21:21:50.016, and previous loader staged `SpawnPlayerController`, `TGTeamGame.SetTeam`, `GameInfo.SpawnDefaultPawnFor`, `TGPlayerController.Possess`, `InventoryManager.CreateInventory` strictly sequentially **after the human was already possessed**, causing unnecessary waiting. This is a verified baseline delay, not a benchmark for the new code.

**Implementation pushed**, new explicit opt-in `AF_BIO_PC_EARLY_LOGIN_SETUP=1` (requires existing `AF_BIO_PLAYER_CONTROLLER_PROBE=1`, `AF_BIO_PLAYER_CONTROLLER_PAWN_PROBE=1`, `AF_BIO_PC_TEAM_SETUP_PROBE=1`, and normal `AF_BIO_BOT_COUNT=1` on Bio mode 516):

1. The AFDEV loader starts preparing the original sessionless Bio controller as soon as the original single **authenticated** human `TGBioPlayerController` has genuine `UPlayer` and `TGBioPlayerReplicationInfo` with original Team 0, even if its real Pawn is still NULL / client loading remains unfinished. GameInfo must still have exactly `NumPlayers=1` and `NumBots=0`; no fake human/player authority is created.
2. Stage one `run_one_bio_controller_creation(...early_login_setup=True)` accepts the genuine loading human only under that tighter UPlayer/PRI/Team/lifecycle check. Its real controller is preserved in `authenticated_human_controller` and the new `login_ahead_preparation` marker is set when the human had no Pawn during preflight.
3. `run_one_bio_pc_team_setup(...allow_loading_human=True)` calls only original `TGTeamGame.SetTeam` while the authenticated human's Pawn is optionally NULL; original TeamInfo identity, session, actor count and no Team on bot are reverified, and a changed authentic Pawn before team dispatch aborts.
4. Before bot Pawn spawning, the loader waits in **50-ms bounded polling** for that SAME human controller to own a newly created **original** `TGBioPlayerPawn_Content`, with `bWaitingLoadingProcessComplete=false`. Existing sessionless bot controller must remain stable, Pawnless and Team 0, counts remain `1/0`. If the human session changes, or a 12-second timeout occurs, no bot Pawn is spawned.
5. The original one-shot `run_one_bio_pc_pawn_probe` now allows a new authentic human Pawn after earlier `login_ahead_preparation` only if current census verifies the original actor's Pawn.Owner, human session and Team 0, *plus* completed client loading. All previous before/after native spawn and possess safety guards remain in effect. The existing opt-in bot-only native QBS09 inventory path is unchanged and remains independently owned.
6. Repeated huge, fully serialized and flushed `checkpoint` JSON messages were replaced with compact stage/status messages on stdout; the complete source/ABI/census evidence is STILL written to the existing persistent `BIO_PROGRESS_*_PID*.json`. This avoids unnecessary synchronous console output during login, without removing diagnostics.
7. Persistent `bio_pc_spawn_sync` now records `human_pawn_observed_epoch_ms`, `bot_pawn_verified_epoch_ms`, `verification_lag_from_human_observed_ms`, and (with weapon enabled) `bot_weapon_verified_epoch_ms` and `weapon_verification_lag_from_human_observed_ms`. These numbers include the loader's remote-memory validation and are **not exact engine-side same-frame timestamps**. The previous 4.499-second and ~7.65-second appearance/arming lags are the *baseline for comparison*.

**Status:** Four modified modules passed Python 3.12 compilation syntax checks on NiZhanTest. No current Windows AFDEV gameplay test has confirmed reduced delay, and **true zero-ms exact-frame spawn synchronization is NOT guaranteed**. Exact original tick-level coordination would require an original engine spawn/round event hook, not a Python memory-poll shortcut. Old behavior remains when the flag is off. The earlier zombie death behavior is still an intentional read-only fail-closed diagnostic; do not enable incomplete direct mutant spawning again.

**One-match test:** Pull `feature/intelligent-match-bots` and retain the previous team/Pawn/weapon/round probe environment; also set:
```powershell
$env:AF_BIO_PC_EARLY_LOGIN_SETUP = "1"
```
Enter one Mutation/Horror City match as the single genuine player. Compare the bot's first human appearance/weapon readiness with your human Pawn. Inspect same-PID `BIO_PROGRESS_*.json` -> `bio_pc_spawn_sync`; a `blocked_*` status indicates the original team/PRI wasn't ready early and must **not** be bypassed. Avoid automatic repeated runs after a crash. **Mutant shooting, AI navigation, and complete mutant revival are unrelated unfinished work.**

**Round-two timing addendum:** PID 2184 real human round-reset Pawn appeared at **21:22:16.675** and the experimental human bot Pawn at **21:22:20.718**: another **~4.043 s** old-path delay. The original Bio round controller already uses two stable snapshots, ABI-cached ProcessEvent calls, and an opt-in 200ms post-infection polling interval; it is intentionally not bypassing reset safety to match a client frame. This cycle adds saved **human_round_pawn_observed_epoch_ms**, **bot_round_pawn_verified_epoch_ms**, and **round_pawn_verification_lag_ms** to `bio_pc_round_respawn` for quantitative tracking of the second-round delay; this is a verification lag, not an exact engine spawn-frame measure. Reducing it further requires a verified original server round-start/ChoosePlayerStart event integration, while retaining the rule that a fully authenticated human and original game-created Pawn remain authoritative.

**Syntax verification extended:** After the round telemetry addition, Python 3.12 `py_compile` passed for all five modified source files (loader, initial Bio controller, team setup, initial Bio Pawn, round respawn). No Windows game run has measured the new initial or next-round lag yet.

## Twenty-fourth milestone — PID 12204 early-login spawn regression fixed (2026-10-21)

**Authoritative user run only:** PID **12204** using the newly uploaded `BIO_PROGRESS_room-1-slot-0_PID12204.json`, `BIO_LIFECYCLE_room-1-slot-0_PID12204_20261021-175646-472545.json`, `BIO_NATIVE_room-1-slot-0_PID12204_20261021-175645-626540.json` and `LaunchPlaintext(20261021-175604).log`. Do not mix older PIDs.

**Cause confirmed:** `AF_BIO_PC_EARLY_LOGIN_SETUP=1` successfully ran original `GameInfo.SpawnPlayerController` and created sessionless original `TGBioPlayerController_1`, with original PRI and no Pawn. Its baseline authentic human (`TGBioPlayerController_0`) had `UPlayer` and Team 0 but **Pawn=NULL**, client still loading. By `21:56:45.321`, genuine `NotifyClientLoadingProcessComplete` triggered the human's original `TGBioMatch.RestartPlayer` and `TGBioPlayerPawn_Content_0`. During the slower read-only `TGTeamGame.SetTeam` reflection, this valid original transition invalidated the old guard `real[0].pawn == human.pawn`. `BIO_PROGRESS` reports `bio_pc_team_setup.status="blocked_team_authority_changed"` with **`attempted_team_calls=0`**, followed by `bio_pc_pawn_activation.status="blocked_no_verified_original_bio_pc"` with **`attempted_spawn_calls=0`**; existing human spawned and stayed authenticated, while experimental bot controller remained Pawnless/Team NULL throughout the lifecycle. This is an early-preparation race, **not** an original engine spawn failure.

**Fix on `feature/intelligent-match-bots`:** `afdev_bio_pc_team_setup.py` now has a tightly verified read-only `_human_pawn_transition_ok` guard, applied at THREE stages (baseline -> initial census, initial -> pre-dispatch fresh census, initial -> post-original-SetTeam census). When the early-login option is enabled, only the authentic human's **first** `None -> original TGBioPlayerPawn_Content` transition is accepted; it must retain its original controller identity, real UPlayer+PRI, human Team 0, finish client loading, and the newly visible Pawn must have original `Pawn.Controller` matching that authenticated controller, with `bDeleteMe=false`. Replacing an already existing Pawn, disconnecting/changing UPlayer state, changing the team, taking an unrecognized Pawn class, a stale pointer, or an ownership mismatch all still stop the experiment. Other/non-early probe paths remain strict.

**Diagnostic improvement:** AFDEV loader now explicitly sets `bio_pc_pawn_activation.status="blocked_original_bio_team_not_assigned"` and preserves `prior_team_stage` when a real original controller was created but its team stage failed. This avoids the misleading generic controller-failure status observed in PID 12204.

**Verification:** Syntax passed for changed `afdev_bio_pc_team_setup.py` and `AFDevLoader_v48_spawner_multi_instance.py` on NiZhanTest Python 3.12. Nine focused state-guard cases passed (valid first login, unchanged Pawn, changed controller/owner, uncompleted loading, missing Pawn evidence, post-spawn unexpected Pawn swap). A direct mocked stage invocation reproduced the exact error ordering: human Pawn NULL in the original first census, authentic human Pawn appearing during SetTeam ABI reflection, and stable human Pawn after dispatch; this now returned `original_bio_team_assigned_sessionless` with exactly **one** original SetTeam dispatch. **No new live Windows test yet.**

**Next single-match validation:** pull latest `feature/intelligent-match-bots` and retain the previously requested Bio mode 516 flags, including `AF_BIO_PC_EARLY_LOGIN_SETUP=1`. The bot should now pass original team assignment and attempt its single original Bio Pawn spawn/weapon bootstrap soon after authenticated human loading completes. If it still fails, collect only the newest `BIO_PROGRESS_*_PID*.json` and AFDEV plaintext for that same PID; inspect `bio_pc_team_setup` and `bio_pc_spawn_sync`. The goal is closer simultaneous spawning, not a falsely promised zero-delay or fake client-loading state. Stop if AFDEV crashes or acts unexpectedly.

## Twenty-fifth milestone — PID 5244 again blocked at early-login SetTeam; move team dispatch after real client Pawn (2026-10-21)

**Newest authoritative run only:** PID **5244**, uploaded `BIO_PROGRESS_room-1-slot-0_PID5244.json`, `BIO_NATIVE_room-1-slot-0_PID5244_20261021-180459-478941.json`, `BIO_LIFECYCLE_room-1-slot-0_PID5244_20261021-180500-329490.json`, `LaunchPlaintext(20261021-180420).log`. Log is the latest single run, not prior PIDs.

**Exact result:** The original `GameInfo.SpawnPlayerController` created a legitimate sessionless `TGBioPlayerController_1` and native Bio PRI with no Team or Pawn, while the real authenticated player's baseline Pawn was NULL and client loading was pending. Real `NotifyClientLoadingProcessComplete` ran **22:04:59.261**, and the original real human Pawn spawned **22:04:59.262**, with stock QBS09/Bow inventory created by **22:04:59.307**. Original client continued playing. However the new `BIO_PROGRESS` still reported `bio_pc_team_setup.status="blocked_team_authority_changed"` with `attempted_team_calls=0`. The earlier one-shot team guard fix did not allow the native SetTeam stage to complete during the real player's concurrent client-load transition. `bio_pc_pawn_activation.status="blocked_original_bio_team_not_assigned"` and `attempted_spawn_calls=0`, so **no experimental human Pawn or weapon creation was attempted**. Lifecycle consistently shows Team NULL/Pawn NULL for the bot and one real human player.

**Fix on `feature/intelligent-match-bots`:** Preserve **early preparation of the authentic sessionless Bio controller**, but **do not run original SetTeam until the actual authenticated human has completed loading and has a fully verified original Pawn**. New bounded 12-second pre-team wait checks exactly the originally authenticated human controller with real UPlayer/PRI, Team 0, bWaitingLoadingProcessComplete=false, original `TGBioPlayerPawn_Content` with reciprocal Pawn.Controller and bDeleteMe=false, the one sessionless original Bio PC with Team NULL/Pawn NULL, and GameInfo.NumPlayers=1 / NumBots=0. It records `bio_pc_spawn_sync.status="genuine_client_pawn_observed"` plus timestamp **before** invoking SetTeam. If session, team, Pawn ownership, counters or timeout is wrong, **no SetTeam or spawn call occurs**. The old redundant post-team wait loop was removed. This reliably avoids running multi-second UFunction ABI reflection against a human controller that is still in the middle of its first native login Pawn transition. It does **not** promise exact-frame human/bot spawn sync; reliability takes priority and the bot's controller still starts during login.

**Failure visibility:** If team setup still fails before dispatch, `bio_pc_team_setup.authority_diagnostics` now logs a small set of session/team/Pawn consistency indicators and count, rather than only `blocked_team_authority_changed`. If real client loading times out, report `blocked_authenticated_human_not_ready` and `prior_spawn_sync_status` instead of misleading `blocked_no_verified_original_bio_pc`.

**Verification:** Final team and loader edits passed Python syntax validation on NiZhanTest. Focused mocked original `TGTeamGame.SetTeam` verified successful one-shot dispatch in **both** cases: human already fully loaded when reflection begins; and real human's genuine NULL->Pawn transition occurring during ABI reflection. The earlier transition checks also prevent forged sessions, controller/Pawn ownership mismatch or unexpected Pawn swap. No new Win32 native gameplay run performed yet.

**Next one-match run:** Pull feature branch and keep `AF_BIO_PC_EARLY_LOGIN_SETUP=1` together with the existing Bio controller, team, Pawn, weapon and optional round flags. Reboot server process, join one Mutation game. Look first at `BIO_PROGRESS_*_PID*.json`: `bio_pc_spawn_sync.status` must be `genuine_client_pawn_observed`, `bio_pc_team_setup.status` should be `original_bio_team_assigned_sessionless`, and `bio_pc_pawn_activation.native_pawn_possessed` should be true. If it fails, use the specific failure fields; **do not** disable original human identity checks or invent a network UPlayer to make it pass.

## Twenty-sixth milestone — PID 10960 real spawned/armed bot, native access violation investigated (2026-10-21, 22:17 local)

**Latest authoritative files ONLY:** `BIO_PROGRESS_room-1-slot-0_PID10960.json`, `BIO_NATIVE_room-1-slot-0_PID10960_20261021-181741-099676.json`, `BIO_LIFECYCLE_room-1-slot-0_PID10960_20261021-181741-959323.json`, `LaunchPlaintext(20261021-181651).log`, and original Windows minidump `unreal-v7026-2026.10.21-22.17.16.dmp` (approximately 15MB). Do not merge earlier PID 5244 and 12204 problems into this run.

**New result:** Previous early-login team race is no longer the immediate blocker. The original sessionless Bio controller `0x23EC9000` was created, received original `TGTeamGame.SetTeam` and a real Team 0, possessed human `TGBioPlayerPawn_Content` at `0x24490000`, and created its **own** original `TGWeap_QBS09_Content` using `InventoryManager.CreateInventory`. Persistent progress proves `native_pawn_possessed=true` and `native_weapon_observed=true`. Human player controller `0x23851800`, original UPlayer/PRI, original Pawn `0x2449DC00` and original 24 equipment items were unchanged. First-Pawn verification lag from observed real human Pawn was still **4642 ms**, weapon verification lag **6738 ms**; exact same-frame spawn remains unimplemented.

**New crash, independent of the old no-spawn condition:** AFDEV log `22:17:43.091` reports `Fatal error!` and two addresses including `0xB8CA811D`. Python inspection of the uploaded original Windows MINIDUMP (without assuming any private tool has the file) found an x86 `MINIDUMP_EXCEPTION_STREAM`, faulting thread **11812**, `ExceptionCode=0xC0000005`, `ExceptionInformation[0]=8` (instruction EXECUTE access violation) and `ExceptionInformation[1]=0xB8CA811D`. The EIP is `0xB8CA811D` (unmapped / outside the minidump's loaded EXE+DLL module ranges); the stack contains a non-module return address `0x2C8703E5` and pointers to the genuine human controller and Pawn. The dump does NOT contain executable bytes at the invalid EIP/return site; **do not claim the exact offending hook/trampoline was identified from this dump alone**.

**Related log observations (not proven crash cause):** At **22:17:40.434**, the original sessionless Pawn's new QBS09 triggered native `UTInventoryManager.NotifyWeaponChange`, then an UnrealScript `Accessed None 'myHUD'` warning at **22:17:40.435** because this bot has no authenticated client HUD. The game continued for ~2.7 seconds before native exception; a nonfatal UnrealScript null warning is NOT itself proof of this native EXECUTE AV. The round-respawn observer also reported a separate `Win32 error 299` reading `0x09A4D440` (no round spawn/possess calls); it is not proven whether this reflects a transient/unmapped actor or already-failing process.

**Fail-closed hardening pushed:** `_verify_bio_resume_eip` in `AFDevLoader_v48_spawner_multi_instance.py` previously accepted **any committed executable memory**, including private dynamically allocated code in injected/native trampolines. The game-thread ProcessEvent injector can no longer begin a new native call when its suspended thread would resume into such privately allocated code: it now requires `VirtualQueryEx.MEM_IMAGE`, executable, accessible, committed memory, otherwise raises a pre-dispatch ValueError describing the `region.Type`. It does NOT change UPlayer, actor/team structures, restore a corrupted instruction pointer, or prove that the actual source of PID 10960's crash has been fixed. Existing native call sites remain experimental. Syntax checked with NiZhanTest Python 3.12 `py_compile`; **no new native Windows runtime validation yet**.

**Next verification priority:** Before another full bot match, isolate whether the crash depends on original sessionless weapon activation/`myHUD` access versus any game-thread private trampoline or another hook. The safest initial test is one short match **with `AF_BIO_PC_WEAPON_BOOTSTRAP` unset** while retaining the earlier verified original controller/Team/Pawn stages and preserving the minidump/log if it still fails; this intentionally leaves the bot without a weapon and cannot validate aiming/firing. If it crashes anyway, focus on ProcessEvent suspension/resume and injected code rather than assuming inventory is responsible. If it remains stable without weapons, audit original `NotifyWeaponChange` and HUD-less InventoryManager semantics to devise an ABI-verified server-only loadout initialization. Do not automatically repeat crashed native experiments, bypass the new original-image EIP restriction, fake UPlayer/myHUD, or claim full bot gameplay success from a bare Pawn.

## Twenty-seventh milestone — PID 7716 round-two missing Pawn traced to explicitly disabled recovery (2026-10-22)

**One new authoritative run only:** `BIO_PROGRESS_room-1-slot-0_PID7716.json`, `BIO_LIFECYCLE_room-1-slot-0_PID7716_20261021-201036-189679.json`, `BIO_NATIVE_room-1-slot-0_PID7716_20261021-201035-354626.json`, and `LaunchPlaintext(20261021-201429).log`. This was the previous post-crash **no-weapon diagnostic** configuration. The prior handover explicitly instructed setting `AF_BIO_PC_ROUND_RESPAWN_PROBE=0`, so no recovery module was expected to run.

**Verified result:** The bot's sessionless original `TGBioPlayerController` `0x23ED9000` successfully joined original human Team 0 and possessed initial `TGBioPlayerPawn_Content` `0x244A0000`; its InventoryChain/Weapon is intentionally NULL in this no-weapon test. The genuine human controller `0x23861800` remained connected. At ~16.031s bot converted naturally to infected `0x086ADC00` on mutant Team 1. At **00:10:56.747–56.751** the original match `ResetRoundLevel` destroyed its zombie Pawn and restored Team 0. The genuine human obtained its next Pawn `0x2523C800`; original `RestartPlayer` logged `TGBioPlayerController_1: Server want to RestartPlayer, but Client is not loading complete` for our bot. Read-only lifecycle confirms the bot remains Team 0, Pawn NULL, original PRI present, but `UPlayer=NULL` / `waiting_for_client_load_complete=true` through ~33.406 seconds. There was NO `bio_pc_round_respawn` field because the loader's dedicated recovery observer was OFF; therefore there were **zero** follow-up native spawn calls. This is not a fresh failure of the custom one-shot recovery routine. Current initial spawn verification lag is still ~4.605s.

**Diagnostic improvement pushed:** The AFDEV loader now ALWAYS persists explicit `bio_pc_round_respawn.status="disabled_by_config"` (and `required_flag="AF_BIO_PC_ROUND_RESPAWN_PROBE=1"`, original load-block reason, zero native calls) when custom round recovery was disabled, and prints a warning when first human Pawn was verified. This avoids confusing intentional crash isolation with a regression. Syntax checked on NiZhanTest Python 3.12. It changes no native gameplay state.

**Next isolated native test, not a proven repair:** With the existing controller/Team/Pawn/early-login experiment and weapon experiment still **OFF**, set `AF_BIO_PC_ROUND_RESPAWN_PROBE=1` explicitly for **one match** if testing native round recovery is acceptable. Its original one-shot implementation observes genuine Hulk infection, waits for the original next-round Team0 reset and two stable human+bot reads, then calls exact-build original `GameInfo.SpawnDefaultPawnFor`/`TGPlayerController.Possess` at most once with strict authentic player identity/owner checks. Old live tests reported successful round-two Pawn recovery, but PID 10960 previously crashed during the broader experiment (fault source unproven) and an OSError 299 interrupted the round observer. Therefore this cannot be asserted safe/stable until the new no-weapon recovery test. A restored human Pawn will intentionally be **unarmed** with `AF_BIO_PC_WEAPON_BOOTSTRAP=0`. Leave `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=0` (incomplete mutant revival remains disabled). Stop if AFDEV crashes; do not auto-retry.

**Long-term:** Original `TGGame.RestartPlayer` rejects sessionless controllers by its loading-complete gate. A robust, fully original-engine spawn-at-round-transition (instead of a Python polling recovery) remains an outstanding architecture change; do not manufacture a UPlayer or set loading-complete flags.

## Twenty-eighth milestone — new 00:25 Terminator death is SAME-ROUND zombie restart failure (2026-10-22)

**Use only attached `Plaintext(2).log`, a separate newer Windows AFDEV runtime beginning 00:24:04 on October 22, 2026.** Do not merge it with prior PID 7716, 10960 or 2184; no new PID-specific BIO_PROGRESS / lifecycle capture was supplied with this log. The correct diagnosis is **not** "disabled next-round human recovery."

**Original game event timeline from this log:**
- `00:24:50.853` original `ResetRoundLevel` tries to restart the sessionless `TGBioPlayerController_1` but `TGGame.RestartPlayer` emits `Server want to RestartPlayer, but Client is not loading complete`. The previously implemented one-shot separate *human* recovery later spawns `TGBioPlayerPawn_Content_3` at `00:24:54.549`.
- `00:25:10.854–10.855` original game converts the bot into `TGBioTerminator_Content_1` and fully equips `TGBioWeap_TerminatorClaw_Content_1`, using `BioCharInfo_Terminator`. This original game mutation transition is valid.
- **`00:25:14.354–14.355`** genuine human kills that Terminator by `TGDmgType_QBS09HeadShot`. Original `TGBioMatch.Killed` logs `No DirectEndRound`, `bPermanentDeath=False`, `Player dead, and is zombie camp,not killed by melee weapon, respawn`, and original mutant `DeathEffectTime=4.5000`. Original game intends the mutant to revive **within the same running round**, not become a human.
- **`00:25:18.804–18.805`** at the end of the original death effect, `TGBioPlayerController_1: Server want to RestartPlayer, but Client is not loading complete`; immediately afterward original `TGBioTerminator_Content_1` is destroyed. Controller lacks a genuine `UPlayer` and still waits on load completion, so no new zombie Pawn is created. Real player later leaves; this is not a client-side model failure.

**Why the prior "zombie revival" flag did not fix it:** The earlier experiment invoked `TGBioMatch.SpawnDefaultPawnFor` followed by `TGPlayerController.Possess`. PID 2184 demonstrated it creates an **incomplete 100-HP, clawless Terminator**. To prevent repeat invalid characters, `AF_BIO_PC_ZOMBIE_REVIVE_PROBE` was converted into an intentionally **read-only observation** mode. It never executes that native spawn path. `AF_BIO_PC_ROUND_RESPAWN_PROBE=1` only observes original zombie→human round reset, not same-round mutant death. Neither setting is currently a working same-round zombie resurrection feature.

**Further original-script grounding:** The original `TGBioGame.u` is physically present on NiZhanTest at `/home/nzbuild/Ni-Zhan-Package-Toolkit-input/Original-U/CookedPC/TGBioGame.u`. Runtime-reflected `TGBioMatch.RestartPlayer` is a 4-byte / 1204-byte UnrealScript function whose captured body references `CurZombieInfo`, `ZombieChangeNecessity`, `ZombieBaseInfo`, `CurrentSpecifyZombieType`, zombie type/level and inherited `TGTeamGame.RestartPlayer`. `TGBioMatch.TurnToZombie` is a distinct 24-byte / 2430-byte function referencing `ZombieClass`, `PrePawnHealth`, original player zombie information and pawn transforms. This establishes that native Bio initialization cannot be replaced by just constructing/possessing a zombie actor. Do not guess six arguments to `TurnToZombie` or call it on a half-initialized actor before a verified ABI and control-flow analysis.

**Two low-risk diagnostic updates pushed to `feature/intelligent-match-bots`:**
1. `afdev_bio_pc_zombie_revive.py` is still non-mutating, but now observes **both** genuinely original `TGBioHulkZombie_Content` and `TGBioTerminator_Content` lifecycle transitions, captures old mutant HP/weapon/location/team, then records `blocked_partial_zombie_spawn_requires_original_restart` and the authentic load gate with exactly **zero** original spawn/possess dispatches.
2. AFDEV loader now writes `bio_pc_zombie_revive.status="disabled_by_config"` when the observer is off, explicitly distinguishes this from *human* next-round recovery, and warns in the console that same-round mutant revival is not available. Enabling `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1` is for **read-only monitoring only**, not a fix for death.

**Verification:** Both modified Python source files passed Python 3.12 `py_compile` on NiZhanTest. Focused mocked Hulk and Terminator death progressions reached the correct blocked result with `attempted_spawn_calls=0` and no native invocations. No new live game run of this diagnostics-only change; do not pretend mutant respawn is fixed.

**True engineering fix target:** Identify and reproduce the **original bot-owned Bio RestartPlayer lifecycle** with an engine-side distinction between an authenticated network player (must wait for legitimate loading acknowledgment) and a server-owned Bio NPC (must not require a UPlayer), preserving authoritative `CurZombieInfo`/ZombieBaseInfo, original `ChoosePlayerStart`, native mutant HP, BioCharInfo load, inventory and claw creation, and reciprocal possession, across one death and multiple rounds. This likely requires a dedicated server-side UnrealScript/native integration rather than another external Python polling workaround. Avoid bypassing client authentication flags, forging a network UPlayer, or restarting an incompletely initialized mutant. Separately, tactical movement/aim/fire AI is not yet implemented.

## Twenty-ninth milestone — first original base RestartPlayer experiment for SAME-ROUND zombie (2026-10-22)

**Goal:** continue implementing authentic same-round revival when a sessionless `TGBioPlayerController` dies as Terminator/Hulk. New user's 00:25 plaintext confirms the original match schedules a zombie revival 4.5 seconds after death but `TGGame.RestartPlayer` rejects it because `bWaitingLoadingProcessComplete=true` and `Controller.Player/UPlayer=NULL`. Do NOT confuse this with the independently working human next-round Pawn recovery.

### Original function/ABI research grounded in actual previous AFDEV capture

Recovered prior original `BIO_NATIVE_room-1-slot-0_PID2184_20261021-172158-342245.json` with captured full script bytecode and original process symbol references (do NOT hardcode function pointers from this old PID into a new process). Read-only inspection confirms:

- `TGBioMatch.RestartPlayer(NewPlayer)`: **4 byte params, 1204 script bytes, flags 0x00820002**; its very first serialized function reference calls `TGTeamGame.RestartPlayer`. Its remaining body accesses Bio `PRI.Team`, `ZombieChangeNecessity.ZombieLevel/ZombieChangeType`, `PRI.CurrentSpecifyZombieType`, `TGBioZombiePawn.ZombieType`, `ZombieBaseInfo.lev/Type/TimesBegin`, and `PRI.CurZombieInfo`. Therefore this is **not just a generic respawn**.
- `TGTeamGame.RestartPlayer(NewPlayer)`: **4 bytes, 235 script bytes, flags 0x00020002**; delegates to `TGPVPGame.RestartPlayer` and reads `bWaitingLoadingProcessComplete`.
- `TGGame.RestartPlayer(NewPlayer)`: **4 bytes, 1637 script bytes, flags 0x00020002**; checks `TGPlayerController.bWaitingLoadingProcessComplete` near the beginning and rejects sessionless PC before normal game flow, explaining the plain-text log.
- `GameInfo.RestartPlayer(NewPlayer)`: **4 bytes, 1951 script bytes, flags 0x00020002**; bytecode reads native `TeamInfo`, `Controller.StartSpot`, `Controller.Pawn`, `WorldInfo` and `bNoDefaultInventoryForPlayer`. This is the original base UE3 server Pawn restart lifecycle. Whether its *dynamic dispatch* completes a correct AFDEV Bio mutant is NOT yet validated.
- `TGBioMatch.TurnToZombie`: 24 byte parameters, 2430 script bytes and several nontrivial original inputs. It is NOT safe to guess its 6 parameters or call it without authentic zombie state.

The originally sourced UE3 `TGBioGame.u` on NiZhanTest has nine standard LZO-compressed UE3 chunk streams (embedded magic `0x9E2A83C1`); those were decompressed read-only locally using UEViewer's existing LZO source, **without changing or distributing the original game package**. The ~9.3 MB recovered sections contain UE3 class names and some embedded original UnrealScript source (`TGBioDummyController`, `TGBioZombieStart`), but not a directly recoverable full original `TGBioMatch.uc` source file. Do not substitute this package's potentially different version for the **live AFDEV Win32** UFunction ABI above.

### New native game-thread experiment (code committed, explicitly OFF)

New `tools/server_spawner/afdev_bio_pc_native_restart_probe.py` provides a completely separate, one-attempt, original **`GameInfo.RestartPlayer(NewPlayer)`** invocation, rather than the *known broken* `TGBioMatch.SpawnDefaultPawnFor` + `TGPlayerController.Possess` shortcut. The source module is integrated with `BioZombieReviveProbe`'s existing verified original mutation-death lifecycle. Only the **joint opt-in** `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1` plus `AF_BIO_PC_ORIGINAL_BASE_RESTART_PROBE=1` enables the native experiment; both flags are OFF by default. The first flag alone stays read-only. Previous normal full Bio PC, team, initial human Pawn flags remain mandatory.

Pre-dispatch requires genuine `TGBioMatch` + `TGBioPlayerController` class ancestry, one authenticated original human on Team0 with original UPlayer/Pawn, a distinct sessionless original Bio PC on Team1 with Pawn NULL and original PRI, `GameInfo.NumPlayers=1/NumBots=0`, same controller after observed ORIGINAL terminator/hulk death, two stable post-death observations, original intact mutant with HP > 100, original claw and InventoryChain, unchanged human, and exact reflected original `GameInfo.RestartPlayer` UFunction fields (4-byte ABI, 1951-byte script, flags 0x00020002, original NewPlayer ObjectProperty). Then dispatches exactly **once**, on the verified original game thread through the preexisting gated ProcessEvent bridge. Does **not** fabricate or modify a client load flag, Player/UPlayer, account, team, zombie type, Pawn/weapon pointer, or any raw UObject memory.

**After dispatch the bar for `native_zombie_revived=true` is strict:** the SAME original Bio controller must own a real original mutant Pawn of the SAME original class, on Team1, with valid reciprocal `Pawn.Controller`, original pawn health > 100, an original `TGBioWeap_*Claw_Content` with matching InventoryChain + Weapon pointers, preserved genuine human Pawn/UPlayer and matching native player counters. Otherwise it reports `original_gameinfo_restart_incomplete_mutant`, `original_gameinfo_restart_returned_no_owned_mutant` or `original_gameinfo_restart_authority_unverified`; it never reports a bare 100HP mutant as success and will never automatically retry or attempt unverified cleanup. A transient unsafe native result may still crash AFDEV; this is **not** proven safe or playable.

**Verification:** Python 3.12 `py_compile` passed for the new native-restart module, updated death observer and updated AFDEV loader on NiZhanTest. Focused offline mocks passed: good original mutant output -> confirmed; 100 HP/no claw -> explicitly rejected despite a native attempt; invalid pre-death original mutant state -> **zero** native dispatches. This is mocked native behavior, NOT actual UnrealScript execution. Windows AFDEV Desktop Commander host `DESKTOP-BTFD6M9` was offline when checked, so there was **no new real match** and no actual proof of a full mutant revival.

**Next runtime gate:** Only when ready for a single controlled test on the Windows machine, retain previous Bio controller/Team/Pawn flags, set `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1` and `AF_BIO_PC_ORIGINAL_BASE_RESTART_PROBE=1`, keep `AF_BIO_PC_WEAPON_BOOTSTRAP=0` while isolating native restart safety, and run one Mutation match. As the authentic human, kill the naturally converted mutant once; capture same PID `BIO_PROGRESS_*.json`, `BIO_LIFECYCLE_*.json` and AFDEV plaintext. Stop on crash or incorrect mutant; do not auto-retry. Exact-first version release must remain contingent on verifying real 2016+/4000 HP, original claw, valid Team1 spawn and process stability. Absent those facts, complete original mutant respawn remains **blocked** and needs a dedicated engine-side server-bot restart implementation. Shooting/aiming/movement AI remains separate unfinished work.

**Final safety addendum:** Runtime now refuses `AF_BIO_PC_ORIGINAL_BASE_RESTART_PROBE=1` if either `AF_BIO_PC_WEAPON_BOOTSTRAP=1` or `AF_BIO_PC_ROUND_RESPAWN_PROBE=1` is simultaneously enabled. For this single-purpose experiment, **both must be 0** to avoid confounding native injection, inventory changes and round transitions. The observer now records `experimental_original_base_restart_armed` in `BIO_PROGRESS`; if only `AF_BIO_PC_ZOMBIE_REVIVE_PROBE=1` is set, it remains pure read-only. All three updated Python files pass syntax checks after this stricter flag validation. Failure statuses implemented are `original_base_restart_incomplete_mutant`, `original_gameinfo_restart_returned_no_owned_mutant`, `original_gameinfo_restart_authority_unverified`, `original_base_restart_failed_or_blocked`; any such status is NOT a working mutant revival.


## Thirtieth milestone — PID13620 and mutant observer across round reset (2026-10-22)

PID13620 confirms human round recovery succeeded (one spawn/possession, 4055 ms verification lag), but same-round mutant revival was disabled. At 13:33:42.808 the second-round Terminator died to QBS09 headshot; at 13:33:47.258 original RestartPlayer rejected the sessionless controller's incomplete client loading. No mutant revival call was attempted. Do not report this as failed human next-round recovery or a tested base-restart experiment.

Code inspection additionally found BioZombieReviveProbe permanently finished when a first-round mutant returned to Team0. It would therefore miss a later round's mutant even if enabled. The observer now recognizes a verified round reset of the SAME sessionless controller and authenticated human, clears the old mutant/death profile, and awaits a fresh original mutation. It still blocks identity/counter/session changes, requires two post-death observations, and finishes before its one permitted restart strategy. No flag exclusions or native restart behavior changed.

Verification: focused offline transitions passed for round reset, second-round fresh mutant profile, two-observation death gate, at-most-one strategy dispatch and changed-human rejection; source compiles. No live Windows verification. This correction restores observation across rounds; it does NOT implement full Bio mutant initialization or establish that base GameInfo.RestartPlayer safely revives a mutant. Human round recovery and the isolated base-restart experiment remain mutually exclusive. Do not ask users to repeat the already-established disabled-revival run as though this observation fix resolves respawning.

Next: capture verified original Bio RestartPlayer/TurnToZombie control flow and parameter/state contracts; complete an engine-side server-owned participant restart path. Keep partial 100HP/clawless mutant construction disabled.


## Thirty-first milestone — two-player sequential restart test (2026-10-22)

PID13684 repeated disabled mutant revival with successful human round recovery; no base restart call occurred. The user's two-player flow starts with the human as Overload, infection ends round one, and only in round two can the human kill the naturally converted bot. A first-round-only test cannot reliably exercise that flow.

New explicit AF_BIO_PC_SEQUENCED_RESTART_PROBE=1 permits round recovery plus original mutant base restart only with both existing flags enabled and weapon bootstrap OFF. The synchronous loader refuses to poll the mutant observer until the one-shot human round recovery is done AND native_round_respawn_observed=true. A failed round recovery terminates the mutant observer with blocked_sequenced_round_recovery_failed. While pending, progress says awaiting_verified_human_round_recovery. After successful round recovery it watches a FRESH original mutant and can attempt the original base restart once after natural mutant death. Existing class/ownership/team/health/claw guards remain. Round infection recognition now accepts both verified Hulk and Terminator classes. Default behavior and non-sequenced isolation remain unchanged.

Verification: all changed sources parse, all 32 flag combinations match configuration rules, pending/failed/successful round gating checked offline. No live combined restart yet. This is test integration, NOT proof of complete mutant initialization. Next controlled test: controller/Pawn/team/early setup=1, round recovery=1, zombie revival=1, original base restart=1, sequenced restart=1, weapon bootstrap=0. Infect bot in round one, let human recovery succeed in round two, then kill its naturally converted mutant with firearm while the real player remains human. Capture PID-matched progress/lifecycle/plaintext. Stop on crash or incomplete mutant; no auto-retry.


## Thirty-second milestone — PID10156 living mutant capture race (2026-10-22)

PID10156 reached sequenced round recovery (4086 ms verification lag), but original mutant restart made ZERO calls: its first captured profile was already dead at -2544 HP. The same PID's independent lifecycle recorder had already observed the SAME Terminator at 1728 HP with original claw at elapsed 40.640s. At 42.672s the controller Pawn was NULL and the old actor was torn off with negative health. Therefore the original base RestartPlayer remains UNTESTED, not proven to have failed.

Corrected observer evidence routing: observe_original_mutant(snapshot) is observation-only and requires a living >100HP original Hulk/Terminator with reciprocal controller ownership and matching original claw/inventory class. It cannot call restart/invoke. The existing lifecycle scanner now shares its freshly read census with that observer when the sequenced human round recovery is verified. This avoids discarding living state before a redundant scan sees death. Negative/dead first samples cannot establish a valid profile; later dead samples cannot overwrite an established living profile. Actual restart still requires its own fresh checks/two null observations and remains one-shot.

Verification: replayed actual PID10156 condensed alive/dead captures through observer (reconstructed census keys, no UE3 execution). Dead-first rejects, 1728HP profile retained, observation makes no native call, two fresh null observations reach the supplied strategy exactly once. All local changed sources parse. This is not proof of successful native revival or simultaneous spawning.

Next irreducible live test: same sequenced flags as prior milestone, after updating branch. Round one infection, round two human recovery, wait until bot is naturally mutant then firearm kill as human. Preserve matched progress/lifecycle/plaintext. Stop on native crash or incomplete mutant. Same-time spawn remains unresolved because the sessionless controller still fails the original TGGame loading gate; do not advertise this observer repair as synchronized spawn or finished mutant respawning.


## Thirty-third milestone — PID11812 base-only failure and full Bio override experiment (2026-10-22)

PID11812 actually dispatched GameInfo.RestartPlayer once: original 3288HP Terminator with claw -> replacement Terminator at 100HP, no claw/inventory. The base-only path is now disabled with zero dispatches, and startup rejects its old configuration.

Captured TGBioMatch.RestartPlayer (1204 bytes) calls parent TGTeamGame.RestartPlayer, then independently checks existing Pawn reciprocal ownership/PRI/Team1 and performs Bio initialization. New separate AF_BIO_PC_FULL_BIO_RESTART_PROBE=1 resolves BOTH original ABIs before any native action, runs the base lifecycle once, verifies the exact newly owned mutant and unchanged human in fresh censuses, then invokes original TGBioMatch.RestartPlayer(NewPlayer) once. Parent still encounters the authentic loading gate; the hypothesis is the Bio post-parent block initializes the existing Pawn. This is control-flow-grounded but NOT live verified. No direct writes to load flag/UPlayer/health/inventory/pointers, no guessed TurnToZombie arguments.

The full flag requires original-base/zombie flags; sequenced mode still waits for successful human round recovery and weapon bootstrap remains OFF. New attempted_bio_init_calls/original_bio_dispatch distinguish initialization from spawn. Success requires health >100, original claw/inventory, Team1, and reciprocal ownership after Bio initialization. Otherwise report incomplete/blocked with no retries.

Verification: changed sources parse; offline mocks verify two-call order, complete acceptance, incomplete rejection, changed-human block before Bio call, invalid Bio ABI prevents initial base spawn, base-only entry dispatches nothing. These checks do not execute original UnrealScript. Necessary next live test: existing sequenced flags plus AF_BIO_PC_FULL_BIO_RESTART_PROBE=1. Same-time spawning remains unresolved; this experiment is not finished event-based integration.


## Full-restart launch preset and verification blocker (2026-10-22)

Added tools/research/run_bio_full_restart_test.py: no dependencies, launches the existing server-only entry with the complete explicit one-bot/full-Bio/sequenced settings in a child environment. Disables legacy Pawn/inventory/restart probes and weapon bootstrap without modifying the caller environment. Refuses non-Windows and stale loaders; reuses existing game path configuration or detects adjacent Binaries/Win32. Prints effective settings and performs no retries. Source syntax checked only.

Windows DESKTOP-BTFD6M9 was offline during this continuation; no new run could be read or prepared. Full two-stage Bio restart remains UNVERIFIED; latest native evidence is PID11812 base-only 100HP/clawless failure. Do not claim backend currently running from an earlier observation. Next invocation after updating checkout: py -3.12 .\\tools\\research\\run_bio_full_restart_test.py. Capture actual one-base/one-Bio calls and resulting complete mutant. Synchronized spawning remains unimplemented.
