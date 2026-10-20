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
