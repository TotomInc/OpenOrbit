# Values built into the client

Limits, formulas, timers and map IDs that are compiled into the client. No message changes them. If the server uses another value, the player sees
a wrong number, a button that stays grey, or an effect that ends too early. Checked against client **1.1.121**.

- **Level:** everything here was read in the machine code (**code**, see `README.md`). Nothing was tried in a running game for this list. *const* means
  that only the named constant was found: the compiler copies constants into the code that uses them, so its use is likely but not shown.
- **Numbers in bold** are checked by `tools/il2cpp/docs_check.py`: each has to be in the code, or in a constant, of a name in the same row.
- **Server** names our file for the same topic. "Same" means that its value was compared and fits.
- `Q` stands for `python tools/il2cpp/query.py`. Names are in the namespace `DarkOrbit`.

## Find more

| Question | Command |
|---|---|
| Who uses this number? | `Q number 482`, `Q number 0.12`; for small ones `Q number 9 --in=XenoResonator` |
| How does this method calculate? | `Q code UISkylabSystem.CheckTransportTime` |
| Which limits does this feature have? | `Q type ClanComponent`: constants are listed with their values |

Three traps:

- The compiler turns ranges and divisions into other numbers. `751 <= x <= 1000` becomes `x - 751 <= 249`, `x / 3600` a multiplication by a large
  number, and `x == 4` in a `switch` a jump table. If `number` finds nothing, search the constants of the class and read the method.
- Floats are often stored as whole numbers (`0x43af0000` is 350). `number` finds both forms.
- `UIAdminToolsSystem`, `UIEffectsPanelSystem`, `ClientDebugHelper` and the classes `Test...` are developer tools. Their values say nothing about the game.

To change a value there are three ways, in this order: make the server fit; send the finished text or number in a message if the window has a field for
it; patch the method (`plugin.md`). Patch the method that uses a constant, never the constant: its field does not exist at run time.

## Map IDs

| Maps | What the client does there | Where | Server |
|---|---|---|---|
| **13**, **14**, **15**, **16**, **29**, **482** to **492** | "Crowded" maps: of several moves of a unit in a frame only the last is played; hits refresh only the bars, not name and icons | `CrowdedCombatPreset.IsMapEnabled`, `CrowdedCombatPreset.Enabled` | `world.py` |
| **482** | World boss: drones of other players are hidden, whatever the setting says | `Settings.IsWorldBossMap`, `DroneComponentSystem.HandleListChanged` | `world_boss.py`: same |
| **483** to **492** | Nobody can be told apart: no clan tag, no company icon, all others in the enemy colour | `UnitDataComponentSystem.UpdateClan`, `UnitDataComponentSystem.UpdateIcons`, `UnitDataComponentSystem.GetNameColorID` | `vortex.py` (483): same |
| **483** to **492** | All others are red on the minimap, also members of the own clan | `ColorUtil.GetColorRelatedToHero` | |
| **473** to **481** | Starting the P.E.T. sets `Hero.PetState`; the client starts it again by itself after the next map has loaded | `UIPetSystem.StartBtnClick` | `map_links.py` keeps these closed |
| **494** to **508**, or "GG" in the map's name | Counts as a galaxy gate: `XMLComponent.GateMapIDs`, asked by `MapInfo.IsGalaxyMap` and `HangUpAI.IsGalaxyGate` | `MapsConfigPattern.Parse` | `data/maps-config.xml` |
| **42**, and **494** and higher | Without a resource key in the map list the picture is `map_<id>`; for the other maps it is `map_<name>` | `MapsConfigPattern.GetMapResKey` | |
| **202** | Sector control: ticket alarm and state requests run only here | `SectorControlComponent..ctor`, `SectorControlComponentSystem.Update` | `sector_control.py` |
| **93** | The auto mode stays inside **41,600** × **26,900**; on every other map inside **20,900** × **13,400** | `HangUpAI.IsOutsideSafeMapBounds` | |

A new map with an ID in one of these ranges gets that behaviour. A new gate map outside 494 to 508 needs "GG" in its name in `maps-config.xml`.

## Map size and movement

| What | Value | Where |
|---|---|---|
| Size of a map | **21,000** × **13,100**, times the scale factor of the map in `maps-config.xml` (1 if missing). There is no message for the size | `MapInfo.Init` |
| Zoom of the minimap | **3** to **11** | `MiniMapInfo.SetScaleFactor` |
| Own moves | At most one `MoveRequest` in **200** ms; a click in between is sent later, only the last one counts | `MoveHelper.QueueMoveRequest` |
| Coordinates in a `MoveRequest` | Shifted by up to 2 units so that a sum of coordinates can or cannot be divided by **3**. Bits above **8,388,607** can be set as a mark: remove them. Never compare with the exact point of the click | `MoveHelper.QueueMoveRequest` |
| Time of a move | **1.05** × the time in the message. Units therefore arrive a little later than the server thinks | `MoveComponentSystem.MoveToAsync` |
| Speed | `newSpeed` moves the ship, `displaySpeed` is only shown (`Hero.ShownSpeed`). They are independent | `AttributeShipSpeedUpdateCommandHandler.Handle` |
| "Closest enemy" | Aliens only, at most **350** units away | `UnitHelper.FindClosestUnit` |

## Units, names and warnings

| What | Value | Where | Server |
|---|---|---|---|
| Administrator | `dailyRank` **6000** in `ShipInitializationCommand` sets `Hero.Admin` | `UnitFactory.InitMyUnit` | `admin_mode.py`: same |
| Rank icon | Picture `rank<dailyRank>`, none for 0. A number without a picture shows an empty icon | `UnitDataComponentSystem.UpdateIcons` | `ranks.py` |
| Galaxy gate icon | A bit field: the lowest **7** bits are the rings that are shown | `UnitDataComponentSystem.UpdateIcons` | `galaxy_gates.py` |
| Reputation icon | Up to **750** bronze, to 1,000 bronze plus, to 1,500 silver, to 2,000 silver plus, to 2,500 gold, above gold plus. Negative: hidden. With an `SaeScore` from 0 up a stellar coin is shown instead | `UnitDataComponentSystem.UpdateIcons` | `galactic_strife.py` |
| Freighter | An NPC named exactly `-={EM Freighter}=-` is coloured as "same company" or "enemy" by its company | `UnitDataComponentSystem.GetNameColorID` | |
| Low hit points | Alarm when hit points are below **0.2** of the maximum, no repair robot runs and the setting for it is on | `BeaconCommandHandler.UpdateWarnings` | |
| Invincible | The unit has effect **16**. The auto mode does not attack it | `UnitHelper.IsInvincibility` | `status_effects.py` |
| Shield under fire | The shield flash of a laser hit is shown only if the client knows a shield above 0 (value **1005**) | `LaserComponentSystem.TargetShield` | |

`NumericComponent` keeps the values of a unit as whole numbers under the IDs of `NumericType`. The code sets a *base* ID (hit points 10011, maximum
10021, shield 10051 and 10061, nano hull 10111 and 10121); from it `NumericComponentSystem.Update` calculates the value that is shown: base ID / 10,
so 1001, 1002, 1005, 1006, 1011 and 1012. IDs from 10,000 up are parts of a sum. Formula: `((base + add) × (100 + pct) / 100 + finalAdd) × (100 + finalPct) / 100`.

## Formulas and prices

| What | Value | Where | Server |
|---|---|---|---|
| Points to the next level | Total for level L = **10,000** × 2^(L − 2). The user window calculates this itself | `UIUserSystem.GetNextLevelNeedExp` | `data/levels.json`: same |
| Discounts | The percentages of all active discounts are added, then price × (1 − sum / **100**). Not multiplied one after the other | `DiscountComponentSystem.GetAmountWithDiscount` | `upgrades.py` |
| Price in the shop | Unit price × amount, rounded to **2** decimals, a half away from zero | `UIShopSystem.CalculatePurchaseCost` | `shop.py` |
| Hangar slots | Credits: free, **10,000**, **1,000,000**. Uridium: **100**, **500**, **1,000**, **2,500**, **5,000**, **10,000**, **25,000** | `Hangar.Initialize` | not compared |
| Damage of a cannon in the tooltip | Catalog damage × (1 + `baseDamage` / **100**), without decimals. `baseDamage` comes in `extAttributes` | `TooltipPreparerFactory.GetCannonBaseDamage` | `shop.py` |
| Booster upgrade | Catalog bonus × (1 + level × bonus per level / **100**) | `ItemBuff.parseBOOSTER_UPGRADE` | `upgrades.py` |
| Xeno resonator | Bonus in basis points: 100 = 1 %. The window rejects a configuration with values above **10,000** | `XenoResonatorConfigState.Receive` | `resonator.py` |
| Skylab transport | **0.12** minutes (7.2 s) for each unit; half the amount counts with Premium. At least one minute is shown | `UISkylabSystem.CheckTransportTime` | `skylab.py`: same |
| Mileage market | Price × (1 − steps × `discountPerStep` / **100**). A price that is not a number shows **999,999** | `MileageMarketVo.GetDiscountedValue`, `MileageMarketVo..ctor` | `stores.py` |
| Short numbers | From **10,000** with "k", above **9,999,999** with "M", rest cut off | `TextHelper.AbbreviationReplacement` | |
| Change of company | **5,000** Uridium in the text of the window | `ClanSubViewCompany.InitUI` | `clan.py`: same |
| Application to a clan | **1,500** credits | `ClanSubViewPage.InitUI` | `clan.py`: same |

### Dispatch

`DispatchRetrieverDefinition.InitList` holds all 21 retrievers; the server names only the ID. `data/dispatch.json` was taken from this code.

| Series (IDs) | 01 | 02 | 03 | 04 | 05 | 06 |
|---|---|---|---|---|---|---|
| A ammo (1 to 6), B basic (7 to 12), R resource (13 to 18): hours | 3 | 6 | 6 | 9 | 12 | 12 |
| Fee of these: 200,000 credits for 01, then Uridium; from 03 on also a permit | 200,000 | 2,000 | 2,000 | 5,000 | 10,000 | 10,000 |
| H Hitac (19 to 21): hours | | | 5 | 7 | 9 | |
| Fee of these in Uridium, and a permit | | | 5,000 | 10,000 | 15,000 | |

### Galaxy gates

The gate window takes the totals from the code; the server sends only how many parts and waves are done.

| Gate | ID | Parts | Waves | Where |
|---|---|---|---|---|
| Alpha | **1** | **34** | **40** | `GalaxyGateComponent` |
| Beta | **2** | **48** | **40** | `GalaxyGateComponent` |
| Gamma | **3** | **82** | **40** | `GalaxyGateComponent` |
| Delta | **4** | **128** | **29** | `GalaxyGateComponent` |
| Epsilon | **5** | **99** | **30** | `GalaxyGateComponent` |
| Zeta | **6** | **111** | **46** | `GalaxyGateComponent` |
| Kappa | **7** | **120** | **29** | `GalaxyGateComponent` |
| Lambda | **8** | **45** | **21** | `GalaxyGateComponent` |
| Kronos | **12** | **21** | **50** | `GalaxyGateComponent` |
| Hades | **13** | **45** | **12** | `GalaxyGateComponent` |
| Streuner | **19** | **100** | **54** | `GalaxyGateComponent` |

`GalaxyGateComponentSystem.GetGateMaxPartsCount` and `GetGateTotalWaves` return these. For any other ID both return 1: a new gate needs a patch.
All part counts are the same in `data/gates.json`. A "wave" is a sub-wave (`sub_waves` in `galaxy_gates.py`).

## Limits of windows and texts

| What | Limit | Where | Server |
|---|---|---|---|
| Clan name, tag | **50** and **4** characters. Longer: the client shows the error and sends nothing | `ClanSubViewFound.FoundBtnClick` | `clan.py`: same |
| Clan description | **16,000** characters (*const*) | `ClanComponent.MaxFoundDes` | `clan.py`: 2,000, refused with a message |
| Clan lists | **20** entries on a page, **50** in the list of battles (*const*) | `ClanComponent.PageNum`, `ClanSubViewBattle.PageItemCount` | `clan.py` |
| Chat: input | **140** characters (*const*), and one message a second for each room | `UIChatSystem.MessageCharacterLimit` | `chat.py`: cuts at 500 |
| Chat: sending | More than **255** characters: "message too long" | `ChatComponentSystem.CheckAndHandleMessageLength`, `ChatComponentSystem.SendMessage` | |
| Chat: flood warning | Two messages within **500** ticks (0.05 ms, not ms): in practice never. The server has to do it | `ChatComponentSystem.CheckAndHandleFloodProtection` | `chat.py`: 8 in 10 s |
| Chat: history | **100** messages in a room, **3** whisper windows (*const*) | `ChatRoomVo.AddMessage`, `UIChatWhisper.MaxConversationCount` | |
| Pilot points | The window always says "of **50**", and exchange is off from 50 points on | `UIPilotSheetSystem.RefreshPointsUsed`, `UIPilotSheetSystem.SatisfyExchange` | `skill_tree.py`: same, setting can raise it |
| Season pass | Levels can be bought up to **90**; the buttons + and "max" stop there | `SeasonPassComponentSystem.SetCumulativeData`, `UISeasonPassSystem.RefreshUpViewCost` | `season.py` |
| Seprom in Skylab | Ore ID **14** (*const*) | `SkillTreeData.SepromOreId` | `skylab.py` |
| Quick slots | **10** in a bar (*const*) | `ItemMenuMenuInitialization.SLOTBAR_SLOTS_NUM` | `settings.py` |
| Hangar | **24** items on a page (*const*); the sale window has room for **27** (rows of 9) and grows from there | `UINewHangar.PageItemCount`, `UINewHangarSystem.SendSellItemList` | |
| Xeno resonator slots | Slot IDs 1 to **9** | `XenoResonatorEquipment.GetTargetSlotId` | `resonator.py` |
| Battle station | **10** modules (*const*) | `BattleStationVo.MaximumModules` | `cbs.py` |
| Sector control | Highest level **999** means "no upper limit" and is shown as ∞ | `UISectorControlSystem.UpdateUserLevel` | `sector_control.py` |
| Assembly | **9,999,999** in the amount field (*const*) | `AssemblyView.SPINBOX_DISPLAY_MAX` | `assembly.py` |
| Reroll, hyperforge | **10,000** at once | `RerollView..ctor`, `HyperforgeView..ctor` | `assembly.py` |
| Repair button | Text cut after **37** characters | `KillScreenComponentSystem.SetRepairButtonLabel` | |
| Sounds of others | **5** at the same time on crowded maps (*const*) | `CrowdedCombatAudioPolicy.MaxRemoteCombatSounds` | |

## Timers

| What | Time | Where | Server |
|---|---|---|---|
| Logout countdown | **20** s, **5** s with Premium or as administrator. Only a picture: the server closes the connection | `UILogoutSystem.ShowWindow` | `game.py`: 19.2 and 5 s, from a recording |
| `KeepAlive` | Every **15** s. `MouseClick` in it says whether the player clicked since the last answer | `PingComponentAwakeSystem.Awake` | `game.py` |
| Connection lost | Looks for the session every **499** ms. Without one the window opens, unless `Hero.IsKilled` is set | `PingComponentSystem.Update` | |
| Idle connection | **60,000** ms without data in one direction (*const*) | `NetThreadComponent.RecvMaxIdleTime`, `NetThreadComponent.SendMaxIdleTime` | `game.py` |
| Jump map | After opening it, a new request is possible only after **10** s | `UIMainCenterNewSystem.TryRequestJumpCpuSpaceMap` | `map_links.py` |
| Equipping an item | The hangar waits up to **15,000** ms for the answer | `HangarEquipmentMoveExtensions.TrySendEquipmentMove` | `shop.py` |
| Xeno resonator requests | **15,000** ms, then an error | `XenoResonatorConfigSystem.RequestXenoConfiguration`, `UIXenoResonatorSystem.ScheduleXenoResonatorTimeout` | `resonator.py` |
| Recall battle pass | **15,000** ms for view, mission, reward and purchase; pages of 10 | `UIRecallBattlePassSystem.ViewTimeoutMilliseconds` | `return_pass.py` |
| Captcha when sending mail | **30** s to load, **300** s to solve, **10** s for the answer (*const*) | `MailCaptchaWebView` | `mail.py` |
| Messages in the middle of the screen | **3** s, about hit points **7** s (*const*) | `UINotice` | |
| Cooldown on a quick slot | A cooldown up to **10,000** ms is redrawn every **0.2** s, everything else every second. Times come in ms | `ItemTimerVo..ctor` | `settings.py` |
| Sector control | Every **3** s a state request; every **5** s sound **121** while the own side has less than **0.05** of its tickets | `SectorControlComponentSystem.Update` | `sector_control.py` |
| Death window | Counts down by itself, once a second, from the value that the server sent | `KillScreenComponentSystem.UpdateTimer` | `world.py` |
| Camera zone | Looked up once a second, 3D only | `CameraComponentSystem.UpdateInZone` | |

Time in messages is not uniform. `TimeHelper.FormatTimestamp` adds seconds, `TimeHelper.UnixTimeStampToDateTime` adds milliseconds. The server clock
(`GameLoadingManager.NormalizeServerTimestamp`) takes both: below 1,000,000,000 it falls back to the clock of the PC, below 100,000,000,000 it counts as seconds,
above as milliseconds. A countdown that ends at once or never is often this mistake.

## Ranges and effects

The server decides who is hit. These numbers decide only what is drawn, so a server range that differs looks wrong.
How the effects are chosen: `combat-effects.md`.

| Effect | Value | Where |
|---|---|---|
| EMP, 2D | Range **455** (*const*) | `EmpEffect2D.ServerEmpRange` |
| Explosion of a Streuner rocket | **400** (*const*) | `PyroEffect.STREUNER_ROCKET_SERVER_EXPLOSION_RANGE` |
| Healing pod | Ring grows to **800** (*const*) | `HealingPodComponentSystem.RingEndDiamter` |
| Healing beam and self-repair, 3D | Not drawn beyond **820** (*const*) | `HealBeamEffect3D.MaxDist`, `SelfRepairEffect3D.MaxDist` |
| Chain bolt | Limited lightning up to **800** units, 1 s (*const*) | `ChainBoltEffect2D.LimitedLightningMaxDistance`, `ChainboltEffect3D.LimitedLightningMaxDistance` |
| Noxious nebula | Radius at least **200**, at least **5,000** ms (*const*) | `NoxiousNebulaEffect`, `NoxiousNebulaRadiusEffect` |
| Heat release | Radius at least **150** (*const*) | `HeatReleaseEffect.MinRadius` |
| Marked by recon | Ends after **1,500** ms | `MarkedByReconEffect..ctor` |
| Out of range | At most **5** markers for each kind (*const*). The distance is `maxRange` of the message | `OutOfRangeEffect2D.MaxMarkersPerType`, `OutOfRangeEffect3D.MaxMarkersPerType` |
| Rockets | Fly for 1 s, air strikes **0.3** s longer, whatever the distance is | `RocketComponentSystem.InitRocketCurve` |
| Laser salvo **4** | Hits **50** units before the target, others **100** | `LaserComponentSystem.InitBefore` |
| Radiation | Effect **285** at the own ship | `BeaconCommandHandler.UpdateWarnings` |

## The auto mode

`HangUpAI` plays by itself with ordinary requests, so its limits explain what the server receives.

| What | Value | Where |
|---|---|---|
| Buys laser ammunition | Below **1,000** rounds it buys **10,000** | `HangUpAI.HandleAutoBuy` |
| Buys rockets | Below **100** it buys **500**, for the launcher too | `HangUpAI.HandleAutoBuy` |
| Attack range | Taken as 415 at the start, search radius 1,000, chase up to 1,200 | `HangUpAI..ctor` |
| Range of enemy station modules | Laser **590**, **650**, **720**; rockets **900**, **780** | `HangUpAI.TryGetHostileBattleStationWeaponRange` |
| Distance to radiation, stations | **350** and **150** units (*const*) | `HangUpAI.RadiationSafetyMargin`, `HangUpAI.BattleStationSafetyMargin` |
| Uses a portal | From **10** units. It sends `MapAssetActivationRequest` and `JumpRequest` together | `HangUpAI.JumpToGalaxyNext` |
| Another player's alien | Left alone for **10** s after **2** hits within **2** s (*const*) | `HangUpAI.OtherPlayerAttackReservation`, `HangUpAI.OtherPlayerAttackConfirmationHits`, `HangUpAI.OtherPlayerAttackConfirmationWindow` |
| Collecting a box | Gives up if nothing starts within **3** s (*const*) | `HangUpAI.PickupStartAcknowledgementTimeout` |

## Data tables in the code

Too long to list here; `Q type <Class>` prints them. Where our server needs one, it has a copy, which a client update can make wrong.

| Table | Class | Copy |
|---|---|---|
| Items: damage, prices, bonuses, upgrade costs | `Ammunition`, `Booster`, `Equipment`, `Module`, `Ship`, `Resource`, `Upgrade` (`Initialize`) | `data/client_items.json` |
| Recipes and what disassembly returns | `Recipe`, `Disassemble` | `data/recipes.json` |
| Achievements | `AchievementList` | `data/achievements.json` |
| Pilot skills and their order | `SkillTreeData` | `data/skills.json` |
| IDs of windows, sounds, effects | `WindowId`, `AudioDefine`, `EffectIDList` | |
| IDs of abilities, rockets, drone formations | `GameDefine`, `RocketPattern`, `DroneFormation` | `ship_ability.py`, `player_combat.py` |
| IDs of ammunition won in gates | `AmmoOutputVo`, `OutputVo` | `galaxy_gates.py` |
| Type of a zone → colour and fill | `PoiZoneStyle` | `map_layout.py` |
| Kinds of stations, boxes and beacons on a map | `AssetTypeModule`, `MapInfoComponent.AssetType2PatternID` | `map_layout.py` |

## Add to this list

One table row: what, the value (bold if it is a number in the code), `Class.Method`, and our file with "same" if you compared it. Then run
`tools/il2cpp/docs_check.py`. Leave out sizes and positions of windows, colours and animation times, unless a player reported them.
