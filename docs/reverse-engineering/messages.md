# Messages the client understands

Checked against client **1.1.121**. Before you make the server send something, check here that the client does anything with it.

## How a message is handled

`MessageDispatcherComponentHelper.InitHandlers` registers one handler per message class (605). The client calls its `Handle`; for every
other message it does nothing, and says nothing. There is no link between a request and its answer: a window waits for a
message of a certain class, whoever sent it.

- `FooCommand` → `FooCommandHandler.Handle`. Upper case can change: `POI` → `Poi`, `CTB` → `Ctb`, `LM` → `Lm`.
- Some leave out `Command` or `Module`: `QuestListHandler` and eight other `Quest...` ones, `GameplaySettingsHandler`,
  `AudioSettingsHandler`, `QuestSettingsHandler`, `KillScreenOptionHandler`,
  `ShipDeselectionHandler`, `AttackHitAssetHandler`, `AssetRemoveHandler`, `LmCollectResourcesHandler`, `RemoveCollectableHandler`,
  `LogMessageHandler`, `InventoryItemRemovedHandler`, `CommandCenterInfoHandler`, `ShipUpgradeModuleUpdateHandler`, `EnergyUpdateHandler`,
  `UserInventoryHandler`. Misspelt: `QuestPriviligeHandler` and `AutopilotlnfoCommandHandler` (with a small L).
- Really different: `TeamDeathMatchOverviewCommand` → `TeamDeathMatchLobbyWindowUpdateMatchCommandHandler`,
  `EvoucherHistoryListCommand` → `VoucherHistoryListCommandHandler`, `EventUnityClientRewardQuestCommand` →
  `EventNewInstanceQuestCommandHandler`.
- If a name does not fit: `query.py outline MessageDispatcherComponentHelper.InitHandlers | grep -B4 "FooCommand>"`. The handler's class is in
  the `type` line above the `Register<...FooCommand>` line.

## Sending these has no effect

**The handler exists but is empty** (85; ending `Command` left out):

`ActivationZoneStatus`, `ArenaStatus`, `ArenaSurvivorsUpdate`, `AutopilotInfoSave`, `ClanApplyInfoList`, `ClanMemberList`,
`ClanMessageList`, `ClanNewsList`, `ClanRankList`, `ClanReportAdmin`, `ClanTest`, `ClearClan`, `ClearMarkers`, `CountdownStatus`,
`CountdownStatusCloseWindow`, `DelClan`, `DeleteClanApply`, `DesignSetUpdate`, `DominationFactionInfluenceUpdate`,
`EpicFightMessage`, `EternalGateBoosterInfo`, `EternalGateInfo`, `EternalGateKeyInfo`, `EternalGateRankInfo`,
`EternalGateSkillPointInfo`, `EternalGateWaveInfo`, `EventProgressInfo`, `EventProgressUpdate`, `ExpeditionSelectShip`,
`FactionInfluenceUpdate`, `GetNamFlag`, `HealBeam`, `HuntEventNotification`, `HuntEventRankingPointsUpdate`, `HuntInfo`,
`HuntReward`, `JackpotArenaMatchResult`, `JumpToServer`, `KillUiCloseMessage`, `KillUiFullMessage`, `KillUiInfoMessage`,
`MapAssetIconAddHighlight`, `MapAssetIconRemoveHighlight`, `MarkRange`, `MemberDestruction`, `MemberJump`, `NewQuestsAvailable`,
`NpcUndock`, `POIVisualModifier`, `PageRefresh`, `PetHarvestEffect`, `PlaySound`, `PlayerInfluenceUpdate`, `PlutusStatus`,
`ShipBoostEventBoostInfo`, `ShipBoostEventUpdateInfo`, `ShipDesignAdded`, `ShipWarpCanceled`, `ShipWarpModule`,
`SpacePlagueBossSummoningProgress`, `SpacePlagueInfectionStatus`, `SpacePlagueRatingStatus`, `SpacePlagueStatus`,
`StopCapsuleCollect`, `TdmResult`, `TieredArenaEventInfo`, `TieredArenaEventReputationUpdate`, `TieredArenaEventScheduleInfo`,
`TieredArenaEventSelfReputationUpdate`, `TieredArenaEventTierUpdate`, `TrainingArenaPerformanceEntry`,
`TrainingArenaPerformanceInfo`, `TrainingArenaRankInfo`, `TrainingArenaSeasonInfo`, `TrainingArenaSeasonRewardEntry`,
`TrainingGroundFightInfo`, `TrainingGroundPlayerCombatStatusInfo`, `TrainingGroundRemainingTimeToTimeout`,
`TrainingGroundRoundInfo`, `TrainingGroundStatus`, `WarGameInitLobby`, `WarGameLobbyStatusModule`, `WarGameScoreUpdate`,
`WarGameStatusUpdate`, `WarGameTeamCountUpdate`

**No handler, and not part of another message** (126; ending `Command` left out). Many are the modern form of something the client still
does through the old text protocol: use that (`legacy-protocol.md`). Not proven for `ContactFriendInfo`, `ContactInvitationInfo` and the `UserMessage...`
ones, which may be used as subclasses of a registered message.

`AbilityStatusFull`, `AchievementEarned`, `AchievementEnd`, `AchievementValue`, `AdvertisementViable`, `AmmunitionBuy`,
`AmmunitionEmpty`, `AmmunitionFallback`, `AmmunitionPrizeInfo`, `ArmoryUnlockClaim`, `AttackRocket`, `AttributeConfigCountUpdate`,
`AttributeCreditsUpdate`, `AttributeHitpointUpdate`, `AttributeLevelUpUpdate`, `AttributeSkillRepairUpdate`,
`AttributeSpaceUpdate`, `AuctionTest`, `CPUInfoAim`, `CPUInfoAutoRocket`, `CPUInfoAutoRocketLauncher`, `CPUInfoCloak`,
`CPUInfoHomeJump`, `CPUInfoTradeDrone`, `ClientLoggedIn`, `CollectionBeamStart`, `CollectionBeamStop`, `ContactFriendInfo`,
`ContactInvitationInfo`, `CooldownReached`, `CooldownStarted`, `DebuggingServerShipPosition`, `DroneFormationAvailableFormations`,
`DroneRemoved`, `EndEventSummaryScore`, `EternalGateSelection`, `EventANewHopeStatus`, `EventQuestCompleted`,
`EventReturnOfHeroStatus`, `ExpeditionJumpTargetLevel`, `ExtraInfo`, `Heal`, `InventoryItemModify`, `JumpCPUPowerupStatus`,
`JumpCPUSelect`, `JumpCPUUpdate`, `JumpDenied`, `LMBoxCollectionCancelled`, `LMCollectAmmunition`, `LMCollectBankingMultiplier`,
`LMCollectCredits`, `LMCollectExperiencePoints`, `LMCollectHonorPoints`, `LMCollectLogFiles`, `LMCollectUridium`,
`LMColletJackpot`, `LMDiscountInfo`, `LMGGEnergyCollected`, `LMInvisibilityDetectorInfo`, `LMItemCollected`, `LMLootCollected`,
`LMMineExploded`, `LockAttributeItemReroll`, `LoginError`, `Logout`, `MapChanged`, `MapEventAttackedObjectOwned`,
`MapEventAttackedObjectReleased`, `MapEventCloakState`, `MapEventDroneInfo`, `MapEventEMPActivation`, `MapEventEnemyWarning`,
`MapEventInstashieldActivation`, `MapEventMapTitleUpdate`, `MapEventSetShipAttackable`, `MapEventSmartbombExplosion`,
`MapEventTitleUpdate`, `MarkPosition`, `MenuItemToolTipReplacement`, `MessageMapEvent`, `ModuleStatusUpdate`, `NameChange`,
`NotifyNewDiplo`, `NotifyNewDiploReq`, `PerformanceTrackingGet`, `PlayerQueueAlreadyRegistered`, `PlayerQueueRegistration`,
`PopupErrorMessage`, `QuestListRemove`, `QuestListUpdate`, `SeasonPassRefreshCount`, `SettingSet`, `SettingsOldFlash`,
`ShipSpawnChildSwarm`, `SpotLightPosition`, `TechActivation`, `TechDeactivation`, `TechStatus`, `TradeReply`,
`TrainingGroundConfirmationStatus`, `TrainingGroundFightStatus`, `TrainingGroundLookingForOpponentStatus`,
`TrainingGroundPreparingForFightStatus`, `TrainingGroundRegistrationStatus`, `TrainingGroundRegistrationUnavailableLowGearScore`,
`TrainingGroundRegistrationUnavailableStatus`, `TrainingGroundSummingUpStatus`, `UIArrow`, `UIButtonAction`,
`UICamLockToCoordinates`, `UICamLockToHero`, `UICamLockToShip`, `UILayerAdvertisement`, `UIMinimapMarker`, `UIMinimapNoise`,
`UIWindowAction`, `UIWindowBlockMode`, `UIWindowCreate`, `UIWindowDestroy`, `UIWindowSettings`, `UserMessageAuctionInfo`,
`UserMessageClanInfo`, `UserMessageInfo`, `UserMessageInfoInfo`, `UserMessageLoot`, `UserMessageSystemInfo`

A message in these lists can still be needed inside another one: `ClanMemberListCommand` is also a field of `ApplyAcceptCommand`.

### What works instead

The ones that our server sends as a message of their own, with what the client does react to:

| Ignored | What the client reacts to |
|---|---|
| `GetNamFlagCommand` | `UpdateNamFIagCommand` with `success` (`windows.md`, Auction). **Visible**: the saved "mail me" setting is not shown |
| `ShipWarpCanceledCommand` | A log line (`0\|A\|STM\|msg_swblocked`). There is no other sign of a cancelled warp, so never send this one alone |
| `StopCapsuleCollectCommand` | Nothing found. What ends the beam of `StartCapsuleCollectCommand` early was not followed; its `timer` is passed to the effect |
| `ShipDesignAddedCommand` | `HangarShipsCommand` for the hangar, `0\|LM\|ST\|LOT\|...` for the log |
| `EventQuestCompletedCommand`, `ArmoryUnlockClaimCommand` | The state of the window, sent again (`EventUnityClientRewardQuestCommand`, `ArmoryUnlockInfoCommand`) |
| `LockAttributeItemRerollCommand` | `LockAttributeItemListCommand` and the changed item |
| `UserMessageLootCommand` | The page of the mailbox again (`UserMessageInboxListCommand`) |
| `ClearClanCommand`, `DelClanCommand` | `DeleteClanCommand`, `LoginInitClanCommand` without a clan, `ClanTagChangedCommand` |
| `ClanNewsListCommand` and the other clan lists | `LoginInitClanCommand` with the whole clan. The client never asks for the lists either |
| `JumpToServerCommand`, `AutopilotInfoSaveCommand`, `AuctionTestCommand` | Not needed: the new map comes with `ShipInitializationCommand`; the other two have no visible answer |

Except for `GetNamFlagCommand` and `StopCapsuleCollectCommand`, the server already sends the working message as well (read in the server's code; one branch
of `ship_warp.py` differs: a warp that fails because the ship cannot be activated ends without any message).

## Requests the client never sends

Nothing in the client creates these (44 of 325 request classes), so a server handler for one is never called by this client:

`ActivationRequest`, `ActivationStatedRequest`, `AmmunitionBuyRequest`, `ArenaMatchEndRequest`, `AssemblyRecipeSelectRequest`,
`AuctionTestRequest`, `BlackListAddRequest`, `BlackListDeleteRequest`, `ClanApplyInfoListRequest`, `ClanMemberListRequest`,
`ClanNewsListRequest`, `ClanRankListRequest`, `ClanReportAdminRequest`, `ConfigChangeRequest`, `DailyLoginRewardDayRequest`,
`DelClanRequest`, `DeleteClanApplyRequest`, `DropRequest`, `EchoRequest`, `EternalGateChooseOptionRequest`,
`EventProgressCollectRequest`, `EventProgressResetRequest`, `GroupMemberSelectRequest`, `HuntRewardRequest`,
`JumpCPUSelectRequest`, `JumpCPUUpdateRequest`, `LogBoxInformationRequest`, `OfferRequest`, `PerformanceTrackingSendInfoRequest`,
`QuestGiverWindowClosedRequest`, `SettingRemoveRequest`, `SettingSetRequest`, `SummonNPCRequest`, `TechActivationRequest`,
`TrainingGroundCancelRequest`, `TrainingGroundConfirmRequest`, `TrainingGroundSignUpRequest`, `UIWindowNextPageRequest`,
`UIWindowSettingsRequest`, `UIWindowUpdateRequest`, `WarGameExitRequest`, `WarGameInitLobbyRequest`, `WarGameJoinRequest`,
`WarGameLeaveQueueRequest`

Which method sends a request: `query.py uses FooRequest`.

## The old text protocol

Lines like `0|A|HL|...` in a `LegacyModule` do much of what the ignored messages above were meant for. Every key with its parts, and the keys that do
nothing: `legacy-protocol.md`.
