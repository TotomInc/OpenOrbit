# Combat and effects

How the client chooses what it draws for a shot, a rocket, an ability or a state of a ship, and where 2D and 3D differ.
Checked against client **1.1.121**. Level **code**: read in the machine code, not tried in a running game, unless our server's comments say more.

- **The tables at the end** are made by `python tools/il2cpp/effects.py --write` and checked by `docs_check.py`. For more about one row (what it loads and
  calls): `effects.py modifier 147`, or `effects.py <Class.Method>` for any method.
- Names are in the namespace `DarkOrbit`. `X2D`/`3D` means the two classes `X2D` and `X3D`.

## Which message for what

| To show | Send | The client | Our server |
|---|---|---|---|
| Laser fire | `AttackLaserRunCommand`, once for each salvo | `LaserEffect2D.Fire` / `LaserEffect3D.Fire` | `world.py`, `lasers.py` |
| Laser fire ends | `AttackAbortLaserCommand` | `AttackAbortLaser.Run` stops the salvos of the ship | `world.py` |
| A rocket | `0\|v\|...` (`legacy-protocol.md`) | `AttackRocketRun.Run` | `world.py` (`rocket_msg`) |
| A salvo of the launcher | `HellstormAttackCommand` or `0\|RL\|A\|...` | the same | `combat_items.py` |
| A particle cannon | `CannonAttackCommand` | `AttackCannonRun.Run` | `particle.py` |
| Damage | `AttackHitCommand` | `FightHelper.Damage`: sets hit points and shield, shows the number | `world.py` |
| A miss | `AttackMissedCommand` | only the number "miss" | `world.py` |
| A state that lasts: glow, shield, slowed | `VisualModifierCommand` | table `modifier` | `status_effects.py` and others |
| One moment: beam, hit, explosion | `PlayVisualEffectCommand` | table `visualEffect` | `ship_ability.py`, `particle.py` |
| A ship ability | `AbilityStartCommand`, `AbilityEffectActivationCommand`, `AbilityStopCommand`, `0\|n\|SD\|...` | below | `ship_ability.py` |

The look and the damage are separate. Nothing in the client waits for a laser or a rocket to arrive before it shows the damage: **the server has to
send the hit at the right moment**.

## From a number to a picture

1. The handler finds the units of the message. If one is missing on the map, it normally draws nothing, without an error.
2. It makes a **data object** (class derived from `Effect`): the ID of the effect, the unit, colours, times.
3. It asks `Settings.Force2D` and makes a **view** (derived from `ParticleEffectClass`) that names the prefab: `RapidFireEffect2D` or `RapidFireEffect3D`.
4. `ParticleEffectComponentSystem` shows it. How often depends on the method that the handler calls:

| Method | If the effect is already there |
|---|---|
| `ParticleEffectComponentSystem.PlayEffect` | A second one is drawn on top |
| `ParticleEffectComponentSystem.PlayMapEffectOnce` | Looks for the same ID **at the same unit** and only refreshes that one |
| `ParticleEffectComponentSystem.PlayEffectOnce` | Looks for the same ID **on the whole map**: a second ship does not get its own, the first effect is refreshed instead |
| `ParticleEffectComponentSystem.RemoveEffectFromUnit` | Removes **one** effect with this ID from the unit. Two drawn on top need two calls |

- The IDs are the constants of `EffectIDList` (`query.py type EffectIDList`). They are internal: no message carries them. Effects with the same ID replace
  or remove each other, for example `S13StrikerSkill` and `DaShot` (both 432).
- An effect without a time and without a loop in its prefab stays until something removes it. If one stays for ever, look for the message that ends it.
- Many looks are not in the code but in **`game.xml`**, a file of the client's assets: which laser type has which beam, rockets, smoke, explosions, shields, sounds.
  `XMLComponentSystem` reads it. The code can only tell which entry is asked for.

## 2D and 3D

`Settings.Force2D` is the only switch; more than 500 methods ask it. It is set when the game starts (from the saved choice, or whether the computer can do 3D),
and `SettingComponentSystem.ApplyPendingGraphicsModeChange` sets it **at logout**, not while flying. The server is not told.

| Topic | 2D | 3D |
|---|---|---|
| Most effects | a class ending in `2D` or `View2D` | its twin with `3D`. A few pairs have different names (tables) |
| Laser | `LaserSalvo2DNew` | `LaserSalvo3DNew`, also with muzzle flash and light, both only if the effects are set to high |
| Laser hits the shield | `ShieldImpactEffect2D`, only if the message says `isDiminishedBySkillShield`, and not at the lowest ship quality. Always the same look | `ShieldImpactEffect3D` at every hit while the target has shield left, if the effects are at least medium. Look from `visualType` |
| Damage at the target | `DamageEffect2D` | `DamageParticle` |
| Rocket smoke | from `game.xml`, attribute `resKey` | attribute `fx3D` |
| Ship when firing the particle cannon | not turned | turned to the target |

Traps:

- **Same class in both modes** (in the tables "in both"). Fixing `ChargeShieldBeamEffect3D` changes 2D too. The numbers of damage
  (`DamageReceivedParticle`) and the icons above ships are such classes.
- **Only in one mode:** `LASERS_CHARGED` (67) draws nothing in 2D, `LORDAKIUM_HEAL` (49) nothing in 3D. This is the client, not a missing message.
- **Different meaning:** `GREEN_GLOW`, `RED_GLOW`, the mercenaries and `RAGE` use `RageEffect2D` in 2D, but `ShipGlowEffect3D` in 3D.
  `BOSS_LASER_PREPARATION` (134) is `ChainboltEffect3D` in 3D; the class `BossLaserPreparationEffect3D` exists, but nobody uses it.
- `LaserSalvo2D` and `LaserSalvo3D` (without `New`) are older code. The laser message does not use them.

## Lasers

`AttackLaserRunCommandHandler.Handle`:

1. Stops the running salvos of the attacker, in both modes, and removes effect 98 (`LASERS_CHARGED`).
2. Needs attacker and target on the map. The own ship is marked as attacking.
3. Makes a `LaserEffect` and fires it. The salvo sets the target of the attacking ship (`ShipInfo.Target`), so **the ship turns to it**.
   In 3D nothing is fired at a unit whose model is not visible.
4. If the target is the own ship, the attacker is remembered (`UnitHelper.PvEAttacker`, `UnitHelper.PvPAttacker`).

| Field | Effect |
|---|---|
| `laserColor` | The laser type: with the laser class of the ship (`ShipPattern.LaserClassId`) it picks the entry `patterns/lasers` of `game.xml`. An unknown class is drawn as class 0, type 0; an unknown type as the first type of the class. No error in either case |
| `isDiminishedBySkillShield` | **2D:** draws the hit on the shield at all, whether shield is left or not. **3D:** only takes the second look of the hit (`ShieldPattern.ResKeySkilled`) |
| `skilledLaser` | The second look of the laser (`skillResKey`: the thick beam), if the entry has one |
| `visualType` | **3D only:** look of the shield that is hit (`patterns/shields`; unknown: `default`) |

- One salvo entry can name several beams (`LaserSalvoPattern.LaserPatternUsed`), and all are fired together.
- The points where the beams start come from the ship: in 2D from `ShipComponentSystem.GetSalvos`, in 3D from the expansion in `game.xml`, stage 1 to 4
  as `ShipExtensionsCommand` says. Without any, everything comes from `mainCannon`.
- Groups of cannons fire one after the other, **0.2** s apart (`LaserEmissionSchedule.Delay`), one round for each message. So a longer salvo needs
  several messages, and a new message cuts off what has not left yet.
- The sound belongs to the beam in `game.xml` (`LaserDefinitionPattern.SoundID`, -1 = none).
- A ship with `LaserClassId` -1 cannot shoot visibly.

## Rockets

`0|v`, `HellstormAttackCommand` and `0|RL|A` end in the same event (`AttackRocketRun`).
`PlayVisualEffectCommand` 6 starts it too.

- The look comes from `patterns/rockets` of `game.xml` by the class of the ship and the rocket number. Unknown: rocket 1 of class 0, without an error.
- A rocket flies for 1 s, whatever the distance (air strikes 0.3 s longer). If attacker or target leaves the map, it disappears.
- Rocket **200** in `0|v` is a `BezierRocketEffect` with its own flight (`BezierRocket2D` / `BezierRocket3D`).
- `HellstormAttackCommand` is turned into `0|RL|A|...`. Only these types are known, **any other throws an exception**:

| `rocketType` (`AmmunitionType`) | Rocket in `game.xml` | `rocketType` | Rocket |
|---|---|---|---|
| 21 `HELLSTORM` | 7 | 39 `CBR` | 14 |
| 22 `UBER_ROCKET` | 8 | 42 `BDR1212` | 16 |
| 23 `ECO_ROCKET` | 9 | 46 `PIR_100` | 19 |
| 24 `SAR01` | 12 | 48 `OBR_100` | 27 |
| 25 `SAR02` | 13 | | |

## Damage numbers

`FightHelper.Damage` for `AttackHitCommand` (nothing before the map has loaded):

- Shows `damage` above the victim if the player has the hit point bubbles on. Colour 0; victim is the own ship: 1; attack type 10 (`REPAIR`): 2, with its sign.
  The colours are `hitpointColors` in `game.xml`. A damage of 0 is written as "miss", except for `REPAIR`.
- `attackType` 12 and 13 (rockets that steal shield) also draw the beam `AbsorbationBeamParticle`; 21 (`CANNON`) the hit `CannonHitEffect2D`/`3D` of `cannonType`.
- `strike` marks a critical hit.
- `AttackMissedCommand` writes "miss", but nothing for attack type 0 (`ROCKET`). `skillColorId` is the colour.
- `AttackHitNoLockCommand` also sets the maximum of hit points, shield and nano hull.
- On maps 13 to 16, 29 and 482 to 492 (`CrowdedCombatPreset`) only the bars of the ship are refreshed, not its name and icons.

## Abilities

An ability has up to four messages, and each draws something else. Which number does what (the ability numbers of the messages):

| Ability | Drawn by | Ended by |
|---|---|---|
| 1 Solace, 140 Solace Plus, 145 Hammerclaw Plus | `AbilityEffectActivationCommand`, which the client turns into `0\|n\|SD\|A` | `AbilityStopCommand` 1 and 140, not 145 |
| 2 Diminisher, 3 Spectrum, 4 Sentinel, 5 Venom, 6 Lightning | only `0\|n\|SD\|A` | `0\|n\|SD\|D`; `AbilityStopCommand` ends only 6 |
| 101 Healing beam, 104 shield beam | `AbilityEffectActivationCommand`; `AbilityStartCommand` only plays the sound | `AbilityStopCommand` |
| 102 Draw Fire | either of the two | `AbilityStopCommand`; `AbilityEffectDeActivationCommand` for the targets |
| 103 Ultimate Cloaking | either plays only sound 99. The cloak itself is `0\|n\|INV` | `AbilityStopCommand` makes the ship visible |
| 106 Target Marker | `AbilityEffectActivationCommand` | itself |
| 107 Travel Mode, 108 Protection | `AbilityEffectActivationCommand` | `AbilityStopCommand`; for 108 also `AbilityEffectDeActivationCommand` for the targets |
| 110 JAM-X, 146 JAM-X Creed | `AbilityStartCommand` | itself |
| 111 minimap | either, only for the own ship | `AbilityStopCommand` |
| 7, 105, 109, 156 | nothing. The healing pod is an object on the map, Fortify is modifier 8 | |

`0|n|SD|A|<skill>|...` (`EventAssemblySkills`). It draws at the unit and at each target:

| Skill | Class | Skill | Class |
|---|---|---|---|
| 1, 140 | `SolaceEffect2D`/`3D` (another look for the design `ship_solace-plus_design_solace-plus-striker`) | 4 | 2D: `SkillEffect2D`, 3D: `SentinelEffect3D` |
| 2 | `DiminischerEffect2D`/`3D` | 5 | `VenomEffect2D`/`3D` |
| 3 | `SpectrumEffect2D`/`3D` | 6 | `SpeedBuffEffect2D`/`3D` |

**Careful:** `SD` uses `PlayEffectOnce` (except Solace). While one ship on the map has the effect, the same skill of a second ship only refreshes the first.

## States: `VisualModifierCommand`

- `activated` true draws, false removes. `attribute`, `count` and `additionalAttribute` mean something else for each modifier: look at the row with `effects.py`.
- **The unit does not have to be there yet.** The client tries again every 0.5 s, up to 10 times, and then gives up without an error.
- The unit remembers its active modifiers (`Unit.ActiveVisualModifiers`), one of each number.
- Some numbers are passed on before the table: 6 is ability 107, 9 is ability 108, 15 is skill 4 (Sentinel), 16 skill 3, 18 and 19 skill 2, 20 and 21 skill 5,
  33 is `0|n|fx|start|INVINCIBILITY`, 64 shakes the camera. 25 changes the ship's look (type in `additionalAttribute`) and 75 only sends an event in the client.
- 39 does nothing, and neither do the other numbers in the list "No effect class" below the table.
- 126, 127, 129 and 130 (boss and sniper lasers) have IDs, but no code draws them. 128 fires `BezierRocketEffect` rockets.

## Effects that no message can start

These classes are complete, but only the client's own test windows (`UIAdminToolsSystem`, `UIEffectsPanelSystem`) make them. A patch could use them:
`DamageTrasferBeamEffect3D`, `LeechEffect3D`, `MimesisTurretOpenEffect2D`, `NoxiousNebulaEffect2D`/`3D`, `SelfRepairEffect3D`, `StreunerTurretOpenEffect2D`,
`StrikerSkillEffect2D`/`3D`, `TartarusPetDockAnimationEffect3D`, `ScatterLaserEffect2D`.

## Something is not drawn: where to look

1. Is the unit on the client's map, and is the number in the tables? "No effect class" means that no server message helps.
2. Which mode does the player use? Compare the 2D and the 3D class of the row.
3. Is it `PlayEffectOnce`, and does another ship already have it?
4. Does it come from `game.xml`? Then an unknown number gives a fallback look instead of an error.
5. Does the player's setting hide it (effects quality, hit point bubbles)?

## Tables

A class in the list **can** be drawn for this number; some need further conditions (friend or enemy, `attribute`, type of building).
"No effect class" does not mean "no effect": those values can play a sound, change a value or be passed on (above).

<!-- tables: tools/il2cpp/effects.py --write -->
### `VisualModifierCommand.modifier`

| Value | Name | Draws |
|---|---|---|
| 0 | `SPEED_BOOST` | `TartarusSpeedBoostEffect2D`/`3D` |
| 1 | `RAPID_FIRE` | `RapidFireEffect2D`/`3D` |
| 2 | `HOLOGRAM` | `HologramEffect2D`/`3D` |
| 3 | `SCRAMBLE` | `ScrambleEffect2D`/`3D` |
| 4 | `PHASE_OUT` | `PhaseOutEffect2D`/`3D` |
| 8 | `FORTIFY` | `FortifyEffect2D`/`3D` |
| 10 | `PROTECT_TARGET` | 2D: `ProtectedEffectView2D`; 3D: `ProtectedEffect3D` |
| 12 | `DRAW_FIRE_TARGET` | `MouseCursorChangeEffectParticle` in both |
| 22 | `SHIP_WARP` | `ShipWarpEffect2D`/`3D` |
| 23 | `NPC_INFILTRATOR` | `InvasionNpcEffectParticle` in both |
| 24 | `LEONOV_EFFECT` | `ShipGlowEffect2D`/`3D` |
| 26 | `GHOST_EFFECT` | `GhostNpcEffect2D`/`3D` |
| 27 | `MIRRORED_CONTROLS` | 2D: `MirroredControlsEffect2D`; 3D: `MirroredControllsEffect3D` |
| 28 | `STICKY_BOMB` | `StickyBombEffect2D`/`3D` |
| 29 | `GREEN_GLOW` | 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| 30 | `RED_GLOW` | 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| 32 | `EMERGENCY_REPAIR` | `EmergencyRepairEffect2D`/`3D` |
| 34 | `BATTLESTATION_DEFLECTOR` | `DeflectorShieldEffect2D`/`3D`, `TimerEffectParticle` in both |
| 35 | `BATTLESTATION_DOWNTIME_TIMER` | `TimerEffectParticle` in both |
| 36 | `BATTLESTATION_INSTALLING` | `ConstructingEffect2D`/`3D`, `ModuleInstallEffect2D`/`3D` |
| 37 | `BATTLESTATION_CONSTRUCTING` | `ConstructingEffect2D`/`3D` |
| 41 | `NPC_DECLOAK_ZONE` | `DecloakEffect2D`/`3D` |
| 43 | `POLARITY_POSITIVE` | `PolarityPositiveEffectParticle` in both |
| 44 | `POLARITY_NEGATIVE` | `PolarityNegativeEffectParticle` in both |
| 45 | `POLARITY_POWERUP` | `PolarityPowerupEffect2D`/`3D` |
| 46 | `WARP_POWERUP` | `WarpPowerupEffect2D`/`3D` |
| 47 | `STICKY_BOMB_EMPEROR` | `StickyBombEffect2D`/`3D` |
| 48 | `EMPEROR_LORDAKIUM_SPAWN` | `SpawnEffectWithFadeIn2D`/`3D` |
| 49 | `LORDAKIUM_HEAL` | 2D: `EmergencyRepairEffect2D` |
| 53 | `ICY_ROCKET_TARGET_RED` | 2D: `TargetEffect2D`; 3D: `MarkTargetEffect3D` |
| 54 | `ICY_ROCKET_TARGET_BLUE` | 2D: `TargetEffect2D`; 3D: `MarkTargetEffect3D` |
| 57 | `PLAGUE` | `PlagueEffect2D`/`3D` |
| 58 | `ARENA_CHAMPION_ICON` | `UbaChampionEffectParticle` in both |
| 59 | `ENERGY_LEECH_ARRAY` | 2D: `EnergyLeechTechEffect2D`; 3D: `TechEnergyLeechEffect3D` |
| 60 | `BATTLE_REPBOT` | `RepairRobotEffect2D`/`3D` |
| 61 | `BATTLE_REPBOT2` | `RepairRobotEffect2D`/`3D` |
| 62 | `FLASHLIGHT` | `FlashLightEffect2D` in both |
| 63 | `DISRUPTION` | `DisruptionEffect2D`/`3D` |
| 67 | `LASERS_CHARGED` | 3D: `ScatterLaserEffect3D` |
| 68 | `FX_SHIELD` | `SphereShieldEffect2D`/`3D` |
| 69 | `MAYHEM_WINNER_SPECIAL_EFFECT` | `MayhemWinnerEffect2D`/`3D` |
| 70 | `MAYHEM_RAMPAGE_SPECIAL_EFFECT` | 2D: `ShipGlowEffect2D`; 3D: `MayhemRageEffect3D` |
| 71 | `COUNTDOWN` | `TimerEffectParticle` in both |
| 72 | `TIMER_COUNTDOWN` | `TimerCountdownEffectParticle` in both |
| 73 | `EXPLOSIVE_CHARGING_BLOB` | `StickyBombEffect2D`/`3D` |
| 74 | `PARTICLE_BEAM` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| 76 | `RED_MERCENARY` | 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| 77 | `BLUE_MERCENARY` | 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| 78 | `KILL_STREAK` | `KillStreakActivationEffect2D`/`3D`, `KillStreakCloudEffect2D`/`3D`, `KillStreakTrailEffect2D`/`3D` |
| 79 | `PVP_PROTECTION` | `PvPProtectionEffect2D`/`3D` |
| 80 | `SHIELD_DISARRAY` | `ShieldDisarrayEffect2D`/`3D` |
| 81 | `REDIRECT` | `RedirectEffect2D`/`3D` |
| 82 | `DISTRIBUTED_DENIAL_OF_LASER` | 2D: `DdolEffect2D`; 3D: `DDOLEffect3D` |
| 83 | `SHIELD_LINK` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| 84 | `BERSERK` | `BerserkEffect2D`/`3D` |
| 85 | `REVENGE` | `RevengeEffect2D`/`3D` |
| 86 | `HP_LINK` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| 87 | `INCINERATE` | `IncinerateEffect2D`/`3D` |
| 88 | `VALENTINE_BUFF_GLOW` | `ValentineBuffEffect2D`/`3D` |
| 89 | `SKULL` | `SkullEffect2D`/`3D` |
| 90 | `COLLECTOR_BEAM` | `CollectorBeamEffect2D`/`3D` |
| 91 | `HEALING_GLOW` | `GlowingRingEffect2D`/`3D` |
| 93 | `SPREAD` | `MapObjectGlowRingEffect2D`/`3D`, `SpreadEffect2D`/`3D` |
| 94 | `CHARGESHOT` | `ChargeShotEffect2D`/`3D` |
| 95 | `SPEED_BURST` | `SpeedBurstEffect2D`/`3D` |
| 96 | `ANTI_MINE_TRANSIMITTER` | 2D: `AntiMineTransmitterEffect2D`; 3D: `AntiMineTransmittorEffect3D` |
| 97 | `SHIP_RED_GLOW` | `ShipGlowEffect2D`/`3D` |
| 98 | `SHIP_GREEN_GLOW` | `ShipGlowEffect2D`/`3D` |
| 99 | `ASSIMILATE` | `AssimilateEffect2D`/`3D` |
| 100 | `EMERGENCY_RESERVES` | `EmergencyReservesEffect2D`/`3D` |
| 101 | `KILL_STREAK_PROMETHEUS` | `KillStreakActivationEffect2D`/`3D`, `KillStreakCloudEffect2D`/`3D`, `KillStreakTrailEffect2D`/`3D` |
| 102 | `FROST_FIELD` | `FrostFieldEffect2D`/`3D` |
| 103 | `SELF_REVERSAL` | `ReversalSelfEffect2D`/`3D` |
| 104 | `ENEMY_REVERSAL` | `ReversalEnemyEffect2D`/`3D` |
| 105 | `PRISMATIC_ENDURANCE` | 2D: `SkillEffect2D`; 3D: `PrismaticEnduranceEffect3D` |
| 106 | `STOCKPILE` | 2D: `SkillEffect2D`; 3D: `StockpileEffect3D` |
| 107 | `HEAT_RELEASE` | `HeatReleaseEffect2D`/`3D` |
| 108 | `JAMX_CREED_DAMAGE` | 2D: `SkillEffect2D`; 3D: `JAMXCreedDamageEffect3D` |
| 109 | `JAMX_CREED_REVERSAL_IMMUNITY` | `JAMXCreedReversalImmunityEffectParticle` in both |
| 110 | `NEUTRALIZING_TARGET` | `NeutralizingTargetEffect2D`/`3D` |
| 111 | `VOLTAGE_LINK` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| 112 | `STUN` | 2D: `SkillEffect2D`; 3D: `StunEffect3D` |
| 113 | `VOLT_DISCHARGE` | 2D: `SkillEffect2D`; 3D: `VoltDischargeEffect3D` |
| 114 | `VOLT_BACKUP` | 2D: `SkillEffect2D`; 3D: `VoltBackupEffect3D` |
| 115 | `EMBRACING_GLOW` | `ShipGlowEffect2D`/`3D` |
| 117 | `PAYLOAD_PROTECTION_ZONE` | `MapObjectGlowRingEffect2D`/`3D`, `SpeedBuffEffect2D`/`3D`, `CrateHUDEffectParticle` in both |
| 118 | `FLUX_CRATE` | `SpeedBuffEffect2D`/`3D`, `CrateHUDEffectParticle` in both |
| 119 | `MIRE_CRATE` | `MapObjectGlowRingEffect2D`/`3D` |
| 120 | `MIRE_CRATE_TARGET` | `DiminischerEffect2D`/`3D`, `CrateHUDEffectParticle` in both |
| 121 | `WORLDBOSS_DAMAGING_ZONE_EFFECT` | `MapObjectGlowRingEffect2D`/`3D` |
| 122 | `WORLDBOSS_MISSILE_TELEGRAPH_EFFECT` | `WorldBossMissileTelegraphEffect2D`/`3D` |
| 123 | `TITLE_BUFF` | `GenericHUDIconEffectParticle` in both |
| 124 | `NOXIOUS_NEBULA` | `MapObjectGlowRingEffect2D`/`3D` |
| 125 | `HEIGHTENED_VALOUR` | `CrateHUDEffectParticle` in both |
| 131 | `RIPPER` | `RipperEffect2D`/`3D` |
| 132 | `LAST_STAND` | `LastStandEffect2D`/`3D` |
| 133 | `BOSS_ESCAPE` | `BossEscapeEffect2D`/`3D` |
| 134 | `BOSS_LASER_PREPARATION` | 2D: `BossLaserPreparationEffect2D`; 3D: `ChainboltEffect3D` |
| 135 | `BOSS_LASER_CHARGE` | `BossLaserChargeEffect2D`/`3D` |
| 136 | `BOSS_LASER_SHOT` | `BossLaserShotEffect2D`/`3D` |
| 137 | `BOSS_EMP_SHOCK` | `BossEmpShockEffect2D`/`3D` |
| 138 | `BOSS_ENERGY_BAY_ACTIVATE` | `BossEnergyBayActiveEffect2D`/`3D` |
| 139 | `BOSS_ENERGY_BAY_EMP` | `BossEnergyBayEmpEffect2D`/`3D`, `StandaloneParticle3D` in both |
| 140 | `BOSS_ENERGY_BAY_SHIELD_LINK` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| 141 | `BOSS_LEVELED_SHIELD` | `BossLeveledShieldEffect2D`/`3D` |
| 142 | `EXIT_AREA` | `EscapeZoneEffect2D`/`3D` |
| 143 | `SPOT_LIGHT` | `InvasionNpcEffectParticle` in both |
| 145 | `RAGE` | 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| 146 | `CANNON_SKILL_CORROSIVE` | `CannonCorrosiveSkillEffect2D`/`3D` |
| 147 | `CHSP_UP` | `ChargeShotUpEffect2D`/`3D` |
| 148 | `SPCP_UP` | `SuperchargeEffect2D`/`3D` |
| 149 | `CHSP_W_UP` | `ChargeShotUpEffect2D`/`3D` |
| 150 | `SPCP_W_UP` | `SuperchargeEffect2D`/`3D` |
| 151 | `DA_OUTER_ENEMY_01` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 152 | `DA_OUTER_FRIENDLY_01` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 153 | `DA_OUTER_ENEMY_02` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 154 | `DA_OUTER_FRIENDLY_02` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 155 | `DA_OUTER_ENEMY_03` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 156 | `DA_OUTER_FRIENDLY_03` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 157 | `GRAVITATIONAL_ANCHOR_ACTIVATE` | `GravitationalAnchorAttachedEffect2D`/`3D`, `GravitationalAnchorTransitionEffect2D`/`3D` |
| 158 | `EMPEROR_KRISTALLON_BOSS_P3_ICE` | `EmperorKristallonBossAnimationEffect2D`/`3D`, `EmperorKristallonBossEmpParticleEffect` in both |
| 159 | `EMPEROR_KRISTALLON_BOSS_P3_RIFT` | `EmperorKristallonBossAnimationEffect2D`/`3D`, `EmperorKristallonRiftWarningEffect2D`/`3D`, `EmperorKristallonRiftParticleEffect` in both |
| 160 | `RADIATION_GUIDE` | `RadiationGuideEffect2D`/`3D` |
| 161 | `DA_AFTERSHOCK_ENEMY` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 162 | `DA_AFTERSHOCK_FRIENDLY` | `DaOuterEnemyEffect2D`/`3D`, `DaOuterFriendlyEffect2D`/`3D`, `DaStartEffect2D`/`3D` |
| 163 | `CANNON_SKILL_AURUM` | `CannonAurumSkillEffect` in both |

No effect class: 5 `MIMESIS_HAS_SET`, 6 `TRAVEL_MODE`, 7 `HEALING_POD`, 9 `PROTECT_OWNER`, 11 `DRAW_FIRE_OWNER`, 13 `ULTIMATE_EMP_TARGET`,
14 `INACTIVE`, 15 `FORTRESS`, 16 `PRISMATIC_SHIELD`, 17 `PRISMATIC_REFLECTING`, 18 `WEAKEN_SHIELDS`, 19 `WEAKEN_SHIELDS_TARGET`, 20 `SINGULARITY`,
21 `SINGULARITY_TARGET`, 25 `CHANGE_SHIP_DESIGN`, 31 `GENERIC_GLOW`, 33 `INVINCIBILITY`, 38 `OWNS_BATTLESTATION`, 39 `BUFFZONE`,
40 `BLOCKED_ZONE_EXPLOSION`, 42 `LEGENDARY_NPC_NAME`, 50 `EMPEROR_SIBELON_BUFF`, 51 `EMPEROR_SIBELON_DEBUFF`, 52 `CAMERA_DRONES`, 55 `SHIP_SPAWN`,
56 `SHIP_DESPAWN`, 64 `CAMERA_SHAKE`, 65 `OVERRIDE_SHIP_MODEL`, 66 `DOCKING`, 75 `INVADER`, 92 `PULSING_HEALING_GLOW`, 116 `PULSING_RED_GLOW`,
126 `WORLDBOSS_CONTINUOUS_LASER_EFFECT`, 127 `SNIPED_LASER`, 128 `ROCKET_ATK_MINIONS`, 129 `M_ROCKET`, 130 `M_LASER`, 144 `SHOW_NUMBER`.

### `PlayVisualEffectCommand.visualEffect`

| Value | Name | Draws |
|---|---|---|
| 0 | `CPU_PLAGUE_CURE_WAS_USED` | `PlagueCureEffect2D`/`3D` |
| 1 | `PLAGUE_IMPACT` | `PyroEffect2D`/`3D` |
| 2 | `LONG_RANGE_LASER_ATTACK_PLAGUE` | `LongRangeLaser2D`/`3D` |
| 4 | `LEECH_ATTACK_PLAGUE` | 2D: `EmitterBeamEffectView2D`; 3D: `AbsorbShieldAndHpEffect3D` |
| 7 | `LEECH_ATTACK_SHIELD` | `ChargeShieldBeamEffect3D` in both |
| 8 | `CANNON_SKILL_THERMAL` | `CannonThermalSkillEffect2D`/`3D` |
| 9 | `CANNON_SKILL_ELECTRO` | `ChainboltEffect3D` in both |
| 10 | `SOLACE` | `SolaceEffect2D`/`3D` |
| 11 | `CHSP_SHOT` | `ChargeShotS12Effect2D`/`3D` |
| 12 | `CHSP_OUT_BREAK` | `ChargeShotOutbreakEffect2D`/`3D` |
| 13 | `CHSP_HIT` | `ChargeShotHitEffect2D`/`3D` |
| 14 | `CHSP_W_SHOT` | `ChargeShotS12Effect2D`/`3D` |
| 15 | `CHSP_W_OUT_BREAK` | `ChargeShotOutbreakEffect2D`/`3D` |
| 16 | `CHSP_W_HIT` | `ChargeShotHitEffect2D`/`3D` |
| 17 | `DA_SHOT_01` | `DaShotEffect2D`/`3D` |
| 18 | `DA_SHOT_02` | `DaShotEffect2D`/`3D` |
| 19 | `DA_SHOT_03` | `DaShotEffect2D`/`3D` |
| 20 | `GRAVITATIONAL_ANCHOR_SHOT` | `GravitationalAnchorShotEffect2D`/`3D` |

No effect class: 3 `NORMAL_LASER_ATTACK_PLAGUE`, 5 `SHIELD_LEECH`, 6 `PET_FRIENDLY_SACRIFICE_EXPLOSION`.

### `AbilityEffectActivationCommand.selectedAbilityId`

| Value | Name | Draws |
|---|---|---|
| 101 | `ShipAbilityAegisHealingBeam` | `HealBeamEffect3D` in both |
| 102 | `ShipAbilityCitadelDrawFire` | `DrawFireEffect2D`/`3D` |
| 104 | `ShipAbilityAegisShieldRecharge` | `ChargeShieldBeamEffect3D` in both |
| 106 | `ShipAbilitySpearheadMarkTarget` | `MarkedByReconEffect2D`/`3D` |
| 107 | `ShipAbilityCitadelTravelMode` | `SpeedBuffEffect2D`/`3D` |
| 108 | `ShipAbilityCitadelProtection` | `ProtectionEffectView2D`/`3D` |
| 1000 | `NpcAbilityHalloweenStickybomb` | `StickyBombEffect2D`/`3D` |
| 1001 | `NpcAbilityEmperorStickybomb` | `StickyBombEffect2D`/`3D` |

No effect class: 1 `ShipAbilitySolaceInstantHeal`, 2 `ShipAbilityDiminisherWeakenShields`, 3 `ShipAbilitySpectrumPrismaticShielding`,
4 `ShipAbilitySentinelFortress`, 5 `ShipAbilityVenomSingularity`, 6 `ShipAbilityLightningAfterburner`, 7 `ShipAbilitySpeedDebuff`,
103 `ShipAbilitySpearheadUltimateCloaking`, 105 `ShipAbilityAegisHealingPod`, 109 `ShipAbilityCitadelFortify`, 110 `ShipAbilitySpearheadJamx`,
111 `ShipAbilitySpearheadDoubleMinimapReveal`, 140 `ShipAbilitySolacePlusInstantHealPlus`, 145 `ShipAbilityHammerclawPlusInstantHeal`,
146 `ShipAbilitySpearheadPlusJamxCreed`, 156 `ShipAbilitySpectrumPlusReflecting`.

### `AbilityStartCommand.selectedAbilityId`

| Value | Name | Draws |
|---|---|---|
| 102 | `ShipAbilityCitadelDrawFire` | `DrawFireEffect2D`/`3D` |
| 110 | `ShipAbilitySpearheadJamx` | `EmpEffect2D`/`3D` |
| 146 | `ShipAbilitySpearheadPlusJamxCreed` | `EmpEffect2D`/`3D` |

No effect class: 1 `ShipAbilitySolaceInstantHeal`, 2 `ShipAbilityDiminisherWeakenShields`, 3 `ShipAbilitySpectrumPrismaticShielding`,
4 `ShipAbilitySentinelFortress`, 5 `ShipAbilityVenomSingularity`, 6 `ShipAbilityLightningAfterburner`, 7 `ShipAbilitySpeedDebuff`,
101 `ShipAbilityAegisHealingBeam`, 103 `ShipAbilitySpearheadUltimateCloaking`, 104 `ShipAbilityAegisShieldRecharge`,
105 `ShipAbilityAegisHealingPod`, 106 `ShipAbilitySpearheadMarkTarget`, 107 `ShipAbilityCitadelTravelMode`, 108 `ShipAbilityCitadelProtection`,
109 `ShipAbilityCitadelFortify`, 111 `ShipAbilitySpearheadDoubleMinimapReveal`, 140 `ShipAbilitySolacePlusInstantHealPlus`,
145 `ShipAbilityHammerclawPlusInstantHeal`, 156 `ShipAbilitySpectrumPlusReflecting`, 1000 `NpcAbilityHalloweenStickybomb`,
1001 `NpcAbilityEmperorStickybomb`.

### `0|n|<key>`

| Value | Draws |
|---|---|
| `A` | 2D: `TechShieldBackupEffect2D`; 3D: `ShieldBackupTech3D` |
| `BT` | `EmpEffect2D`/`3D` |
| `Despawn` | `SpawnEffect2D`/`3D` |
| `ECI` | 2D: `ChainBoltEffect2D`; 3D: `ChainboltEffect3D` |
| `EMP` | `EmpEffect2D`/`3D` |
| `GOPM` | `EmpEffect2D`/`3D` |
| `ISH` | `InstaShieldEffect2D`/`3D` |
| `KILL_COUNTER_VISUAL_PERK` | `KillCounterEffect2D` in both |
| `NNK` | `EmpEffect2D`/`3D` |
| `PMME` | `GlowingRingEffect2D`/`3D` |
| `PROMETHEUS_KILL_COUNTER_VISUAL_PERK` | `KillCounterEffect2D` in both |
| `SAB_SHOT` | `ChasingShotEffect2D`/`3D` |
| `SMB` | `PyroEffect2D`/`3D` |
| `Spawn` | `SpawnEffect2D`/`3D` |
| `fx` | `IcyCubeEffect2D`/`3D`; `InvincibilityEffect2D`/`3D`; `SkullEffect2D`/`3D`; `SlowDownEffect2D`/`3D`; `SpeedBuffEffect2D`/`3D`; 2D: `RageEffect2D`; 3D: `ShipGlowEffect3D` |
| `s` | `SpawnChildrenEffect2D`/`3D` |

No effect class: `BOOOM`, `EMAL`, `FWG`, `FWI`, `HEAL_RAY`, `INV`, `KSMSG`, `LSH`, `MAL`, `MIN`, `MSG`, `SCEKL`, `SCEL`, `SD`, `TX`, `USH`, `ctb`,
`d`, `e`, `fbo`, `isc`, `isi`, `isw`, `p`, `pvp`, `ssc`, `ssi`, `sss`, `t`, `trm`, `w`.

<!-- end of tables -->
