"""
Tests that the Discord error code of a failure reaches the log channel.
"""
import asyncio
import logging
import sys
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.ext import commands

from services.discord_bot import DiscordBot
from usescases.admin.server_status_command import ServerStatusCommandBot
from usescases.help.command_bot import HelpCommandBot
from usescases.new_member.event_bot import NewMemberEventBot
from utils.discord_log_handler import DiscordLogHandler


def missing_permissions():
    response = MagicMock(status=403, reason='Forbidden')
    return discord.Forbidden(response, {'code': 50013, 'message': 'Missing Permissions'})


def sent_to_log_channel(record):
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()

    async def emit():
        bot = MagicMock()
        bot.get_channel.return_value = channel
        DiscordLogHandler(bot, 1, asyncio.get_running_loop()).emit(record)
        for _ in range(5):
            await asyncio.sleep(0)

    asyncio.run(emit())
    return channel.send.await_args.args[0]


def test_the_error_code_survives_a_long_traceback():
    try:
        raise missing_permissions()
    except discord.Forbidden:
        record = logging.LogRecord('bot', logging.ERROR, __file__, 1, 'x' * 3000, None, sys.exc_info())

    sent = sent_to_log_channel(record)

    assert len(sent) <= 2000
    assert sent.startswith('```\nForbidden: 403 Forbidden (error code: 50013): Missing Permissions\n')


def test_an_unhandled_command_error_logs_the_command_user_and_code(caplog):
    context = MagicMock()
    context.command.qualified_name = 'add-role'
    context.author.name = 'ana'

    asyncio.run(DiscordBot().on_command_error(context, commands.CommandInvokeError(missing_permissions())))

    [record] = [r for r in caplog.records if r.name == 'root']
    assert 'Command "add-role" invoked by "ana" failed' in record.getMessage()
    assert 'error code: 50013' in record.getMessage()
    assert isinstance(record.exc_info[1], discord.Forbidden)


def test_server_status_logs_the_code_when_members_cannot_be_fetched(caplog):
    async def fetch_members(limit):
        raise missing_permissions()
        yield

    guild = MagicMock(member_count=1, fetch_members=fetch_members)

    status, _ = asyncio.run(ServerStatusCommandBot(MagicMock())._build_guild_status(guild))

    assert 'sem permissão' in status
    assert 'code 50013: Missing Permissions' in caplog.text


def test_help_logs_the_code_when_the_dm_is_refused(caplog):
    cog = HelpCommandBot(MagicMock(guilds=[], commands=[]))
    context = MagicMock(guild=None)
    context.author.send = AsyncMock(side_effect=missing_permissions())

    asyncio.run(cog.help.callback(cog, context))

    assert 'code 50013: Missing Permissions' in caplog.text


def test_welcome_logs_the_code_when_the_dm_is_refused(caplog):
    cog = NewMemberEventBot(MagicMock())
    member = MagicMock()
    member.name = 'ana'
    member.send = AsyncMock(side_effect=missing_permissions())

    asyncio.run(cog._NewMemberEventBot__send_dm_welcome(member))

    assert 'code 50013: Missing Permissions' in caplog.text
