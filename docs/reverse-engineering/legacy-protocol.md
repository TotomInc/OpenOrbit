# The old text protocol

Lines such as `0|A|HL|...` are left over from the Flash client and still in full use. Checked against client **1.1.121**. Level **code**: read in the
machine code; what the server sends in an official recording is noted in `server/legacy_protocol.py` and next to each use.

A line travels in the field `message` of a `LegacyModule`, in both directions. The server sends one with `legacy(...)`. `LegacyModuleHandler` passes it to
`NetConnectionHelper.OnData`, which splits it at `|`. Tool: `python tools/il2cpp/legacy.py` lists the keys, `legacy.py 'n|SMB'` shows who reads one.

## How to read the tables

- Parts are counted from 0: in `0|n|SMB|<unit>` the unit is part 3. `<...>` has to be there, `[<...>]` can be left out.
- **Too few parts throw an exception**, and the rest of the line has no effect. Send empty parts (`0|n|MSG|1|1|key|`) rather than none. More parts do no harm.
- Numbers are read with `SafeParser`: text that is not a number becomes 0, without an error. `<unit>` is a user or NPC ID, `<hash>` the hash of a box or mine.
- A line for a unit that the client does not know (yet) is ignored without a trace. Send the unit first.
- An unknown key gives an error line in the client's log and nothing else, so the plugin's own keys (`OOS`, `OOR`, `OOU`) do no harm without the plugin.
- `docs_check.py` compares the keys and the number of parts in this file with the client. It cannot check the meaning.

## First key

| Line | What the client does |
|---|---|
| `0\|A\|...`, `0\|n\|...`, `0\|LM\|...` | Tables below. `0\|TX\|...` is read like `0\|n\|...`, `0\|y\|CRE\|...` like `0\|LM\|ST\|CRE\|...` |
| `0\|SD\|...` | As `0\|n\|SD\|...`, but the parts are not moved up: `0\|SD\|A\|x\|<effect>\|...`. Use the form with `n` |
| `0\|S\|CFG\|<1 or 2>` | The ship configuration that is shown as active |
| `0\|v\|<attacker>\|<target>\|<H or M>\|<rocket>\|[<smoke>]\|[<1 homing>]` | A rocket flies. `H` hits, anything else misses. Rocket 200 has its own effect. Both units have to be known |
| `0\|RL\|S\|<launcher>\|<rocket>\|<loaded>` | State of the rocket launcher, with the loading sound. Launcher 1 holds 3 rockets, 2 holds 5. `s` is the same |
| `0\|RL\|A\|<attacker>\|<target>\|<number>\|<rocket>\|<M or other>` | A salvo of the launcher; `M` misses. `a` is the same |
| `0\|W\|<L or R>\|[<free>]\|[<1>]` | Out of laser ammunition or rockets, only with a target. With 1 as last part: "choose another type"; without: "buy new" |
| `0\|5\|o\|<b or r>\|<item>\|<count>` | "Bought" for ammunition (`b`) or rockets (`r`) |
| `0\|5\|f\|<F or S>\|[<U or C>]` | Purchase failed: `S` no space, `F\|U` no Uridium, `F\|C` no credits |
| `0\|k\|<level>` | Portal refused, level too low (`jumplevelfalse`) |
| `0\|t` | Logout cancelled: closes the window, writes `logoutbreak` |
| `0\|l` | Logout done: the client closes the connection |
| `0\|i\|<map>`, `0\|U\|<map>` | Map change: `i` sends `ChannelCloseRequest` first, `U` plays the jump sound. Then the client connects again |
| `0\|z` | The map counts as not loaded |
| `0\|2\|<hash>`, `0\|q\|<hash>` | Remove a box |
| `0\|7` | Closes the waiting jump map and asks for a new list (`JCPU\|GET`) |
| `0\|PET\|<text key>`, `0\|PET\|<A, G or E>\|<text>` | Only a line in the log with that text (for the second form the key is `A-<text>`) and sound 73. All else about the P.E.T. comes in messages |
| `0\|UI\|MM\|SM\|<name>\|<x>\|<y>\|<count>\|[<red>]` | Marker on the minimap. `NOISE` instead of `SM` does nothing |
| `0\|UI\|MM\|HM\|<name>` | Removes the marker |
| `0\|UI\|W\|MAW\|<window>\|[<window>...]` | Opens windows, by the ID of their menu entry |
| `ERR\|<1, 2, ...>`, `KIK` | **Without** the `0\|` in front. Login errors; "not logged in" and "logged in twice" disconnect with a message. `KIK` does nothing |

No effect: `0|h`, `0|f`, `0|4`, `0|s` (a log line), `0|CSS`, `0|9|ini` (a log line), `0|UI|AR`, `0|UI|B`, and every `0|UI|W` other than `MAW`, also the
`0|UI|W|MIW|ore_trade` that the official server sends after a sale.

## `0|A|`: values and log lines

After **every** known key the client also draws the own ship's name again and tells the windows to refresh.

| Line | What the client does |
|---|---|
| `0\|A\|STD\|<text>` | The text itself in the log |
| `0\|A\|STM\|<key>\|[<value or placeholder>]\|[<value>...]` | A text by its key. One more part: it replaces `%!`. Two or more: pairs of placeholder and value, `%COUNT%\|5`. Some keys that begin with `jump_cpu_` and `jumpgate_failed_` also play sound 29 |
| `0\|A\|CSTM\|<key>\|<category>` | A text by its key from one category of texts; -1 searches all |
| `0\|A\|C\|<credits>\|<uridium>` | Sets both amounts |
| `0\|A\|EP\|<points>` | Sets the experience points |
| `0\|A\|LUP\|<level>\|<points to the next>` | Level up: sets the level, two log lines (the second only above 0), effect |
| `0\|A\|c\|<space>` | `Hero.MaxCargo` |
| `0\|A\|CC\|<1 or 2>` | As `0\|S\|CFG` |
| `0\|A\|JV\|<number>` | Jump vouchers, and the jump map is drawn again |
| `0\|A\|HL\|<healer>\|<unit>\|<HPT or SHD>\|<new value>\|<amount>` | Sets hit points or shield of the unit and shows the amount above it. The healer is not read |
| `0\|A\|SHS\|<1 or 0>\|<design>\|<level>` | Shield skill of the own ship on or off. The last part has to be a part, but is not used |
| `0\|A\|SLA\|<mode>\|<unit>\|[<seconds>]` | Collection beam from the unit; mode 1 is the P.E.T. (other sound). With seconds: a countdown, without: 1 s and no countdown |
| `0\|A\|SLC` | "Collection canceled", and the beam ends |
| `0\|A\|ACG\|<achievement>\|[<count>]\|[<text>]` | Effect "achievement earned" at the own ship. Ignored before the map has loaded: do not send it with the login |
| `0\|A\|JCPU\|I\|<price>\|[<map;map;>]\|[<price>]\|[<map;map;>...]` | Jump map: pairs of price and maps, a `;` after each map. Price -1: level too low, -2: not enough Uridium. The client marks pirate and enemy maps itself |
| `0\|A\|JCPU\|C\|<map>\|<price>\|<1 allowed>` | Answer to the choice of a map |
| `0\|A\|JCPU\|S\|<seconds>\|<map>` | Jump begins: locks the controls. Seconds -1: cancelled, unlocks them |
| `0\|A\|VERSION\|<text>` | "Server Version: ..." in the log |
| `0\|A\|REP\|<payment>\|<detail>` | Stored in `Hero.RepairInfo`, which nothing shows: the kill screen has its own messages |
| `0\|A\|HSGU\|<time>\|<wave>\|<points>` | Stored for a high-score gate, shown nowhere |
| `0\|A\|SCE\|<lives>\|<max. lives>\|<combo>\|<max. combo>\|<timer>\|<max. timer>\|<points>` | Stored for a score event, shown nowhere |

`0|A|<key>|<number>` sets the number of booty keys:

| Key | Booty key | Key | Booty key | Key | Booty key |
|---|---|---|---|---|---|
| `0\|A\|BK\|<n>` | the normal one | `0\|A\|BKB\|<n>` | blue | `0\|A\|BKR\|<n>` | red |
| `0\|A\|BKS\|<n>` | silver | `0\|A\|BKBB\|<n>` | black | `0\|A\|BKA\|<n>` | Astral |
| `0\|A\|BKAP\|<n>` | Astral Prime | `0\|A\|BKAPO\|<n>` | `Hero.BootyKeysBKAPOAmount` | `0\|A\|BKE\|<n>` | Empyrian |
| `0\|A\|BKL\|<n>` | Lucent | `0\|A\|BKLL\|<n>` | Laurel | `0\|A\|BKM\|<n>` | Masque |
| `0\|A\|BKP\|<n>` | Prosperous | `0\|A\|BKPG\|<n>` | Perseus | `0\|A\|BKPR\|<n>` | Prometheus |
| `0\|A\|BKBLC\|<n>` | Blacklight Cipher | `0\|A\|BKBLD\|<n>` | Blacklight Decoder | `0\|A\|BKEB\|<n>` | Echo blue |
| `0\|A\|BKEG\|<n>` | Echo green | `0\|A\|BKEP\|<n>` | Echo purple | `0\|A\|BKER\|<n>` | Echo red |
| `0\|A\|BKRET\|<n>` | accepted, stored nowhere | | | | |

No effect (known, but nothing is read): `0|A|DCH`, `0|A|RCD`, `0|A|HSGS`, `0|A|KSCE`, `0|A|SHD`, `0|A|SON`, `0|A|IOLOG`, `0|A|v`. The shield comes in
`AttributeShieldUpdateCommand`.

## `0|n|`: things on the map

| Line | What the client does |
|---|---|
| `0\|n\|d\|<unit>\|<formation>\|[<type>\|<level>\|<design>\|<look>...]` | Drones of a player, four parts for each drone. If the number of parts after the unit can be divided by 4, the client takes it as a line **without** a formation |
| `0\|n\|INV\|<unit>\|<1 or 0>` | Cloaked or visible |
| `0\|n\|t\|<unit>\|<not read>\|<title key>` | Title above the name |
| `0\|n\|trm\|<unit>` | No title |
| `0\|n\|w\|<number>` | Enemies near (threat display on the minimap) |
| `0\|n\|EMAL\|<seconds>` | Interference on the minimap. Has to be a number: read without `SafeParser` |
| `0\|n\|pvp\|<unit>\|<1 or 0>` | Only a log line: above 0 the cease-fire with this player is over |
| `0\|n\|MAL\|<SET or REM>\|<unit>` | Only a log line, only for the own ship: weapons damaged, repaired |
| `0\|n\|MSG\|<place>\|<kind>\|<key>\|<replacements>` | A text. Place 3 with a kind other than 1: large on the screen; all else in the log. The key can be `category:key`. Replacements: `[{w:%X%,v:5}]` or empty, but the part has to be there |
| `0\|n\|KSMSG\|<key>` | Only the voice of a kill streak: `epic_msg_killstreak_` with `triplekill`, `unstoppable`, `godlike` or `likeaboss`. **Any other key throws an exception.** The text needs `0\|A\|STM` |
| `0\|n\|fbo\|<booster>\|<hours>` | Log line "booster found" |
| `0\|n\|SMB\|<unit>` | Smart bomb |
| `0\|n\|ISH\|<unit>` | Insta-shield |
| `0\|n\|EMP\|<unit>`, `0\|n\|GOPM\|<unit>` | EMP wave (`GOPM` looks the same) |
| `0\|n\|BT\|<unit>`, `0\|n\|NNK\|<unit>` | The same effect class with the look `burning_trail` or `nuke` |
| `0\|n\|PMME\|<unit>` | Glowing ring (P.E.T. mega mine) |
| `0\|n\|BOOOM\|<unit>` | Only sound 75 |
| `0\|n\|MIN\|<hash>` | A mine explodes and disappears |
| `0\|n\|FWI\|<hash>` | A firework box goes off and disappears |
| `0\|n\|FWG\|[<hash>...]` | The same for several |
| `0\|n\|A\|<not read>\|<SBU or SBU2>\|<unit>` | Shield backup |
| `0\|n\|ECI\|<kind>\|<attacker>\|<target>\|[<target>...]` | Chain lightning; kind 2 has the look of Voltage Link, all others that of the chain impulse |
| `0\|n\|SAB_SHOT\|<attacker>\|<target>` | Shield-stealing shot |
| `0\|n\|fx\|<start or end>\|<effect>\|<unit>` | `RAGE`, `SABOTEUR_DEBUFF` (slower), `ICY_CUBE` (frozen), `SPEED_BUFF`, `SKULL`, `INVINCIBILITY`, `RESPAWN_PROTECTION` (looks the same), and `KAM` (only sound 75, only with `start`) |
| `0\|n\|s\|[<start or end>]\|[<unit>]` | Cubikon opens or closes. With only the unit after `s` it opens |
| `0\|n\|Spawn\|<x>\|<y>`, `0\|n\|Despawn\|<x>\|<y>`, `0\|n\|Spawn\|<unit>` | Jump effect at a place or at a unit (the same for both keys). Any other number of parts: nothing |
| `0\|n\|SD\|A\|<skill>\|<permanent>\|<unit>\|[<target>...]` | Ship skill begins. Without a target it is shown at the unit |
| `0\|n\|SD\|D\|<skill>\|<unit>\|[<target>...]` | Ship skill ends. **One part shorter than `A`** |
| `0\|n\|KILL_COUNTER_VISUAL_PERK\|<unit>\|<number>`, `0\|n\|PROMETHEUS_KILL_COUNTER_VISUAL_PERK\|<unit>\|<number>` | Kill counter at a ship, only in 2D |

No effect. The parts of some are read, but nothing comes of it: `0|n|e` (drone display), `0|n|LSH`, `0|n|USH` (target locked to somebody else), `0|n|p` (portal),
`0|n|sss` (speed), `0|n|ssi`, `0|n|ssc`, `0|n|isi`, `0|n|isc`, `0|n|isw`, `0|n|SCEL`, `0|n|SCEKL` (score boards and lives), `0|n|ctb`, `0|n|HEAL_RAY`,
`0|n|TX`. Our server still sends `e` and `LSH`, because the official one does.

## `0|LM|ST|`: collected things in the log

`ST` is the tab of the log. Every line below writes a text, and nothing else, unless it is said. A `<total>` replaces the amount that the client shows.

| Line | Text and more |
|---|---|
| `0\|LM\|ST\|CRE\|<gain>\|<total>`, `0\|LM\|ST\|URI\|<gain>\|<total>` | Credits, Uridium. A negative gain writes "deducted". The gain is a 32-bit number, the total 64-bit |
| `0\|LM\|ST\|EP\|<gain>\|<total>\|<level>` | Experience. Sets the level too, without the level-up effect |
| `0\|LM\|ST\|HON\|<gain>\|<total>` | Honour |
| `0\|LM\|ST\|LOT\|<item>\|<count>`, `0\|LM\|ST\|AMI\|<item>\|<count>` | Any item. Text by its category, with its name; else the general one for ore |
| `0\|LM\|ST\|BAT\|<item>\|<count>` | Laser ammunition |
| `0\|LM\|ST\|ROK\|<item>\|<count>`, `0\|LM\|ST\|RL\|<item>\|<count>` | Rockets, rockets of the launcher (the same text) |
| `0\|LM\|ST\|SLU\|<item>\|<count>`, `0\|LM\|ST\|SPL\|<item>\|<count>`, `0\|LM\|ST\|FW\|<item>\|<count>` | Slugs, spools, fireworks |
| `0\|LM\|ST\|HTP\|<amount>`, `0\|LM\|ST\|DHP\|<amount>` | Hit points gained, lost (text only) |
| `0\|LM\|ST\|XEN\|<count>`, `0\|LM\|ST\|PFL\|<count>`, `0\|LM\|ST\|LOG\|<count>`, `0\|LM\|ST\|JV\|<count>` | Extra energy, P.E.T. fuel, log disks, jump vouchers. The totals need their own messages |
| `0\|LM\|ST\|EPP\|<points>`, `0\|LM\|ST\|BMP\|<factor>` | Event points, banking multiplier |
| `0\|LM\|ST\|BAH`, `0\|LM\|ST\|BTB` | Box already collected, too large |
| `0\|LM\|ST\|SLA`, `0\|LM\|ST\|SLC` | "Collecting ...", "canceled". Text only: the beam is `0\|A\|SLA` and `0\|A\|SLC` |
| `0\|LM\|ST\|SLE\|<count>` | Players left in the jackpot battle |
| `0\|LM\|ST\|DIS\|<LD or RD>\|<percent>` | Less or (0) nothing in the box (`LD`), of the loot (`RD`), because of the level |
| `0\|LM\|ST\|NB\|<QB or BB>\|<percent>` | More from a quest (`QB`) or box (`BB`), only above 0 |
| `0\|LM\|<recycled or forged>\|QFC\|<item>\|<count or level>` | A quantum fluid core. The word stands where the tab is elsewhere |
| `0\|LM\|ST\|MIN\|<hash>` | No text: the mine explodes, as `0\|n\|MIN` |

Any other word in part 3 is taken as a **text key**: `0|LM|ST|<text key>` writes that text. An error line comes only if there is no such text.

## Lines from the client

| Line | When | Server |
|---|---|---|
| `S\|CFG\|<1 or 2>\|<user>\|<session>` | Change of configuration (key, ship window, auto mode) | `game.py` |
| `i\|<unit>` | A move came for a unit that the client does not know: send the unit again | `game.py` |
| `JCPU\|GET` | At login, and to open the jump map. Answer: `0\|A\|JCPU\|I` and `0\|A\|JV` | `combat_items.py` |
| `JCPU\|S\|<map>` | A map was chosen. Answer: `0\|A\|JCPU\|C` | `combat_items.py` |
| `JCPU\|J` | Jump | `combat_items.py` |
| `XCP\|<count>` | Palladium exchanged for gate energy | `game.py` |
| `LF\|c` | At login. The official server does not answer | `game.py` |
