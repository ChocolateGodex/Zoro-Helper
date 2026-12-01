<div align="center">
<img src="assets/banner.svg" width="950" alt="Zoro Helper banner with three original sword silhouettes">

# ⚔️ ZORO HELPER

### Protect the crew. Chase the bounty. Sail your own Grand Line.

A multi-group Telegram moderator with pirate-themed games, an imaginary bounty economy, and an inline settings panel.

[Set sail](#-quick-start) · [Admin tools](#-moderation--protection) · [Games](#-the-pirate-economy) · [Commands](#-command-map) · [Deployment](#-deploy-anywhere) · [Troubleshooting](#-troubleshooting)

</div>

---

## 🏴‍☠️ Meet your new crewmate

Zoro Helper combines **group management** with a playful **One Piece–inspired pirate theme**. It can serve multiple Telegram groups, with separate settings, warnings, inventories and leaderboards for each crew.

**This is an original, unofficial fan project inspired by group-management bots such as Rose and GroupHelp.** It is not affiliated with those services or the owners of One Piece, and it does not reproduce all their features. It is a working foundation rather than a claim of full feature parity.

### 👑 For the bot owner

- A private `/owner` panel restricted to your configured Telegram user ID.
- View bot statistics and a paginated list of known groups, with group details and Telegram member counts when available.
- Preview, confirm and stop plain-text broadcasts. Group ads go only to groups whose admins enable them; private announcements go only to users who subscribe.

### 🛡 For your moderators

- Ban, unban, kick, temporary mute and unmute with Telegram administrator permission checks.
- Configurable warnings: ban at the warning limit (default **3**); reduce warnings when appropriate.
- Delete messages, purge up to 100 message IDs, pin messages, and report messages to group admins.
- Toggle **link**, **media** and **forward** locks from an inline panel.
- Optional anti-flood: delete messages above **5 messages in 10 seconds** per non-admin user.
- Optional math CAPTCHA for new members, plus customizable welcomes and rules.
- Group-specific notes, keyword auto-replies and blocked-word lists.

### 🎮 For your crew

- **Bounty and profile:** collect fictional bounty points, XP and Berries.
- **Hunt:** fight randomly generated fictional opponents; no other player is targeted.
- **Daily treasure** and **treasure search** for rewards.
- **Friendly duels**: challenge another member, who must accept.
- **Rock-paper-scissors**, pirate quizzes, dice rolls, coin flips and fortunes.
- A collectible shop, inventory, Berries gifting and bounty/coins/XP leaderboards.

Berries, items, XP and bounty are **fictional game points**, local to each group, with no payment system or real-world value.

## 🚀 Quick start

### 1. Create your bot

1. Open [@BotFather](https://t.me/BotFather), use `/newbot`, and choose the display name **Zoro Helper** and an available username ending in `bot`.
2. Save the bot token somewhere private. The exact Telegram username depends on availability.
3. Use `/setprivacy` in BotFather and disable group privacy if you want the bot to process ordinary group messages. If it was already in a group, remove and re-add it after changing privacy settings. Group-admin bots may also receive normal group messages; check Telegram’s current behavior for your group.
4. Add the bot to a test **supergroup**, and promote it with the rights needed for your chosen tools: delete messages, restrict members, and pin messages. Do not grant unrelated rights.

### 2. Launch with Docker Compose

On a Linux machine with Docker and Compose installed:

```bash
git clone https://github.com/ChocolateGodex/Zoro-Helper.git
cd Zoro-Helper
cp .env.example .env
nano .env
```

Add your BotFather token and your numeric Telegram user ID:

```dotenv
BOT_TOKEN=your_botfather_token
OWNER_ID=123456789
DATA_DIR=/data
```

Start it:

```bash
mkdir -p data
chmod 700 data
chmod 600 .env
docker compose up -d --build
docker compose logs -f zoro-helper
```

Then open a private chat with your bot and send `/start`; the configured owner can also use `/owner`. In your group, use `/help` and `/settings`. Test moderation carefully in a private test group before enabling it for a real community.

### Optional: run the single Python file directly

All application code, settings defaults and database logic live in `main.py`. For a non-Docker local installation, install Python 3.10+ and the one dependency, then run:

```bash
python -m pip install 'python-telegram-bot[job-queue]==21.11.1'
export BOT_TOKEN='your_botfather_token'
export OWNER_ID='123456789'
python main.py
```

Without `DATA_DIR`, direct execution stores SQLite in `./data`; Docker sets `/data`. Alternatively, fill in `BOT_TOKEN_FALLBACK` and `OWNER_ID_FALLBACK` at the top of `main.py` locally. Environment variables take precedence. Environment variables are recommended because a token typed into source code can accidentally be committed or shared. **Never commit a real token.**

`requirements.txt`, Docker/Compose files, deployment manifests, tests and documentation remain as optional support files; the running application imports no local Python modules.

### Upgrade an existing installation

Keep your existing `data/` directory and add your numeric `OWNER_ID` to `.env`, then run:

```bash
git pull
docker compose up -d --build
```

Your existing SQLite data remains in place. Older known group IDs are imported from the existing database as **unverified**; new group events and messages mark groups active. Telegram does not provide a way for a bot to list every group it has previously joined, so groups with no stored history may appear only after the bot receives a new event or message there.

### 3. Configure your crew

```text
/settings                         → turn protections and welcome on/off
/setrules Respect everyone        → set group rules
/setwelcome Ahoy {user}!          → set a greeting; {chat} is also available
/warnlimit 3                      → choose a warning threshold from 1 to 10
```

The inline settings panel is for group admins. Targeted moderation is done with commands, generally by replying to a member’s message. Telegram requires the invoking admin **and** the bot to have appropriate permissions.

## 🛡 Moderation & protection

### Admin actions

| Command | Use |
|:--|:--|
| `/ban` | Reply to a user to ban them; add an optional reason. |
| `/unban ID` | Unban a numeric Telegram user ID so they may rejoin. |
| `/kick` | Reply to remove a member without a permanent ban. |
| `/mute 10m` | Reply to temporarily mute; units are `m`, `h` or `d`. Default: 30 minutes. |
| `/unmute` | Reply to restore the group’s default permissions. |
| `/warn reason` | Reply to warn. At the limit, the bot attempts a ban and resets warnings only if the ban succeeds. |
| `/unwarn` · `/warns` | Reply to remove one warning or check the count. |
| `/warnlimit 3` | Set the warning limit from 1 to 10. |
| `/del` | Reply to delete one message. |
| `/purge` | Reply to the first message to delete; deletes up to 100 message IDs before the command. |
| `/pin` | Reply to pin a message without a notification. |
| `/report` | Any member may reply to flag a message for up to 10 human admins. |
| `/id` | Show your own user ID, or reply to show another user’s ID. |

For restrictions, a numeric user ID can be supplied instead of a reply, e.g. `/ban 123456789 reason` or `/mute 123456789 2h`. Username lookup is not supported. Admins and the bot itself cannot be targeted. Telegram limits which messages can be deleted and which members can be restricted; failed actions are reported.

### Inline `/settings`

| Setting | Default | Behavior |
|:--|:--|:--|
| Links | Off | Delete detected URLs and text links from non-admins. |
| Media | Off | Delete common photos, videos, files, voice, stickers and similar media from non-admins. |
| Forwards | Off | Delete forwarded messages from non-admins. |
| Anti-flood | Off | Delete messages after 5 in 10 seconds from one non-admin user. |
| CAPTCHA | Off | Temporarily restrict new human members and ask a small math question. |
| Welcome | On | Send a customizable greeting to newly joined human members. |
| Owner group ads | Off | Allow the bot owner to broadcast ads/announcements to this group. |

Locks, filters and activity XP need the bot to receive ordinary group messages. Admin messages are exempt from automatic locks and flood rules. The role cache lasts up to 30 seconds and is also invalidated when Telegram sends a member-status update. Anti-flood counters are in memory and reset on restart. Link detection is basic, not a guarantee against every possible spam technique.

**CAPTCHA:** a new member has two minutes to answer; only that member can press their button. On success the bot restores the group’s default permissions. On timeout it attempts a temporary ban followed by unban, removing the member while allowing them to rejoin. This requires the bot’s restrict-members permission and Telegram’s cooperation. Administrators should review any stuck restrictions if permissions or network access change. A manual `/mute` cancels the pending CAPTCHA for that user. Pending challenges are stored on disk and their timeout checker resumes after restart; the bot does not recreate old challenge messages.

### Notes, filters & blocklist

```text
/save map Welcome to the Grand Line!     save a note
/get map                                read it
/notes                                  list note names
/clear map                              remove a note

/filter ahoy Welcome aboard!            auto-reply to a matching word
/filters                                list filters
/stopfilter ahoy                        remove a filter

/block spamword                         delete messages containing a blocked word
/unblock spamword                       remove the word
/blocklist                              list blocked words
```

Creating or removing these items is restricted to group admins. Names and triggers are single words using letters, digits, `_` or `-`. Matching is case-insensitive substring matching, so short terms may match inside other words. Only the first matching filter replies. Settings are separate for each group.

## 👑 Bot owner panel & broadcasts

Set `OWNER_ID` to **your numeric Telegram user ID**, restart the bot, and open `/owner` in a private chat. The panel is separate from group-admin settings: only that configured owner can access owner buttons, compose broadcasts or view the global group list.

- **Bot statistics:** known/active/unverified/left groups, groups allowing ads, distinct observed group players, private users who started the bot, and announcement subscribers. These are stored/observed counts, not a census of all Telegram users.
- **All known groups:** paginated group names, IDs, membership status and ad opt-in. Tap a group to request its current member count from Telegram; it may be unavailable if the bot lacks access.
- **Group ads:** a group admin must enable **Owner group ads** in that group’s `/settings`. It is **off by default**. Only groups currently recorded as active and opted in are eligible. Group admins can turn it off at any time.
- **Private announcements:** users open `/start` in a private chat and choose **Subscribe to announcements**. They can unsubscribe using `/start` again. Merely starting the bot does not subscribe them.

To broadcast: **/owner → Broadcast / ads → choose audience → send text → review → Confirm send**. Use **Stop broadcast** to stop further sends. The bot rechecks each recipient’s opt-in before sending, spaces sends by at least 1.25 seconds, and respects Telegram `RetryAfter` delays. Failed sends are counted; confirmation by Telegram is not proof the message was read. Only plain text is supported. The queue and draft are in memory: they are not resumed after a restart, and an in-flight message might still arrive after Stop. Only one broadcast runs at a time.

## 💰 The pirate economy

| Command | Adventure |
|:--|:--|
| `/profile` · `/balance` · `/bounty` | Your local Berries, bounty, XP, level and hunt count. |
| `/daily` | Collect 300 Berries and 10 XP once every 24 hours. |
| `/hunt` | Face a fictional enemy for a chance at Berries, bounty and XP; 10-minute cooldown. |
| `/treasure` | Search for a random chest; two-hour cooldown. |
| `/top` | Top bounties; also `/top coins` or `/top xp`. |
| `/shop` | Buy cosmetic collectibles with inline buttons. |
| `/inventory` | View your collectibles. |
| `/give 100` | Reply to another human player to send them 100 Berries. |
| `/duel` | Reply to another player; they accept or decline with buttons. Both have a 10-minute duel cooldown. |
| `/rps` | Play rock-paper-scissors against the bot with buttons. |
| `/quiz` | Answer an original pirate-themed quiz with buttons. |
| `/roll` · `/flip` · `/fortune` | Roll a die, flip a coin, or get a pirate fortune. |

Ordinary group messages can earn 2 XP, at most once every 30 seconds per user per group. Levels are derived from XP. Shop items are collectibles, not power-ups. Game buttons belong to the player who started them; duels belong to the challenged player. Game button sessions expire after five minutes and do not survive a restart.

## 📚 Command map

```text
/start  /owner  /help  /settings  /id  /rules
/setrules  /setwelcome  /warnlimit
/ban  /unban  /kick  /mute  /unmute  /warn  /unwarn  /warns
/del  /purge  /pin  /report
/save  /get  /notes  /clear  /filter  /filters  /stopfilter
/block  /unblock  /blocklist
/profile  /balance  /bounty  /top  /daily  /hunt  /treasure
/shop  /inventory  /give  /duel  /rps  /quiz  /roll  /flip  /fortune
```

In busy groups with several bots, direct a command to yours, e.g. `/help@your_bot_username`.

## 🌍 Deploy anywhere

The app is a long-running **worker** using Telegram long polling. It does not need an inbound web port. Run **one instance per bot token** and use persistent storage for `DATA_DIR`.

| Platform | How to deploy |
|:--|:--|
| Docker / VPS | Follow Quick start on any Linux host with Docker and Compose. |
| Railway | Deploy this GitHub repo with the included `railway.json`; add a persistent volume at `/data`, set `BOT_TOKEN`, `OWNER_ID` and `DATA_DIR=/data`, and run one replica. |
| Render | Create a Docker background worker or use `render.yaml`; set `BOT_TOKEN` and `OWNER_ID`, attach a persistent disk at `/data`, and run one instance. Disk-capable plans may incur charges. |
| AWS EC2 | Launch a Linux instance, install Docker and Compose, then follow Quick start. |
| Google Compute Engine | Create a Linux VM, install Docker and Compose, then follow Quick start. |
| Azure Virtual Machines | Create a Linux VM, install Docker and Compose, then follow Quick start. |
| DigitalOcean / Oracle Cloud | Create a Linux server, install Docker and Compose, then follow Quick start. |

Keep the data volume persistent across restarts and redeploys. Without it, group settings, warnings and game progress will be lost. SQLite and the in-memory game sessions are designed for a single process; multiple replicas can conflict or duplicate actions.

## 🔐 Operating advice

- Keep `BOT_TOKEN` private, put it in environment variables, and revoke it through BotFather if exposed. Never commit `.env`.
- The bot stores group IDs, group titles and membership status, user IDs, display names, opt-in subscriptions, warnings, settings, notes, filters, game balances and CAPTCHA state in SQLite. Make secure backups of `data/` and explain this processing to your group members.
- Message text is inspected for enabled protection and filters, but ordinary chat history is not saved by this app. Notes, filters, rules and custom greetings are intentionally stored.
- Give the bot only the Telegram admin rights it needs. Group admins should test CAPTCHA and moderation with consenting testers before enabling them broadly.
- Anonymous-admin commands and channels-as-users are not supported. Permission-sensitive actions fail closed when Telegram cannot verify the invoking admin.

## 🧪 Tests

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The tests use mocks and a temporary database. Live login, actual Telegram permissions, group events and message deletion require your own bot token and test group.

## ❓ Troubleshooting

**The bot is online but ignores normal messages.** Check privacy mode and whether the bot is a group administrator; remove and re-add after changing BotFather privacy settings.

**Moderation says it cannot act.** Ensure both the invoking admin and the bot have the appropriate Telegram permission. The bot cannot moderate a group creator or another admin.

**Someone is stuck in CAPTCHA.** Check the bot’s restrict-members permission and group defaults. A group admin can manually restore permissions; use a test group before enabling the feature.

**Why is a group missing or marked unverified in the owner panel?** Telegram does not expose an exhaustive historical list. The bot learns groups from incoming messages and membership events; have someone send a message in the group, or add the bot again if it is not present. The panel is a best-effort registry.

**Why did a broadcast reach fewer people than expected?** Only active groups that enabled owner ads or private users who subscribed are eligible. Telegram can reject a send, and opt-outs are rechecked before each message.

**My group data vanished after redeploy.** Mount persistent storage at `DATA_DIR` and restore a secure backup of the SQLite database.

**Is this a full clone of Rose or GroupHelp?** No. This project implements the features documented here; federations, advanced anti-raid, NSFW image scanning and many other features of those services are not included.

---
<div align="center">⚔️ An unofficial fan-made voyage. Your crew, your rules. 🏴‍☠️</div>
