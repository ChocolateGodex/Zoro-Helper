<div align="center">
<img src="assets/banner.svg" width="950" alt="Zoro Helper banner with three original sword silhouettes">

# ⚔️ ZORO HELPER
### Protect the crew. Chase the bounty. Rule the Grand Line.

**Group moderation + federations + Hunt Down + pirate games**

[Start here](#-quick-start--no-env-needed) · [Moderation](#-moderation-and-protection) · [Federations](#-federations) · [Hunt Down](#-hunt-down) · [Owner panel](#-owner-panel) · [Deploy](#-deployment)

</div>

---

## 🏴‍☠️ Welcome aboard

Zoro Helper is an original, multi-group Telegram bot inspired by the kinds of tools offered by Rose and GroupHelp, with a One Piece–inspired pirate theme. It adds a fictional **Berries** economy and group games.

**No environment variables or `.env` file are required.** All application Python code is in `main.py`. A one-time setup wizard saves your BotFather token and owner ID in a private local file; you can also enter them in the settings section at the top of `main.py` on your own machine.

> This is an unofficial fan project, not affiliated with One Piece, Rose or GroupHelp. It implements the features listed below; it is **not** a complete feature-for-feature replacement for either service.

## ✨ What's in the chest?

### 🛡️ Keep the crew safe

- Bans, temporary bans, kicks, mutes, temporary mutes, unbans, configurable warning modes and warning limits.
- Delete, purge, pin, reports, blocked words, notes, keyword filters and group rules.
- `/lock all` plus category locks for links, media, forwards, text, stickers, photos, videos, voice, documents and bots.
- `/linkremover` and `/linkpreview` controls, plus consistently bordered bot replies.
- Configurable anti-flood, optional anti-raid, and optional new-member math CAPTCHA.
- Custom welcomes and goodbyes, with `{user}` and `{chat}` placeholders.
- A private, bordered, button-driven help guide with one explanation per command.
- Optional public-channel membership checks, plus group information and admin utilities.
- **Federations** that let consenting groups share federation bans.
- Inline group settings and a private owner panel for statistics, known groups and opt-in announcements.

### 🎮 Hunt Down & more

- Earn imaginary **Berries**, bounty and XP; view ranks and leaderboards.
- Daily claims, hunts against fictional enemies, treasure, shop, inventory and gifts.
- Opt-in player-versus-player `/attack` and `/steal`, plus `/protectme` shields.
- Friendly `/fight` duels that the challenged player must accept.
- Dice rolls, coin flips, free `/777` slots, rock-paper-scissors, quizzes, riddles and quick blackjack.
- Timed pirate adventures, achievement badges, a choice picker and an oracle.
- Five arithmetic quiz commands with dynamically generated puzzles.
- Group-local crews with captains and rankings, and native Telegram polls.

Berries and all prizes are **fictional points only**: no real-money purchases, payouts or payment integration.

## 🚀 Quick start — no env needed

### 1. Create a Telegram bot

1. Open [@BotFather](https://t.me/BotFather), send `/newbot`, and choose **Zoro Helper** and an available username ending in `bot`.
2. Find your numeric Telegram user ID; this is the person who can use the private `/owner` panel.
3. In BotFather, use `/setprivacy` and disable group privacy if you want ordinary group messages to be processed. If already added, remove and re-add the bot after changing this setting. Telegram admin bots may also receive group messages.
4. Add it to a test **supergroup** and give it the permissions needed for the tools you use: delete messages, restrict members and pin messages.

### 2. Start with Docker Compose

```bash
git clone https://github.com/ChocolateGodex/Zoro-Helper.git
cd Zoro-Helper
mkdir -p data
chmod 700 data
docker compose build
docker compose run --rm zoro-helper python main.py --setup
docker compose up -d
docker compose logs -f zoro-helper
```

The setup wizard privately asks for your **BotFather token** and **numeric owner ID**. It writes `data/config.json` with restrictive file permissions. Do not commit or share that file. The same `data/` folder also stores your SQLite database.

Open your bot in Telegram and press `/start`. Open `/owner` privately as the configured owner. In a group, use `/help` and `/settings`. `/help` displays a button that opens the full guide in private chat; tap Start if prompted.

### 3. Run directly with Python instead

```bash
python -m pip install -r requirements.txt
python main.py --setup
python main.py
```

Python 3.10+ is required. The bot uses an asyncio background task for CAPTCHA expiry, so the optional `job-queue` extra is not needed. The first normal interactive run also offers setup if no configuration exists. An unattended process cannot answer the wizard: run `--setup` first or provision a private configuration file.

**Alternative:** locally edit `BOT_TOKEN` and `OWNER_ID` at the top of `main.py`, then run it. `DATA_DIR` defaults to `./data`. Never publish or commit a file containing your real token; the wizard is safer for a public repository. `CONFIG_FILE` can be set to a securely mounted JSON file when a hosting provider supplies secret files.

### Upgrading an existing installation

The new version does not read the old environment variables. Keep the existing `data/` directory, then run:

```bash
git pull
docker compose build
docker compose run --rm zoro-helper python main.py --setup
docker compose up -d
```

The Docker mount still uses the same host `./data` folder, now mounted at `/app/data`. Existing SQLite settings, warnings, profiles and Berries are preserved, and new game columns are added automatically. Back up your data before upgrading. Keep only one instance running for the bot token.

## 🛡️ Moderation and protection

Use `/settings` in a group for inline toggles. Only group admins can change settings. For restrictions and deletions, both the invoking admin and the bot need the appropriate Telegram rights. Reply to a user's message or provide a numeric ID. Admins and the bot cannot be targeted.

| Command | What it does |
|:--|:--|
| `/ban` · `/unban ID` · `/kick` | Ban, unban or remove a user. |
| `/tban 2h` | Reply to temporarily ban for `m`, `h` or `d`. |
| `/mute 10m` · `/tmute 10m` · `/unmute` | Temporarily mute or restore group default permissions. `/mute` defaults to 30 minutes. |
| `/warn reason` · `/unwarn` · `/warns` · `/clearwarns` | Manage per-group warnings. |
| `/warnlimit 3` · `/setwarnlimit 3` | Set the warning threshold from 1 to 10. |
| `/warning mode` · `/warning mode ban` | View or set the warning action: `ban`, `mute` (30 minutes) or `kick`. Defaults to ban; warnings are cleared only after a successful action. |
| `/del` · `/purge` · `/pin` · `/unpin` | Reply to delete, purge up to 100 message IDs, pin, or unpin. `/unpinall confirm` unpins all messages. |
| `/report` · `/id` · `/mywarns` | Reply to report to admins, show a user ID, or show your warnings. |
| `/admins` · `/members` · `/groupinfo` | List human admins, show the member count, or show group details. |
| `/settitle NAME` · `/setdescription TEXT` | Admins with change-info rights can update group metadata. |
| `/needed @channel` · `/needed off` · `/needed status` | Configure or inspect an optional channel membership requirement. |
| `/linkremover on` · `/linkremover off` · `/linkremover status` | Control the group link lock for non-admin messages. |
| `/linkpreview on` · `/linkpreview off` · `/linkpreview status` | Control link preview cards in the bot’s own group replies. |
| `/lock TYPE` · `/unlock TYPE` · `/locks` | Set or inspect locks listed below. |
| `/setflood 5 10` | Set the anti-flood message count and time window. |
| `/setrules text` · `/rules` | Save and show group rules. |
| `/setwelcome text` · `/welcome on` | Configure a greeting. Use `/welcome off` to disable. |
| `/setgoodbye text` · `/goodbye on` | Configure departures. Use `/goodbye off` to disable. |

Example with an ID: `/tban 123456789 2h`. Usernames are not resolved to IDs by these commands.

### Locks and anti-spam

Available lock types: `all`, `links`, `media`, `forwards`, `text`, `stickers`, `photos`, `videos`, `voice`, `documents`, `bots`.

```text
/lock all       # delete non-admin messages and stop their bot commands
/unlock all     # turn that lock off
/lock links
/locks
```

`/linkremover` uses the same setting as `/lock links`. It deletes links from ordinary non-admin messages and non-admin commands when detected; Telegram limits, bot permissions and basic link detection still apply. `/linkpreview` controls previews **only for this bot’s own replies** in that group; it cannot remove preview cards from other people’s existing messages. Owner broadcasts keep their own explicit preview behavior.

`/lock all` does not change Telegram's group-wide permission settings; it relies on the bot receiving and deleting messages. Admins and messages sent anonymously as the group are exempt. Other text/category locks inspect normal non-command messages. The bot lock removes newly added non-admin bots when it has permission. These mechanisms are best-effort, not a guarantee against every spam technique.

| Inline setting | Default | Behavior |
|:--|:--|:--|
| Lock all / Links / Media / Forwards | Off | Delete matching non-admin messages. |
| Anti-flood | Off | Default: delete messages after 5 in 10 seconds; `/setflood` changes the threshold. |
| Anti-raid | Off | After more than 10 human joins in 30 seconds, temporarily remove additional non-admin new members. |
| CAPTCHA | Off | Restrict new members and ask a math question; two-minute limit. |
| Welcome / Goodbye | On / Off | Customizable group greetings. |
| Owner group ads | Off | Permit opt-in announcements from the bot owner. |

Anti-flood and anti-raid counters are in memory and reset on restart. Anti-raid can affect legitimate newcomers during a busy period, so test it before enabling. CAPTCHA requires restrict-members permission: on success the group defaults are restored; on timeout the bot tries to remove the member and allow rejoining. A manual `/mute` cancels their pending CAPTCHA. Admins should review any stuck restrictions after permission or network failures.

### Optional channel requirement

A group admin can use `/needed @channel` for a **public** channel. Make Zoro Helper an administrator of that channel first, and give it permission to delete messages in the group. The bot checks non-admin **ordinary messages** (not commands) and deletes a message if Telegram confirms the sender has not joined. Membership results are cached for up to 30 seconds; checks fail open if Telegram is unavailable or the bot loses channel access. This is a basic membership gate, not a guarantee of complete enforcement.

### Notes, filters and blocked words

```text
/save map Welcome aboard!     /get map       /notes       /clear map
/filter ahoy Welcome aboard!  /filters       /stopfilter ahoy
/block spamword               /blocklist     /unblock spamword
```

Only group admins can create or remove entries. Names and triggers are single words with letters, digits, `_` or `-`. Matching is case-insensitive substring matching; short triggers can match inside other words. The first matching filter responds. Group settings are isolated from other groups.

## 🌐 Federations

A federation lets **consenting group admins** share a ban list across groups. Each group joins explicitly; the federation owner or authorized federation admins can issue shared bans, but they must also be a Telegram admin with restrict-members permission in the group where they run the command.

```text
/newfed Grand Fleet            # create a federation and link this group
/finfo                         # get ID and details
/joinfed FEDERATION_ID         # group admin opts this group in
/leavefed                      # leave; existing Telegram bans remain
/fedadmin USER_ID              # federation owner adds a moderator
/unfedadmin USER_ID            # federation owner removes a moderator
/fban reason                   # reply to target, or /fban USER_ID reason
/funban USER_ID                # /unfban is also supported
/fbanlist                      # group admin views up to 50 recent entries
```

A federation supports up to **100 linked groups**. `/fban` saves the federation ban and attempts to ban the target in each linked group where Telegram allows the bot to act. Group admins, the bot, federation moderators and already-banned accounts are not targeted; failures are counted. New joins are checked against the federation ban list. Joining a federation does **not** automatically scan all existing members.

`/funban` removes the shared-list entry and attempts to undo only bans recorded by this bot for still-linked groups. A later, independent local ban cannot always be distinguished from an earlier federation ban, so review local bans after an unban. Leaving a federation does not remove bans already applied in Telegram. Telegram permissions, network errors and rate limits can prevent individual actions; retry or review them manually.

## 🎮 Hunt Down

Everything in this game is fictional and confined to each Telegram group. Berries and bounty cannot be exchanged for real money. **Attacks and theft require both players to opt in**; the bot never targets a player who hasn't joined.

| Command | Adventure |
|:--|:--|
| `/joingame` · `/leavegame` | Opt in or out of Hunt Down PvP at any time. |
| `/daily` | Claim 300 Berries and 10 XP once every 24 hours. |
| `/hunt` · `/treasure` | Hunt fictional NPCs or search for a treasure chest. |
| `/attack` | Reply to another opted-in player. Success can transfer up to 100 of their fictional Berries; 10-minute cooldown. |
| `/steal` | Reply to another opted-in player. Success can transfer up to 50 fictional Berries; 15-minute cooldown. |
| `/protectme` | One-hour shield against attacks and theft; six-hour recharge. |
| `/fight` · `/duel` | Reply to challenge another player; they must accept using the button. |
| `/rank` · `/xp` · `/level` | Your bounty rank, XP and level. |
| `/profile` · `/balance` · `/bounty` | Your group-local profile. |
| `/top` · `/top coins` · `/top xp` | Group leaderboards. |
| `/shop` · `/inventory` · `/give 100` | Buy collectibles, inspect them, or reply to gift Berries. |
| `/dice` · `/roll` · `/flip` | Roll a die or flip a coin. |
| `/777` | Free slot spin once per minute: matching symbols can win Berries. |
| `/rps` · `/quiz` · `/riddle` · `/fortune` | Play button games or read a fortune. |
| `/mathquiz` | A dynamically generated pirate arithmetic puzzle from all categories. |
| `/supplyquiz` · `/navquiz` · `/crewquiz` · `/sharequiz` | Play addition, subtraction, multiplication or division challenges. |
| `/blackjack` | A free quick hand: you stand on two cards and the dealer draws to 17. No wager is taken. |
| `/choose A \| B` · `/8ball QUESTION` | Let the compass choose or ask the pirate oracle. |
| `/achievements` | See automatically earned pirate badges. |
| `/work` · `/fish` · `/voyage` · `/cook` · `/explore` | Complete timed adventures for fictional Berries and XP. |
| `/mission` · `/scavenge` · `/rescue` · `/dig` · `/deliver` | More timed adventures with their own cooldowns. |

Ordinary group messages can earn 2 XP at most once every 30 seconds per user per group. `/hunt` has a 10-minute cooldown and `/treasure` a two-hour cooldown. Duels have a 10-minute cooldown for participants. Shop items are collectibles, not power-ups. Adventure cooldowns are stored in SQLite and persist across restarts. Each adventure has a separate cooldown. The five arithmetic quiz commands share a one-minute cooldown; a correct answer awards 40 Berries and 10 XP. Questions are generated at play time; no oversized question bank is stored. Button games expire after five minutes and do not survive a restart.

## 🏦 Bank, quests and reminders

| Command | Action |
| --- | --- |
| `/bank` | Show wallet and bank balances for this group. |
| `/deposit AMOUNT` | Move Berries into your bank; `all` is supported. |
| `/withdraw AMOUNT` | Move Berries back to your wallet; `all` is supported. |
| `/networth` | Show the combined fictional Berries balance. |
| `/banktop` | Show the group’s top ten bank balances. |
| `/quest` | Open the daily quest; complete three eligible hunts after opening it. |
| `/claimquest` | Claim the quest reward once; quests reset at midnight UTC. |
| `/shield` | Check your current shield time. |
| `/pvpstatus` | Check whether you have opted into Hunt Down. |
| `/cooldowns` | View the main game cooldowns. |
| `/tictactoe` | Reply to a human player to invite them; they must accept. |
| `/onepiecequiz` | Answer a One Piece trivia question. |
| `/scramble` | Solve a scrambled pirate word. |
| `/remindme 10m TEXT` | Schedule a reminder in the current chat, one minute to 30 days ahead. |
| `/reminders` | List your pending and failed reminders in this chat. |
| `/cancelreminder ID` | Cancel one of your own reminders in this chat. |

Reminder text is delivered to the same chat in which it was created and is visible to its members. Use a private chat for private reminders. The bot stores reminders in SQLite, allows five pending reminders per user per chat, and checks roughly every 20 seconds while running. Failed deliveries, including interrupted sends after a restart, remain marked failed and must be recreated; delivery is not guaranteed. Tic-tac-toe and quiz sessions expire after five minutes and do not survive a restart. Bank savings are protected from the game's `/attack` and `/steal` actions, which target the wallet only.

## 🛡 Security and moderation history

Admins can use `/security` to view core protection switches, and `/setantiflood on|off`, `/setantiraid on|off` and `/setcaptcha on|off` to control them. `/modlog` shows recent recorded manual moderation actions for the current group; it is not a complete record of automatic actions or actions performed outside the bot. `/clearmodlog confirm` deletes that history. `/resetrules`, `/resetwelcome` and `/resetgoodbye` restore the corresponding default text. `/clearallnotes confirm`, `/clearallfilters confirm` and `/clearblocklist confirm` permanently remove the respective data for the group. Back up the data directory before destructive changes.

## 🃏 One Piece character cards

The bot includes a real snapshot of the [One Piece API character catalogue](https://www.onepieceapi.com/). The bundled snapshot contains 1,434 distinct character records, including 906 portrait URLs, retrieved on 1 December 2026. It is included in `main.py` and seeded into SQLite on first run; this is real catalogue data, not a generated question bank. Character details and portraits depend on the upstream source, which can be incomplete, incorrect, changed or temporarily unavailable. It is not possible to guarantee that it is the latest or complete One Piece database.

This is an unofficial fan project. The API describes itself as educational and non-commercial, and its software as MIT-licensed. The code licence does not grant rights to One Piece characters or artwork; portraits belong to their respective owners. The bot links to and retrieves portraits from the API host, does not embed the image files, and falls back to text if a portrait is unavailable. Obtain appropriate rights for your use and follow the source's terms. The bot downloads a portrait from the source when a card is displayed; Telegram receives the converted image. No token or API key is needed.

| Command | Action |
| --- | --- |
| `/cardboxes` | Show box prices and exact tier chances. |
| `/draw free` | Claim one free card every 24 hours per user per group. |
| `/draw bronze` | Open a 250 Berries Bronze Box. |
| `/draw silver` | Open a 750 Berries Silver Box. |
| `/draw gold` | Open a 2,000 Berries Gold Box. |
| `/draw roger` | Open a 5,000 Berries Red Gold Roger Box. |
| `/collection [page]` | List your cards and their individual IDs in the current group. |
| `/card ID` | Show a card you own with its portrait. |
| `/cardsearch NAME` | Search the bundled/refreshed character catalogue. |
| `/character UUID` | View character details and a link to the source. |
| `/trade YOUR_CARD_ID THEIR_CARD_ID` | Reply to another player to offer a one-for-one card swap. |
| `/cardtrades` | List pending card trades involving you. |
| `/refreshcards` | Bot owner only, in DM: fetch all current catalogue pages and install them atomically. |

Each box yields one card from characters with a portrait. Fictional Berries are taken from the group wallet, not the bank. Rarity is an **original game classification**, derived from the highest bounty in the source: common below 50 million or unknown, uncommon 50 million+, rare 300 million+, epic 1 billion+, and legendary 3 billion+. These thresholds are not official One Piece rankings. Each tier roll uses cryptographic randomness and then selects uniformly within that tier. If a tier has no eligible portraits after an update, the remaining tier weights are renormalized. The Red Gold Roger Box has the highest legendary chance but **does not guarantee Gol D. Roger**. Odds:

| Box | Common | Uncommon | Rare | Epic | Legendary |
| --- | ---: | ---: | ---: | ---: | ---: |
| Free | 76% | 18% | 5% | 1% | 0% |
| Bronze | 60% | 25% | 12% | 3% | 0% |
| Silver | 35% | 35% | 22% | 7% | 1% |
| Gold | 15% | 25% | 37% | 20% | 3% |
| Red Gold Roger | 5% | 10% | 35% | 35% | 15% |

Trading is group-specific. Reply to the other player with both individual card IDs. Only the recipient can accept or decline, and only the proposer can cancel. Offers expire after ten minutes. Cards remain with their owners until acceptance, when ownership is rechecked and both cards move together in one SQLite transaction. Conflicting or stale offers cannot duplicate cards. Offers and ownership survive a restart; they are not locked while awaiting acceptance. `/refreshcards` retains owned cards and the previous catalogue if the download or validation fails. It requires Internet access and depends on the source remaining compatible. Back up the data directory to retain collections and balances.

## 🚢 Crews and polls

Crews belong to one group. Each person can join one crew per group; names are case-insensitive and limited to 2–30 simple characters. A group can have up to 100 crews and each crew up to 50 members.

```text
/createcrew Straw Hats      # create a crew and become its captain
/joincrew Straw Hats        # join a crew
/crew                       # view members
/crews                      # list group crews
/crewleader                 # show your captain
/crewstats                  # total crew bounty and XP
/crewrank                   # rank crews by their members' total bounty
/renamecrew New Name        # captain renames the crew
/crewkick                   # captain replies to remove a member
/leavecrew                  # leave (captains must disband instead)
/disbandcrew                # captain deletes the crew and memberships
```

Create a Telegram-native anonymous poll using `/createpoll Question | Option 1 | Option 2`. `/vote` accepts the same format. Telegram displays the poll buttons; players vote using those buttons. Use 2–10 different options.

## 👑 Owner panel

After setup, open a private chat as the configured owner and send `/owner`:

- **Statistics**: groups known to the bot, active/unverified/left counts, group ad opt-ins, observed group players, private users and subscribers.
- **Known groups**: browse groups and request current member counts where Telegram permits it. Telegram does not let a bot enumerate every historical group; groups are discovered from stored data and incoming events/messages.
- **Broadcast / ads**: compose, preview, confirm and stop a plain-text message. Group ads go only to active groups whose admins enabled **Owner group ads** in `/settings`; private announcements go only to users who subscribe through `/start`.

The bot rechecks opt-in before sending, spaces sends, and respects Telegram rate-limit waits. A broadcast runs only while this process is running and is not resumed after restart. An in-flight message may still arrive after Stop. Telegram accepting a message does not prove it was read.

## 🌍 Deployment

The bot runs as a single background worker using Telegram long polling. It needs outbound network access and persistent storage, but no inbound web port.

| Platform | Route |
|:--|:--|
| Linux VPS / Docker | Follow Quick start. This also works on AWS EC2, Google Compute Engine, Azure VMs, DigitalOcean and Oracle Cloud Linux instances. |
| Render | Use the Docker worker and persistent disk in `render.yaml`. Provision a private JSON secret file with `bot_token` and `owner_id`, set the **non-secret path** `CONFIG_FILE` in `main.py` to that file, then deploy. Verify secret-file availability on your plan. |
| Railway | `railway.json` supplies the Docker build, but the service still needs a persistent volume and a securely provisioned configuration file before startup. Use a hosting method that can mount the file, or use the Docker/VPS route. |
| Other platforms | Provide a long-running single container and persistent `DATA_DIR`, and securely mount a config file or complete interactive setup before starting. |

Example **private secret-file contents** (replace both values, never commit this file):

```json
{"bot_token": "your-botfather-token", "owner_id": 123456789}
```

`CONFIG_FILE` is blank by default, which reads `data/config.json`. On Render, for example, create a secret file and set `CONFIG_FILE` to its actual mounted path. Make sure the worker can read it. The `railway.json` and `render.yaml` files do not themselves provide credentials or make an interactive setup possible.

## 🔐 Operating advice

- Bot-authored text replies use the `╔...╗`, `✦` and `────୨ৎ────` design where space permits; Telegram-native polls, alert popups and the content of owner broadcasts are not reformatted.
- `data/config.json` contains your token in **plaintext**, protected by filesystem permissions, not encryption. Keep it and its backups private. Revoke the token through BotFather if exposed. Never commit a filled-in `main.py` or config file.
- SQLite stores group/user IDs, display names, group settings, notes, filters, warnings, game balances, crew membership, federation bans, subscriptions and CAPTCHA state. Secure backups and explain the processing to group members. Ordinary chat history is inspected when required but is not stored by this app.
- Grant only the Telegram admin rights needed, and test locks, CAPTCHA, anti-raid and federation bans in consenting test groups first.
- Anonymous-admin commands and channels-as-users are not supported. Only the features documented here are included; advanced Rose/GroupHelp features such as NSFW image detection and their full federation/role systems are not implemented.

## 🛠 Wispbyte and similar panels

1. Upload the latest `main.py` and `requirements.txt` from this repository. Preserve your existing `data/` directory and your locally configured credentials.
2. In the panel's startup settings, set **Python file** to `main.py` and **requirements file** to `requirements.txt`. Remove `telegram` and any separately specified `python-telegram-bot` entries from the panel's extra Python packages so the pinned dependency in `requirements.txt` is used. The unrelated PyPI package named `telegram` is not required.
3. Restart the server. The updated bot does not require the optional JobQueue package for CAPTCHA expiry.

If an older `main.py` still reports `No JobQueue set up`, update the file first. As a workaround for that older version, configure the panel to install `python-telegram-bot[job-queue]==21.11.1` instead of plain `python-telegram-bot` and restart. Do not post your bot token in logs or screenshots.

## 🧪 Tests

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Tests use mocks and temporary databases. Actual Telegram delivery, permissions, moderation and federation actions require your own bot and test groups.

---
<div align="center">⚔️ An unofficial fan-made voyage. Your crew, your rules. 🏴‍☠️</div>
