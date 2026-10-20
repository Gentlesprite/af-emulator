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
