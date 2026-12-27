# Craft & Code Club - Discord Bot

A Discord bot for the Craft & Code Club community with automated features and interactive commands.

## Features

- **Welcome Messages**: Greets new members with a direct message, and optionally with a public message and a private admin notice
- **Rules and Help**: `/rules` sends the server rules and `/help` lists the commands available to the user
- **Community Events**: Keeps Discord scheduled events in sync with the events published on [craftcodeclub.io](https://craftcodeclub.io) and posts reminders (1 week, 3 days, 1 day and 1 hour before)
- **Admin Commands**: DM-only commands for server administrators (bot info and version, server status, add roles, send or schedule messages to channels, list events, add session and recording links)
- **Channel Logs**: Optionally forwards warnings and errors to a Discord channel

## Commands

Commands use the `/` prefix (or a mention of the bot). Send `/help` to the bot to see the ones you can use.

| Command | Who | Where |
|---|---|---|
| `/help` | everyone | server and DM |
| `/rules` | everyone | server and DM |
| `/info`, `/version`, `/server-status` | administrators | DM |
| `/add-role` | administrators | DM |
| `/bot-permissions-diagnostic [permission \| list \| list granted] [role \| #channel]` | administrators | DM |
| `/role-members [role \| {no-role}]` | administrators | DM |
| `/send-msg <channel> <message>` | administrators | DM |
| `/schedule-msg <yyyy-MM-dd HH:mm> <channel> <message>` (UTC) | administrators | DM |
| `/schedule-msg-list`, `/schedule-msg-details <id>`, `/schedule-msg-delete <id>` | administrators | DM |
| `/schedule-msg-test <id> [channel] [-f]` | administrators | DM |
| `/events`, `/event <eventId>` | administrators | DM |
| `/event-reminders [eventId]`, `/event-notify <eventId>` | administrators | DM |
| `/event-add-session-link`, `/event-add-recording-link` | administrators | DM |

## Steps to create a Discord Bot

* [Create an application in Discord](./docs/CreateDiscordBot.md)
* [Setup Python environment](./docs/PythonEnvironment.md)
* [Configure Environment Variables](#configure-environment-variables)
* [Run the bot](#run-the-bot)

## Configure Environment Variables

1. Copy the example environment file (or run `./init-env.ps1` on Windows, `./init-env.sh` on macOS and Linux, which also creates the virtual environment and installs the packages):

```bash
cp .env.example .env
```

2. Edit the `.env` file with your configuration:

| Variable | Required | Description |
|---|---|---|
| `DISCORD_API_TOKEN` | yes | Bot token from the Discord Developer Portal |
| `DISCORD_APPLICATION_ID`, `DISCORD_PUBLIC_KEY` | no | Application identifiers used by the deployment |
| `AZURE_STORAGE_CONNECTION_STRING` | for events and scheduled messages | Azure Table Storage connection string (Azurite locally) |
| `COMMUNITY_EVENTS_CHANNEL_ID` | for events | Channel where event reminders are posted and whose server hosts the scheduled events |
| `LOGS_CHANNEL_ID` | no | Channel that receives WARNING and above logs, event-created notices, missed scheduled messages and the daily server report (22:00 UTC) |
| `SCHEDULE_MSG_MAX_DELAY_MINUTES` | no | How late a scheduled message may still be sent (default `10`) |
| `SAY_HI_CHANNEL` | no | Channel mentioned inside the welcome text |
| `WELCOME_MESSAGE_ENABLED`, `WELCOME_CHANNEL_ID` | no | Enable the public welcome message (default `false`) and where to post it |
| `ADMIN_JOIN_NOTIFICATION_ENABLED`, `ADMIN_JOIN_NOTIFICATION_CHANNEL_ID` | no | Enable a private admin notice when someone joins (default `false`) and where to post it |
| `LOG_LEVEL` | no | `DEBUG`, `INFO` (default), `WARNING`, `ERROR` or `CRITICAL` |

## Install the required packages

```bash
pip install -r requirements.txt
```

## Run the bot

The events feature stores its state in Azure Table Storage. Locally, use the Azurite emulator:

```bash
docker compose up -d azurite
```

Then use this connection string in `.env`:

```text
AZURE_STORAGE_CONNECTION_STRING=DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;TableEndpoint=http://127.0.0.1:10002/devstoreaccount1;
```

Start the bot from the `src` folder (or use the `Python: Discord Bot (debug)` launch configuration in VS Code):

```bash
cd src
python main.py
```

Or run the bot and Azurite together in containers:

```bash
docker-compose up --build
```

## Project Layout

The code is organised by what the bot does, under `src/usescases/`. The architecture rules, the
conventions and the contribution workflow are in [AGENTS.md](./AGENTS.md) and
[CONTRIBUTING.md](./CONTRIBUTING.md). Infrastructure (Azure, Pulumi) is described in
[infra/README.md](./infra/README.md).

## References
- [discord.py](https://discordpy.readthedocs.io/en/stable/)
- [Discord Bot Documentation](https://discord.com/developers/docs/intro)
- [Docker Image](https://hub.docker.com/r/craftcodeclub/discord-bot)
