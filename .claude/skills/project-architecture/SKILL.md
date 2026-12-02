---
name: project-architecture
description: 'Where code goes and how to shape it in this Python discord.py bot: capabilities under src/usescases (command_bot.py, task_bot.py, event_bot.py cogs), DAOs and services, utils, message templates, environment configuration, logging and Azure Table Storage. Use whenever adding or moving a command, scheduled task, event listener, cog, DAO, external API call, helper, env var, message template or infra setting, or when deciding folder structure or where shared logic lives, even if the user does not mention architecture.'
license: MIT
allowed-tools: Read, Edit, Write, Grep, Glob
---

# Project Architecture

This is the Craft & Code Club Discord bot: Python, `discord.py` 2.x, `aiohttp`, Azure Table Storage, shipped as a Docker image and run as a single Azure Container App replica. It has no HTTP server: it dials out to the Discord gateway and reacts to commands, member joins and timers. Every decision below follows from that: the bot is a set of independent capabilities loaded into one process, and everything that touches the outside world is async and fails without taking the bot down.

Organise code by what the bot does (welcome new members, community events, admin commands), keep each rule in the place that owns it, and extract shared code only when a second consumer exists.

## Rules

1. **A capability is a folder.** `src/usescases/<capability>/` holds everything one feature needs: its cog(s), its domain objects, its DAO or service, and its message templates. Name the folder after what the bot does (`new_member`, `community_events`), not after a technical layer.
2. **The file name is the loading contract.** `DiscordBot.load_extensions()` (`src/services/discord_bot.py`) loads every file under `src/usescases/` whose name ends in `command_bot.py`, `task_bot.py` or `event_bot.py`, and each must define `async def setup(bot)` that calls `bot.add_cog(...)`. A cog in a file with any other name is silently never loaded; a load failure is only logged, not fatal. Use the suffix by trigger: `command_bot.py` for `/` commands, `task_bot.py` for `tasks.loop` jobs, `event_bot.py` for `Cog.listener` events.
3. **Cogs orchestrate, they don't own logic.** A cog reads the Discord side (context, member, channel), calls a domain object, DAO or service, and sends the reply. Rules live with the data: `CommunityEvent` decides which reminder is due, `CommunityEventsDao` maps entities to rows, `WebsiteService` parses the website payload, `event_formatter` builds embeds. A cog full of parsing and branching is the anemic version of this.
4. **Many commands in one capability: one cog per command plus a thin registrar.** `admin/command_bot.py` only imports the `*_command.py` cogs and adds them in `setup`. Each command cog is a class with one `@commands.command`. Shared helpers for a capability go in `_helpers.py` next to them.
5. **Rule of two for sharing.** Keep code in the capability that uses it. Move it to `src/utils/` when a second capability needs it, and not before. `admin/_helpers.py` is already imported by `help`, which is the signal that `is_server_admin` may belong in `utils/`; the env-var parsing (`__parse_channel_id`) is copied in `new_member/event_bot.py` and `community_events/task_bot.py`, so the next one to need it should extract it.
6. **Outside world behind one seam.** Azure Table Storage is touched only by a DAO, the craftcodeclub.io events API only by `website_service`, image downloads only by `image_service`. Cogs never call `TableServiceClient` or `aiohttp` directly, so swapping or mocking one touches one file. These are module-level singletons (`community_events_dao`, `website_service`, `image_service`), created once at import.
7. **Configuration is injected from the environment.** Read `os.environ` once, in the cog's `__init__` (or a module constant), validate it, log a warning and degrade gracefully when it is missing or malformed (a channel id must be digits; a feature flag defaults off). Never hard-code ids, URLs of environments or tokens, and never log a secret. A new variable must be added together to `.env.example`, `docker-compose.yml`, `infra/index.js` (and `.github/workflows/infra.yml` when it is a GitHub var or secret) and the README table.
8. **Async all the way, failures contained.** Handlers and loops never block the event loop: use `aiohttp`, `asyncio.sleep`, `await`. Wrap each iteration of a `tasks.loop` and each external call in `try/except Exception: logger.exception(...)` so one bad event does not kill the loop, add a `before_loop` that awaits `bot.wait_until_ready()`, and cancel loops in `cog_unload`.
9. **Users see Portuguese (pt-PT), code and logs are English.** Command `help=` strings and replies are pt-PT. Long or reusable messages live as `.md` files next to the cog, loaded with `load_message('<name>.md')` (it resolves the path from the *calling* file) and filled with `##[placeholder]##` tokens. Always pass explicit `allowed_mentions`; use `AllowedMentions.none()` unless a ping is intended.
10. **Admin commands are DM-only and double-checked.** Use `@commands.dm_only()`, then `is_server_admin(self.bot, ctx.author.id)` and return silently (with a warning log) if it fails. Declare `extras={'admin': True, 'scope': 'DM', 'usage': '<args>'}` so `/help` lists the command for admins only. Reply to the author by DM, not in the channel.

## Structure

```text
src/
  main.py                          # load .env, set up logging, start the bot
  services/discord_bot.py          # DiscordBot: intents, extension auto-loading, channel log handler
  usescases/                       # one folder per capability
    admin/                         # DM-only admin commands
      command_bot.py               # registrar: adds each cog below
      *_command.py                 # one cog per command (info, version, events, add_role, ...)
      _helpers.py                  # is_server_admin, find_members, send_chunked, parse_event_link_args
    community_events/              # sync website events, Discord scheduled events, reminders
      task_bot.py                  # tasks.loop: update every 3 h, notify every 15 min
      community_event.py           # dataclass + reminder/timezone rules
      community_events_dao.py      # Azure Table "CommunityEvents"
      website_service.py           # GET craftcodeclub.io/api/events/future
      community_event_formatter.py # embeds and Discord event params
    new_member/                    # on_member_join: public, admin and DM welcome
      event_bot.py
      *_message.md                 # message templates
    help/command_bot.py            # /help built from each command's help= and extras=
    rules/command_bot.py + rules_message.md
  utils/                           # logger, discord_log_handler, image_service, message_loader, timezones
infra/                             # Pulumi (JavaScript): storage, container app env, app
docs/                              # setup guides; ADRs/ and Implementation/ are created on first use
Dockerfile  docker-compose.yml     # image (copies src/) and local bot + Azurite
```

Avoid (puts a use case in many places, or logic where it can't be reused):

```text
src/handlers/  src/models/  src/controllers/     # technical layers; use a capability folder
a cog that calls TableServiceClient/aiohttp      # go through a DAO or service
requests / time.sleep / open() in a handler      # blocks the gateway heartbeat; use aiohttp / asyncio
os.environ.get(...) deep inside a command body   # read and validate at cog init
```

## Where does it go?

| You are adding | Put it in |
|---|---|
| A new feature | `src/usescases/<capability>/` with its cog file named by trigger suffix |
| A `/` command | `<capability>/command_bot.py` (or `<name>_command.py` + registrar when the capability has several) |
| A scheduled job | `<capability>/task_bot.py` with `tasks.loop`, `before_loop` and `cog_unload` |
| A reaction to a Discord event (join, message...) | `<capability>/event_bot.py` with `@commands.Cog.listener()` |
| Business rules or state of a domain object | a dataclass in the capability (`community_event.py`), not in the cog |
| Persistence | a `*_dao.py` in the capability; a new table needs `create_table_if_not_exists` and a mapping from/to the domain object |
| A call to an external API | a `*_service.py` in the capability (or `utils/` if two capabilities need it) |
| Message text longer than a line | `<capability>/<name>_message.md` + `load_message` |
| A helper two capabilities need | `src/utils/` |
| A config value or id | env var: `.env.example`, `docker-compose.yml`, `infra/index.js`, README table |
| A new Python dependency | `requirements.txt` pinned with `==`; Dependabot keeps it updated |
| Azure resources | `infra/index.js`, deployed by the manual `infra.yml` workflow |

## Adding a capability

1. Create `src/usescases/<capability>/` and the cog file with the right suffix and a `setup(bot)` at the top.
2. Put rules in a domain object, I/O in a DAO or service, and keep the cog thin.
3. Read and validate env vars in `__init__`; add each new one to `.env.example`, `docker-compose.yml`, `infra/index.js` and the README.
4. Log with the prefix of the trigger: `[BOT][COMMAND][NAME]`, `[BOT][TASK][NAME]`, `[BOT][EVENT][NAME]`, `[SERVICES][NAME]`; `debug` for flow, `info` for effects, `warning` for ignored input or misconfiguration, `exception` inside `except`.
5. If the command is user- or admin-facing, set `help=` (pt-PT) and `extras=` so `/help` shows it.
6. Start the bot against a test guild (and Azurite if it uses the table) and check the log for `Loaded "usescases.<capability>...."`.

## Example

Illustrative only: `birthdays` is made up to show the pattern. The task orchestrates, the DAO owns storage, the dataclass owns the rule.

```python
# src/usescases/birthdays/birthday.py: the rule lives with the data
@dataclass
class Birthday:
    member_id: str
    month: int
    day: int

    def is_today(self, now: datetime) -> bool:
        return (self.month, self.day) == (now.month, now.day)
```

```python
# src/usescases/birthdays/task_bot.py: orchestrates, contains no storage or parsing
import logging
import os
from datetime import datetime
import discord
from discord.ext import tasks, commands
from usescases.birthdays.birthdays_dao import birthdays_dao
from utils.timezones import get_brazil_timezone

logger = logging.getLogger(__name__)


async def setup(bot):
    await bot.add_cog(BirthdaysTaskBot(bot))


class BirthdaysTaskBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        raw = os.environ.get('BIRTHDAYS_CHANNEL_ID', '').strip()
        self.channel_id = int(raw) if raw.isdigit() else 0
        if not self.channel_id:
            logger.warning('[BOT][TASK][BIRTHDAYS] BIRTHDAYS_CHANNEL_ID is not set. Task will not run.')
            return
        self.announce.start()

    def cog_unload(self):
        self.announce.cancel()

    @tasks.loop(hours=24)
    async def announce(self):
        try:
            now = datetime.now(get_brazil_timezone())
            for birthday in birthdays_dao.get_all():
                if birthday.is_today(now):
                    channel = self.bot.get_channel(self.channel_id) or await self.bot.fetch_channel(self.channel_id)
                    await channel.send(f'🎂 <@{birthday.member_id}>', allowed_mentions=discord.AllowedMentions(users=True))
        except Exception:
            logger.exception('[BOT][TASK][BIRTHDAYS] Error in announce task')

    @announce.before_loop
    async def before_announce(self):
        await self.bot.wait_until_ready()
```

## Conventions

* Four-space indentation, single quotes, f-strings, type hints where the neighbouring code has them. Match the surrounding file; there is no formatter or linter configured.
* Private methods use a double underscore (`__parse_channel_id`), as in the existing cogs.
* Admin commands import the DAO lazily inside the command (`from usescases.community_events.community_events_dao import community_events_dao`) because importing it connects to Azure Storage; if the connection fails the bot must still start, so keep that guard.
* Dates from the website are naive and mean São Paulo time; compare with `get_brazil_timezone()` and use `utils/timezones.py` rather than creating `ZoneInfo` objects in place.
* Pin Docker base and dependencies exactly (`requirements.txt`, `Dockerfile`); version is injected as `BOT_VERSION` at image build.

## Checklist

- [ ] The cog file ends in `command_bot.py`, `task_bot.py` or `event_bot.py` and defines `setup(bot)`.
- [ ] Rules are in a domain object, I/O is in a DAO or service, and the cog only orchestrates.
- [ ] No blocking calls in handlers or loops; each loop iteration and external call has its own `try/except` with `logger.exception`.
- [ ] New env vars are validated at init, default safely, and appear in `.env.example`, `docker-compose.yml`, `infra/index.js` and the README.
- [ ] `allowed_mentions` is explicit on every send, and no secret or token reaches a log line.
- [ ] User-facing text is pt-PT; `help=` and `extras=` are set so `/help` lists the command.
- [ ] The bot starts, logs the extension as loaded, and `docker build .` still passes.
