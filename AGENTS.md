# AGENTS.md

## Project Overview

Discord bot of the Craft & Code Club community ([craftcodeclub.io](https://craftcodeclub.io)):
it welcomes new members, answers a few commands, and keeps the server in sync with the
community events published on the website (Discord scheduled events and reminders). It is a
long-running Python process that connects out to the Discord gateway: there is no HTTP server.
It runs as one container on Azure Container Apps and stores event state in Azure Table Storage.
Setup guides are in [`docs/`](docs) and infrastructure notes in [`infra/README.md`](infra/README.md).

### Tech Stack

- Python 3.15 and `discord.py` 2.x (Cogs, `commands.Bot`, `tasks.loop`), `aiohttp` for HTTP
- Azure Table Storage through `azure-data-tables` (Azurite locally)
- `python-dotenv` for local configuration
- Docker (`python:3.15-slim`), published to Docker Hub and deployed to Azure Container Apps
- Pulumi (JavaScript) in `infra/` for the Azure resources
- GitHub Actions: semantic-release, image publish and deploy, Docker build check, CodeQL, SonarCloud, Pulumi

### Features

- Welcome flow when a member joins: optional public message, optional private admin notice, and a DM.
- `/rules` and `/help` (the list is built from each command's `help=` and `extras=`).
- Admin commands, DM-only and restricted to server administrators: `/info`, `/version`,
  `/server-status`, `/add-role`, `/bot-permissions-diagnostic`, `/role-members`, `/send-msg`, `/schedule-msg`, `/schedule-msg-list`, `/schedule-msg-details`,
  `/schedule-msg-delete`, `/schedule-msg-test`, `/events`, `/event`, `/event-reminders`,
  `/event-notify`, `/event-add-session-link`, `/event-add-recording-link`.
- Community events: every 3 hours fetch the future events from the website, create or replace the
  Discord scheduled event, and persist them; every 15 minutes post a reminder
  (1 week, 3 days, 1 day, 1 hour) once per reminder.
- Scheduled messages: every minute post the due ones (stored with their files in Azure Table Storage).
- Server report: every day at 22:00 UTC post to `LOGS_CHANNEL_ID` what needs attention (members
  without a role), only when there is something.
- Optional forwarding of WARNING and above logs to a Discord channel (`LOGS_CHANNEL_ID`).

## Commands

### Setup

On Windows run `./init-env.ps1`, on macOS and Linux `./init-env.sh`. They create `.env` from
`.env.example` (or from the main worktree), create `.venv` and run `pip install -r requirements.txt`.
This is also what a new git worktree needs. Create the bot and token with
[`docs/CreateDiscordBot.md`](docs/CreateDiscordBot.md).

### Run

There are two ways to run the bot locally.

**Dependencies in containers, app local** (preferred for testing and debugging, it allows
breakpoints and fast restarts). The dependencies must be running first: start Azurite (the Azure
Table emulator, port 10002), then run the bot from `src/`. Installing the Python packages and
running the app locally must always happen inside the Python virtual environment (`.venv`), never
with the global interpreter. `init-env` creates it; to create, activate, update or remove it
manually, follow [`docs/PythonEnvironment.md`](docs/PythonEnvironment.md).

```bash
.\.venv\Scripts\Activate.ps1          # 0. activate the virtual environment (Windows PowerShell; macOS/Linux: source .venv/bin/activate)
docker compose up -d azurite          # 1. dependencies first: local Azure Table emulator (port 10002)
cd src && python main.py              # 2. the bot (or the "Python: Discord Bot (debug)" launch in VS Code)
```

**Everything containerized**: one command builds and runs the dependencies and the bot, all in
containers (closest to production, slower to iterate):

```bash
docker-compose up --build             # bot and Azurite, both in containers
```

Configuration is only through environment variables, listed with comments in
[`.env.example`](.env.example). `DISCORD_API_TOKEN` is required (the bot exits without it). The
others are optional and each feature degrades to a logged warning when its variable is missing:
`AZURE_STORAGE_CONNECTION_STRING` (use the Azurite connection string locally),
`COMMUNITY_EVENTS_CHANNEL_ID`, `LOGS_CHANNEL_ID`, `SAY_HI_CHANNEL`, `WELCOME_MESSAGE_ENABLED`,
`WELCOME_CHANNEL_ID`, `ADMIN_JOIN_NOTIFICATION_ENABLED`, `ADMIN_JOIN_NOTIFICATION_CHANNEL_ID`,
`LOG_LEVEL`, `SCHEDULE_MSG_MAX_DELAY_MINUTES`. Some code also reads `WELCOME_DELAY_SECONDS`, `ADD_ROLE_ALL_MAX_MEMBERS` and
`STATUS_MAX_MEMBERS`, which are not in `.env.example` yet. Never commit `.env`.

### Check

There is no linter, and tests (`tests/`, run by the Tests workflow) cover only part of the bot. A change
is validated by (with `.venv` active):

```bash
python -m compileall src              # syntax check
pip install -r requirements-dev.txt   # once: pytest
python -m pytest                      # what the Tests workflow runs on every PR
docker build .                        # what the Docker Build Test workflow runs on every PR
```

Then start the bot against a test server and exercise the affected command, task or event, and
read the log for `[BOT][STARTUP][EXTENSIONS] Loaded "..."` (a cog whose file name does not end in
`command_bot.py`, `task_bot.py` or `event_bot.py` is silently skipped, and a cog that fails to
load is only logged). Event features need Azurite running.

## Project Structure

```text
src/
  main.py                    # entry point: .env, logging, start the bot
  services/discord_bot.py    # DiscordBot class, intents, extension auto-loading
  usescases/                 # one folder per capability (admin, community_events, scheduled_messages, new_member, server_report, help, rules)
  utils/                     # logger, message loader, timezones, image download, Discord log handler
infra/                       # Pulumi program for Azure (Storage, Container Apps)
docs/                        # setup guides (ADRs/ and Implementation/ are created on first use)
Dockerfile  docker-compose.yml  requirements.txt  .releaserc.cjs
```

The detailed layout of `src/usescases/` and where each kind of code goes is in the
[`project-architecture`](.claude/skills/project-architecture/SKILL.md) skill.

## Architecture & Code Style

- Python with four-space indentation and single quotes; match the file you are editing. There is
  no formatter or linter, so don't reformat code you aren't changing.
- Features are Cogs in `src/usescases/<capability>/`, loaded automatically by file-name suffix
  (`command_bot.py`, `task_bot.py`, `event_bot.py`), each with `async def setup(bot)`.
- Cogs orchestrate; rules live in domain objects, persistence in a DAO, external calls in a service.
- Everything is async. Never block the event loop (`requests`, `time.sleep`, big file reads in a handler).
  Contain failures: one `try/except` with `logger.exception` per task iteration and external call.
- Configuration comes from environment variables, validated at start with a safe default (channel
  ids must be digits, feature flags default off). Never hard-code ids or tokens, and never log a secret.
- Always pass explicit `allowed_mentions`. Admin commands are DM-only and check `is_server_admin`.
- User-facing text is in European Portuguese (pt-PT); code, logs and docs are in English.
- Log with the prefix of the trigger (`[BOT][COMMAND][NAME]`, `[BOT][TASK][NAME]`,
  `[BOT][EVENT][NAME]`, `[SERVICES][NAME]`).
- Before adding a capability, command, task, DAO, service, helper or env var, use the
  [`project-architecture`](.claude/skills/project-architecture/SKILL.md) skill.

## Session Workflow

Each session keeps its plan, questions and notes in local files under
`docs/sessions/` (never committed), so any agent can resume it. Ask about doubts
and get the plan approved before writing code. Don't make breaking changes
without approval, report bugs instead of fixing them, and log off-path technical
debt. Use the [`session-workflow`](.claude/skills/session-workflow/SKILL.md)
skill for the full process.

## Agent Skills

Use the applicable skills under `.claude/skills/`:

- [`project-architecture`](.claude/skills/project-architecture/SKILL.md) when
  adding a capability, command, task, event listener, DAO, service, helper, env var or
  deciding where code goes.
- [`session-workflow`](.claude/skills/session-workflow/SKILL.md) when starting or
  resuming a session, recording questions and gaps, or planning.
- [`git-commit`](.claude/skills/git-commit/SKILL.md) for commit conventions.
- [`pr-watch`](.claude/skills/pr-watch/SKILL.md) right after opening a pull request, to follow
  its review comments and checks until resolved.
- [`grill-me`](.claude/skills/grill-me/SKILL.md) and
  [`grilling`](.claude/skills/grilling/SKILL.md) to stress-test a plan or design.

## Commits and Releases

Releases are automated with semantic-release on every push to `main`
([`.releaserc.cjs`](.releaserc.cjs)), so commit messages drive the version and the changelog:

- Use Conventional Commits: `feat` (minor), `fix`, `refactor` and `perf` (patch),
  `docs`, `build` (dependency bumps), and `chore`, `style`, `test` and `ai` (no
  release, hidden from the changelog). Use `ai` for AI tooling changes (skills,
  `AGENTS.md`, prompts, agent config). Mark breaking changes with `BREAKING CHANGE:`.
- Never edit `CHANGELOG.md` by hand. The release job does it (commit
  `chore(release): <version> [skip ci]`). A published release triggers `publish.yml`, which builds
  the image (the release tag becomes `BOT_VERSION`), pushes it to Docker Hub and deploys it.
- Infrastructure changes in `infra/` are applied manually with the `Infra` workflow, not by a release.
- Dependabot keeps `requirements.txt`, the `Dockerfile` and GitHub Actions up to date,
  using the `build` prefix. Pin Python dependencies with `==`.
- CI installs from `requirements-dev.lock` (hashes). Regenerate it, with the command in its header,
  whenever `requirements.txt` or `requirements-dev.txt` changes, Dependabot pull requests included.

## Boundaries

- **ALWAYS** follow the [Session Workflow](#session-workflow) before writing
  code. **NEVER** start implementing without an approved plan.
- **ALWAYS** keep commits atomic and self-contained.
- After completing and validating changes, prepare a commit and request human
  review and approval before creating it.
- **NEVER** commit a change that doesn't compile or whose Docker image doesn't build: run the
  [Check](#check) steps first.
- **NEVER** hide a failure by disabling a check or swallowing an exception without logging it.
  **ALWAYS** investigate and fix the cause.
- **ALWAYS** keep a new or renamed environment variable in sync in `.env.example`,
  `docker-compose.yml`, `infra/index.js` (and `.github/workflows/infra.yml` for GitHub vars and secrets)
  and the README. Renaming or removing one is a breaking change: ask first.
- **ALWAYS** document how a significant feature works in `docs/Implementation/` and a
  significant design decision in `docs/ADRs/` (numbered `NNNN.Name.md`; create the folder on first
  use). Update this `AGENTS.md` only when the stack, commands, architecture or conventions for
  contributors change.
- **NEVER** commit secrets (Discord token, storage keys, Pulumi and Azure credentials). Use `.env`
  locally and GitHub secrets for CI. The Azurite connection string in `docker-compose.yml` is
  the public emulator key and is the only exception.
- **NEVER** add a dependency without a clear reason, and never change the Docker base image or the
  Python version without approval.
