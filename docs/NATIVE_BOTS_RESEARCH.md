# Native Assault Fire Bio-mode bots

Status: **original bot and Bio-mode machinery identified; usable bots in live Bio matches not yet confirmed**.

Branch: `feature/intelligent-match-bots`.

## Scope: Bio / Mutation only

The requested feature is **AI participants in Bio matches** — humans defending against infected players and zombies hunting/infecting humans. Standard PvP, Bomb, Team Deathmatch, and PvE waves are **not** targets for this branch.

The stock emulator catalog defines:

| Mode | Mode ID | UE3 game class | Example installed map IDs |
| --- | --- | --- | --- |
| Bio / Mutation | `516` | `TGBioGame.TGBioMatch` | `39` Bio-Capital_4_Main; `60` Bio-Maya_6_Main; `74` Bio-Factory_22_Main |
| Bio 2 / Hero Mutation | `521` | `TGBio2Game.TGBio2Match` | `72` Bio2-Capital_12_Main; `115` Bio2-Capital_4_Main; `117` Bio2-Maya_6_Main |

The catalog also contains `BIO3` -> `TGBio3Game.TGBio3Match`, but **no matching ModeId has been established**. Do not assume it is automatically part of 516/521.

The stock-client room selection, current `A10A/A11E` room settings, and AFDEV's native game class should remain authoritative. Existing generic map/mode handoff must not be replaced or diverted into the PvE-only spawner path.

## Game evidence (read-only memory dump)

Examined `/home/nzbuild/tgameafdevdump/TGame_AFDEV.DMP` from the locally supplied Assault Fire PH executable. Original symbols/strings found:

| Original identifier | Evidence / meaning |
| --- | --- |
| `TGBioMatch`, `TGBio2Match`, `TGBio3Match` | Bio game classes |
| `TGBioPlayerController` | Bio-specific player-controller class |
| `TGBioHumanPawn`, `TGBioZombiePawn` | Separate human and infected pawn implementations |
| `UTBot`, `Default__UTBot`, `TGBot`, `Default__TGBot` | Original general bot controller class objects |
| `TGTeamAI`, `TGTeamBot` | Team AI and bot class names |
| `Development\\Src\\UTGame\\Src\\ATGBot.cpp`, `UDKBot.cpp` | Native bot-related source-path references |
| `AddBot`, `AddBots`, `AddBlueBots`, `AddBotsToTeam`, `ServerAddBots`, `SpawnBot` | Candidate original bot-creation entry points |
| `CanAddBotInThisGameMode` | Mode eligibility function name (implementation not yet recovered) |
| `BotClass`, `BotAILevel`, `BotDifficulty`, `BotDodge`, `BotInfo`, `ServerSetBotAILevel` | Candidate configuration and difficulty names |
| `ServerAddPVEBots`, `PVEAIPawn.cpp` | Separate PvE path; **not** proof of Bio mode support |

No `TGBioBot` or `BioAIController` symbol was found in the sampled dump searches. This **does not establish absence** of an alternative Bio-compatible bot class, and no native spawning function has been invoked yet.

**Evidence limit:** Presence of functions, classes and default objects in a dump does not prove that `TGBioMatch` permits bot players, that navigation works on a chosen Bio map, or that infection/transformation works on AI controllers. Do not promise working bots or patch game binaries based on symbol names alone.

## Required Bio bot behavior

- **Human bots:** spawn as real server-owned human combatants, move using stock map navigation, observe zombie positions, choose defensive positions, shoot at infected players, retreat when threatened and optionally group with survivors.
- **Zombie bots:** participate as infected pawns, pursue human combatants, use stock melee/infection mechanics, avoid walls/obstacles and re-target intelligently.
- **Transformation:** when a human bot is infected or initially selected by the game's own mutation round logic, its control should survive conversion to `TGBioZombiePawn` and switch to zombie behavior. Ensure the inverse transition/reset at the next round.
- **Hero Bio:** allow the original `TGBio2Match` hero/queen selection and transformation rules to decide special roles; a bot must not bypass those rules.
- **Match integration:** bots are server-owned Unreal pawns/controllers with replicated visibility, damage, kills, deaths, score, and cleanup. They are not fake connected users or database accounts.
- **Difficulty:** adjustable target selection, reaction delay, path choice and shooting accuracy *after* the stock AI mechanics are confirmed; not perfect aim or omniscience.

## Minimal implementation milestones

1. **Native Bio compatibility audit.** Identify ownership and signatures of `CanAddBotInThisGameMode`, `ServerAddBots`, `AddBotsToTeam`, `SpawnBot`, `TGTeamBot`, `TGBot`, and Bio pawn/controller transformations from the user's game `.u` packages or read-only process reflection. Establish whether `TGBioMatch` disallows bots and whether its native actor state can support them.
2. **First native spawn.** On a single installed Bio map, invoke a recovered, verified server-side spawn path. Confirm controller, pawn, team, replication, and path navigation. Do not guess executable offsets, function indices, or calling conventions.
3. **Bio loop.** Verify detection/targeting, infected pursuit, human gunfire, infection, pawn re-possession/transition and round-reset behavior. Ensure no broken match progress when bots die or transform.
4. **Hero Bio extension.** Repeat with `TGBio2Match` and preserve role assignment.
5. **Host controls.** Only after live validation, expose bot count and AI difficulty with room capacity protection and lifecycle cleanup; keep stock matchmaking/profile persistence untouched.

Existing ServerMove repairs and `main` remain unchanged. Original executables, `.u` packages, dumps and map assets must never be committed to Git.


## Experimental implementation: native command probe (2026-10-21)

Commits on this branch add:

- `tools/server_spawner/afdev_bio_bot_probe.py`: strict 516/521 game-class and Bio map guard, real-player-count readiness check, read-only native reflection and pre/post Unreal `GETALL` inspection.
- `tools/server_spawner/AFDevLoader_v48_spawner_multi_instance.py`: opt-in invocation after true-DS `SESSION_READY`, using its existing validated game-thread `UTGameEngine::Exec` call.
- The only experimental world-changing command is **one** `ADDBOTS 1` attempt; no retries or synthetic account/network player creation.
- The probe runs only when explicitly configured with `AF_BIO_BOT_COUNT=1`. The default `0` adds no work and changes no normal match behavior. Other modes do not dispatch bot commands even when the flag exists.
- It will **not issue ADDBOTS** if authoritative `GameInfo.NumPlayers` cannot be safely reflected, no human has joined, the match is full, or the Bio game/map identity is wrong.
- This version supports **at most one experimental bot**. Bot difficulty, infected AI control, pawn re-possession after infection, human combat behavior and scoreboard replication are not implemented or verified.

**Important:** An Exec return or `native_command_sent_unverified` is *not proof* that `ADDBOTS` was routed to the in-world `TGBioMatch`, that a `TGBot` actor spawned, or that it can function after infection.

### First live Bio match test (the next required evidence)

Use your own locally installed **Assault Fire PH v1.0.0.24** with the current branch and your usual **server-only** startup. The branch has no dependency on the one-click launcher. From the repository root, in the *same administrator PowerShell window* that starts the emulator:

```powershell
$env:AF_BIO_BOT_COUNT = '1'
py -3.12 .\server\assaultfire_server_v143b.py --server-only
```

If you normally use a differently named local wrapper or server script, keep your working `--server-only` command instead; the only required change is setting `AF_BIO_BOT_COUNT` **before** starting the backend. Do not set it in a separate terminal window or after startup. The ZONE server's DS spawner copies its process environment into the bridge, and the bridge copies that environment again into the AFDEV loader. The variable therefore reaches `afdev_bio_bot_probe.py` without any extra forwarding configuration.

Choose a **Bio / Mutation (ModeId 516)** match on `Bio-Capital_4_Main` (MapId 39), preferably with room capacity at least 2. Join the match with a real client. Allow the native game to finish loading; the probe checks for the first real player via `GameInfo.NumPlayers` before attempting the command. This is not a request to test Hero Bio yet.

Inspect the AFDEV loader output for `[AFDEV-BIO-BOT]`. The probe also writes a JSON report beside the per-room `SESSION_READY.json`, named `SESSION_READY.json.bio-bot-probe.json`. It is generated only when the opt-in probe runs and the ready-file location is supplied by the spawner. If `SESSION_READY` is absent, investigate the original DS handoff first.

The first useful evidence is: the log lines from `[AFDEV-BIO-BOT]`, the JSON report, whether an actual new bot player appears, and whether it moves/shoots or survives infection. A `status` of `native_command_sent_unverified` means the command was attempted but **bot spawning is still unknown**.

To revert immediately without changing files:

```powershell
Remove-Item Env:AF_BIO_BOT_COUNT -ErrorAction SilentlyContinue
```

Restart the emulator after removing the variable.

**Safety:** This is an experimental original-game command path. Test on an isolated local Bio room, not your stable public server. It does not patch TGame or ServerMove, force an unknown function pointer, or add fake player records.

### Non-live checks completed

Syntax parsing passed for both Python files. Lightweight input checks confirmed a single bot plan is accepted for the stock Bio and Hero Bio class/map combinations and that Survival (ModeId 8193) receives no Bio-bot plan. **No Windows game process or client was run; native spawning and infection remain unverified.**

## Mutation live test: October 21 at 02:19 (one bot not visible)

**Observed:** The normal server-only launch reached ModeId `0x204` (516), AFDEV replied on UDP 7777, the client entered gameplay, and the scoreboard showed only the real player. The native probe reported:

```text
02:19:20 checking_authoritative_game_info
02:19:20 waiting_for_real_player (0)
02:19:24 dispatching_native_addbots (1)
02:19:25 native_command_sent_unverified (1 observed)
```

This proves the original GameInfo player-count wait and the one-shot `ADDBOTS 1` command dispatch occurred. **It does not prove the command was accepted or any bot actor was constructed**. A `[Syntax] Leave the match` notification appeared in the UI, but it cannot be linked to native bot creation without additional actor or player identity evidence. `0xFF02` ZONE requests are a separate issue and should not be treated as the cause of this spawn failure.

**Key remaining evidence is already on the original Windows machine** (while the backend is still alive):

```powershell
Get-Content -LiteralPath 'C:\Users\Admin\AppData\Local\Temp\assaultfire-ds-e1yrqs5q\room-1-slot-0\SESSION_READY.json.bio-bot-probe.json'
```

The report includes reflected function names (`AddBots`, `ServerAddBots`, `AddBot`, `CanAddBotInThisGameMode`), the engine command return and native player counts before/after the request. Determine whether the `TGBioMatch` GameInfo exposes these names before attempting a different native spawn invocation. `GETALL` and Exec return status are diagnostic, not spawn proof.

**Static UnrealScript background:** `UTGame.AddBots(int Num)` in standard UE3/UDK is an *exec function on the GameInfo class*. Calling the generic `GameEngine::Exec` handler is not guaranteed to route to a Bio game's `AddBots`, even if the symbol exists somewhere in memory. Also, a Bio GameInfo need not derive from `UTGame`. Avoid substituting speculative raw `ProcessEvent` offsets or injecting commands into the client.

### Diagnostic preservation fix

The previously suggested `loader.log` may be absent **by design**: with `AF_DS_DIAGNOSTICS_DB` enabled, the bridge redirects AFDEV loader stdout into a SQLite pipe and doesn't create the text file. Production SQLite filtering also dropped most routine bot-probe messages.

This branch now:
- Explicitly persists opt-in `[AFDEV-BIO-BOT]` and `BIO-BOT room=` events in the bounded diagnostics database.
- Tees the AFDEV stdout pipe into a bounded (~4 MiB) `loader.log` while retaining SQLite capture.
- Continues to emit checkpoints in the ordinary DS-spawner console.

These fixes require a backend restart; they cannot recreate discarded log events from the previous run. The targeted JSON report may still exist in its temporary room directory. The default server shutdown deletes that temporary directory, so **read/copy the JSON report before stopping the backend**.

No second in-game test is required until the report is inspected and the direct Bio-game function ownership has been assessed.

## Native spawn follow-up: original Bio report and direct ProcessEvent path (2026-10-21)

The user provided original per-room `SESSION_READY`, `BRIDGE_STATE` and `SESSION_READY.json.bio-bot-probe.json` files. These establish that the test was **regular Bio Mutation** (`0x204`, not Hero Bio), on `Bio-Capital_4_Main` / MapId 39, with `MaxPlayers=16`, native movement and zero DS key verified, and a live bridge/peer. The native probe reported:

```json
{
  "status": "native_command_sent_unverified",
  "console_result": 1,
  "players_before": 1,
  "players_after": 1,
  "native_player_count_increased": false,
  "confirmed_spawned_bots": 0,
  "reflection": {
    "AddBot": true,
    "AddBots": true,
    "CanAddBotInThisGameMode": true,
    "NumPlayers": true,
    "ServerAddBots": false
  }
}
```

The old approach's generic engine `Exec("ADDBOTS 1")` returned true **without spawning a bot**. Do not retry that command merely because it returned 1.

### Exact-build static analysis (original AFDEV dump)

Read-only investigation of the user's existing `/home/nzbuild/tgameafdevdump/TGame_AFDEV.DMP`, cross-checked with repository `tools/research/af_objects_10024.json` and `af_symbols_10024.json`, confirmed:

- `UObject::ProcessEvent` starts at `0x00483440`, and its original implementation ends at `0x00483849: C2 0C 00` (`ret 0x0C`, ECX=this, arguments Function/Params/Result).
- `UFunction` class vtable `0x01A1ECE0`, `FunctionFlags +0xAC`, `ParmsSize +0xBE`.
- `UTGame.AddBots` UFunction in this captured process (owned by UTGame) takes **one integer named Num**, has `ParmsSize=4`, `FunctionFlags=0x20202`, one `IntProperty` with `CPF_Parm=0x80`, and uses the original script native thunk. A derived `TGPlayerController.AddBots` also exists and separately takes one integer, so **the exact object owner matters**.
- `TGGame.AddBot` (a different function from `AddBots`) takes `BotName`, `bUseTeamIndex`, `TeamIndex`, `BotUin` and returns an object, with `ParmsSize=36`. A `TGRoundMatch.AddBot` override also exists.
- `TGGame.CanAddBotInThisGameMode(int ModeId)` has `ParmsSize=8` including a boolean return. Its 37-byte original script contains a comparison against literal `0x1002` (**Team Deathmatch**, 4098), then a true/false branch. The likely built-in game-mode allowlist therefore excludes Bio 516. This is strong static evidence, but was not directly executed in a live Bio match.

### New guarded native implementation

The branch now has `tools/server_spawner/afdev_bio_direct_spawn.py`: a strict read-only validation of the live inherited `GameInfo.AddBots` UFunction, its exact class vtable, one-int parameter layout, original ProcessEvent entry bytes and `ret 0x0C`. The true dedicated-server loader then makes a **single** game-thread call to the verified original `UObject::ProcessEvent` with ECX=the live Bio GameInfo, Function=its reflected `AddBots` UFunction, Params=one little-endian `int(1)`, Result=NULL. It restores registers/flags and returns to the original game-thread instruction.

The previous generic console `ADDBOTS` request is **removed** from this experiment. If any metadata check fails, no direct native call is dispatched; the JSON report records `native_addbots_signature_blocked`. If it completes, the experiment observes native `GameInfo.NumPlayers` for 2 seconds and reports one of:

- `native_addbots_no_player_count_increase` — no native player-count increase observed; spawning still missing.
- `native_addbots_player_count_increased_unverified` — a count increase was observed; actual bot pawn, replication, AI, infectability, scoreboard and transformation still require independent live checks.
- `error` — the native attempt failed or timed out; inspect the report and original loader log before retrying.

**Do not interpret ProcessEvent completion itself as bot creation.** It may still be prevented by Mutation-mode logic, missing Bio-compatible pawn/AI classes, bot roster configuration or round gating. No stock mode rules or installed game executable bytes are patched; this is a private AFDEV runtime-only opt-in, guarded by `AF_BIO_BOT_COUNT=1`.

Offline validation completed: both modified modules and loader parse successfully, synthetic exact-build UFunction metadata passed, a deliberately incorrect parameter-size signature was rejected, the assembled x86 call stub matched the expected native ProcessEvent target, and the original dump was checked for the real UFunction layout. The direct native call **has not been executed on Windows**. The next step is exactly one local Bio match live test, with a strict stop if AFDEV crashes.

## Direct native Bio AddBots experiment (next local live test)

**Why the first probe did not spawn:** User-supplied `SESSION_READY.json.bio-bot-probe.json` showed `NumPlayers=1` before and after `UTGameEngine::Exec("ADDBOTS 1")` and no visible bot in the screenshot. It also established `GameInfo.AddBots=true` and `GameInfo.ServerAddBots=false`. The game engine returning `1` for a console command is not a proof of bot spawning or of dispatching `UTGame.AddBots`.

**Original Windows AFDEV dump facts (read-only, 2026-10-21):**
- `UTGame.AddBots` is an executable `UFunction`, flags `0x20202`, script length 162, one four-byte `IntProperty Num` parameter at `+0x00`, with the native UE3 script thunk `0x0048DB10`.
- `TGPlayerController.AddBots` is a separate 22-byte script with the same parameter name/signature, so routing the command to the *right owner* matters.
- `TGGame.AddBot` is a separate 63-byte script with parameters `BotName`, `bUseTeamIndex`, `TeamIndex`, and `BotUin` plus a return value. `TGRoundMatch.AddBot` has its own override.
- `TGGame.CanAddBotInThisGameMode` has one `int ModeId` parameter and a Boolean return; whether Mutation mode 516 is permitted is **not established**.
- `UObject::ProcessEvent` begins at `0x00483440`, has verified native entry bytes and returns with `ret 0x0C` at `0x00483849` in this exact PH build.
- The live dump's `GameInfo.NumPlayers` `IntProperty` has memory offset `0x240`; `GameInfo.NumBots` has memory offset `0x244`. Both reflected offset values are read at **UProperty +0x60**. Older `af_objects_10024.json` metadata incorrectly claimed +0x68 for this property offset; the original dump resolves the discrepancy. Never infer a successful bot spawn from `NumPlayers` alone.

**Branch implementation:** the opt-in one-bot probe now invokes `AddBots(1)` using `UObject::ProcessEvent` on the actual authoritative Bio `GameInfo` object, not `UTGameEngine::Exec`. It checks the exact PE instructions, `UFunction` vtable, reflected name, script flags, script length, native script thunk, parameter count/type/size/offset **before** setting any game thread context. Any mismatch fails closed and logs `native_addbots_signature_blocked`. The implementation observes both human and AI counters for three seconds after the call.

**Remaining unknowns:** This is an actual native game-call *attempt*, not guaranteed successful bot spawning. If the game rejects Bio bots or lacks a valid bot identity/AI pawn, it may still spawn none. In the worst case a native ProcessEvent call can crash the isolated AFDEV process. Do not test on a production server.

### Next isolated test

Pull `feature/intelligent-match-bots` and launch your usual `assaultfire_serverv143.p --server-only` command from the **same PowerShell** that has `$env:AF_BIO_BOT_COUNT = '1'`. (Use the exact command/script you normally run; the project's branch uses `server/assaultfire_server_v143b.py`.) Choose **Mutation**, **Horror City** (map ID 39), at least two slots, and enter the match. This directly tests `TGBioGame.TGBioMatch` before Hero Mutation.

Look for `BIO-BOT room=1 status=...` in the normal server console. The key results are `native_addbots_signature_blocked`, `native_addbots_no_counter_increase`, or `native_addbots_count_increased_unverified`. If the AFDEV process crashes, **stop the test**, collect its loader log and exit code, and disable `AF_BIO_BOT_COUNT`.

Collect:
```powershell
$runtime = 'C:\Users\Admin\AppData\Local\Temp' # or your AF_DS_RUNTIME_DIR
Get-ChildItem $runtime -Directory -Filter 'assaultfire-ds-*' |
    Get-ChildItem -Recurse -File -Filter 'SESSION_READY.json.bio-bot-probe.json' |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1 |
    ForEach-Object { Get-Content -Raw -LiteralPath $_.FullName }
```

Do not report a bot as working until it is visible to the retail client, controllable by its own server AI, can chase/shoot, and survives Bio infection and round-reset transitions.

## Advanced hybrid AI milestone — October 21, 2026

**Chosen strategy:** Advanced tactical AI in Python, while the original AFDEV dedicated-server runtime owns bot controllers, pawn movement, navigation validity, weapons, infection, hit detection, and UE3 actor replication. This remains experimental on `feature/intelligent-match-bots`, and no changes are intended for stable `main` until live validation.

The following branch-only modules are now available:

- `tools/server_spawner/afdev_bio_ai_nav.py`: bounded graph routing, exposed-edge avoidance, verified-waypoint selection, defensive cover/elevation scoring and stuck-route replan.
- `tools/server_spawner/afdev_bio_ai_brain.py`: human defense and shooting decisions, zombie pursuit/melee, target memory, reaction timing, ally spacing, and infection/round role-memory reset.
- `tools/server_spawner/afdev_bio_ai_worker.py`: strict per-room native-observation JSON reader to short-lived typed action-intent JSON writer. It verifies mode/game class, map family, bounded native bot identities and navigation data, and rejects stale frames. **Its output is deliberately `PLANNED_NOT_APPLIED`.**
- `docs/BIO_AI_PROTOCOL.md`: native observer / Python planner / native actuator contract with sample JSON and precise test boundary.

**Verified offline only:** Parser checks; a small synthetic human-to-zombie transition; separate human fire and zombie chase/melee planning; rejection of a mismatched native controller identity; valid one-shot CLI output; alternate waypoint selected after a reported stuck route; last-seen location expires rather than tracking a hidden survivor; stale-frame rejection. These are controlled synthetic observations, *not* in-game behavior proof.

**Still blocked pending live native evidence:** Neither a real AFDEV bot pawn nor its controller identity has been verified. No verified navigation/LOS telemetry exporter or UE3 actuator yet exists. The Python AI does not move, shoot, or infect within the real game, and cannot replace the native `AddBots` spawn gate.

**Next required live check:** Pull the feature branch, set `AF_BIO_BOT_COUNT=1`, start the user's regular `--server-only` emulator, enter **Mutation / Horror City (mode 516, map 39)**, and capture `BIO-BOT` statuses plus the per-room `SESSION_READY.json.bio-bot-probe.json`. Check *both* `NumPlayers` and `NumBots`, and whether a genuine UE3 controller/pawn appears on the retail client. Do not run the new Python sidecar against the live process at this stage. Stop immediately if AFDEV crashes; collect its log instead of retrying.
