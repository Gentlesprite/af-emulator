# Native Assault Fire bot investigation

Status: **original game bot machinery identified; live PvP spawning not yet verified**.

Branch: `feature/intelligent-match-bots`. The goal is **real native-controlled combatants in hosted matches**, not fabricated lobby rows, fake online accounts, or Python movement simulations.

## Evidence from the original game

Read-only string examination of the locally supplied **Assault Fire PH** process dump at `/home/nzbuild/tgameafdevdump/TGame_AFDEV.DMP` on NiZhanTest found:

| Observed original identifier | Interpretation / limit |
| --- | --- |
| `UTBot`, `Default__UTBot` | Unreal Tournament bot class + class default object present in dump |
| `TGBot`, `Default__TGBot` | Assault Fire-specific bot class + default object present |
| `Development\\Src\\UTGame\\Src\\ATGBot.cpp` | Original C++ source-path reference for the AF-specific bot |
| `UDKBot.cpp` | UDK bot implementation reference |
| `AddBot`, `AddBots`, `AddBotsToTeam`, `AddBlueBots` | Bot creation and team-related method-name evidence |
| `ServerAddBots` | Server-side bot method-name evidence |
| `SpawnBot`, `SpawnedBot` | Spawn-related method-name evidence |
| `CanAddBotInThisGameMode` | Apparent mode eligibility check; conditions not yet established |
| `BotAILevel`, `BotDifficulty`, `BotClass`, `BotDodge`, `BotInfo` | AI configuration / metadata names present |
| `ServerAddPVEBots` | Separate PvE-specific server method-name evidence |
| `PVEAIPawn.cpp` | PvE AI pawn C++ source-path evidence |

**Important:** Presence of names, native code paths, and default objects in a process dump does **not** establish that the server can spawn functional bots in a particular mode, that pathfinding data exists in a particular PvP map, or that a stock client receives replicated bot player state.

The current public emulator already starts a genuine `TGame_AFDEV.exe` UE3 server through `server/assaultfire_ds_spawner.py` and `tools/server_spawner/AFDevLoader_v48_spawner_multi_instance.py`. Native bots should run **inside that authoritative engine instance**, rather than via fabricated Python client sessions.

## Small-step implementation path

1. **Recover the exact owners/signatures** of `ServerAddBots`, `AddBot`, `SpawnBot`, `CanAddBotInThisGameMode`, and `TGBot` from the locally supplied `.u` files or read-only Windows memory/runtime reflection. Keep PvP bot flow separate from `ServerAddPVEBots`.
2. **Determine map/mode eligibility** by inspecting `CanAddBotInThisGameMode` and checking PvP maps for usable path/navigation data. Choose one stock PvP map for the first live investigation.
3. **Start one native bot** in an isolated AFDEV match using the recovered original UnrealScript/native entry point. Check server actor/controller/pawn creation before treating success as real. Do not guess function indices, object offsets, or dispatch signatures.
4. **Confirm end-to-end gameplay**: stock client can see the bot, combatants can damage/kill it, bot can perceive targets, navigate, attack, die, and respawn; team affiliation, scoreboard, player counts and room lifetime remain consistent.
5. **Add configuration only after live success**: host-selected bot count, team, skill/difficulty, server-side capacity and cleanup. Never list bots as authenticated humans or persist bot profiles as normal players.

Do not alter `main` or the existing ServerMove patches merely to expose unverified bot behavior. Keep game files and process dumps out of Git.
