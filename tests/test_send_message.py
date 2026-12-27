"""
Tests of `/send-msg`: the real discord.py argument parsing and the command body, with fake Discord objects.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.ext.commands.view import StringView

from usescases.admin.send_message_command import SendMessageCommandBot


def make_channel(channel_id, name, guild, **denied):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name, channel.guild = channel_id, name, guild
    granted = dict(view_channel=True, send_messages=True, attach_files=True, mention_everyone=True)
    channel.permissions_for.return_value = discord.Permissions(**{**granted, **denied})
    channel.send = AsyncMock(return_value=MagicMock(jump_url='https://discord.com/channels/1/2/3'))
    return channel


def make_guild(*channels, admin=True, roles=()):
    """`channels` are (id, name) or (id, name, denied_permissions) tuples."""
    guild = MagicMock()
    guild.name, guild.filesize_limit = 'guild', 10 * 1024 * 1024
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions(administrator=admin))
    guild.text_channels = [make_channel(c[0], c[1], guild, **(c[2] if len(c) > 2 else {})) for c in channels]
    guild.voice_channels, guild.stage_channels, guild.threads = [], [], []
    guild.get_channel_or_thread = lambda i: next((c for c in guild.text_channels if c.id == i), None)
    guild.get_role = lambda i: next((r for r in roles if r.id == i), None)
    return guild


def make_attachment(filename='image.png', size=10):
    attachment = MagicMock(filename=filename, size=size)
    attachment.is_spoiler.return_value = False
    attachment.to_file = AsyncMock(return_value=f'file:{filename}')
    return attachment


@pytest.fixture
def guild():
    return make_guild((10, 'geral'), (11, 'restrito', {'mention_everyone': False}))


def run(message, *guilds, attachments=()):
    """Invokes the command with `message`. Returns (sends by channel id, reply to the author)."""
    cog = SendMessageCommandBot(MagicMock(guilds=list(guilds)))
    command = cog.send_msg
    command.cog = cog

    ctx = MagicMock()
    ctx.author.send = AsyncMock()
    ctx.message.attachments = list(attachments)
    ctx.view = StringView(message)
    ctx.view.skip_string('/send-msg')

    async def invoke():
        await command._parse_arguments(ctx)
        await command.callback(*ctx.args, **ctx.kwargs)

    asyncio.run(invoke())

    sends = {c.id: c.send.await_args for g in guilds for c in g.text_channels if c.send.await_count}
    reply = ctx.author.send.await_args.args[0] if ctx.author.send.await_count else None
    return sends, reply


RAW_MESSAGE = 'Olá "mundo" 🎉 <:cc:123>\n\n  - item\n```py\nx = 1\n```\nhttps://craftcodeclub.io'


@pytest.mark.parametrize('command, content', [
    (f'/send-msg #geral {RAW_MESSAGE}', RAW_MESSAGE),
    ('/send-msg #GERAL oi', 'oi'),
    ('/send-msg 10 oi', 'oi'),
    ('/send-msg <#10> oi', 'oi'),
    ('/send-msg #geral\n  indented', '  indented'),
    ('/send-msg #geral @everyone oi', '@everyone oi'),
    ('/send-msg 10 ' + 'a' * 2000, 'a' * 2000),
])
def test_sends_the_message_as_typed(guild, command, content):
    sends, reply = run(command, guild)

    assert list(sends) == [10]
    assert sends[10].args == (content,)
    assert reply.startswith('✅')


def test_all_mentions_notify(guild):
    sends, _ = run('/send-msg 10 @everyone <@5>', guild)

    mentions = sends[10].kwargs['allowed_mentions']
    assert (mentions.everyone, mentions.users, mentions.roles) == (True, True, True)


@pytest.mark.parametrize('command, error', [
    ('/send-msg', 'Uso incorreto'),
    ('/send-msg #geral', 'Uso incorreto'),
    ('/send-msg #nada oi', 'Canal não encontrado'),
    ('/send-msg geral oi', 'Canal não encontrado'),
    ('/send-msg 999 oi', 'Canal não encontrado'),
    ('/send-msg 10 ' + 'a' * 2001, '2001'),
    ('/send-msg #restrito @everyone oi', 'Mention Everyone'),
    ('/send-msg #restrito @here oi', 'Mention Everyone'),
])
def test_sends_nothing_and_explains_why(guild, command, error):
    sends, reply = run(command, guild)

    assert sends == {}
    assert error in reply


def test_non_mentionable_role_needs_the_mention_permission():
    role = MagicMock(id=7, mentionable=False)
    guild = make_guild((10, 'geral', {'mention_everyone': False}), roles=[role])

    sends, reply = run('/send-msg 10 <@&7> oi', guild)

    assert sends == {}
    assert 'Mention Everyone' in reply


def test_duplicate_channel_name_lists_the_ids():
    sends, reply = run('/send-msg #geral oi', make_guild((10, 'geral')), make_guild((20, 'geral')))

    assert sends == {}
    assert '`10`' in reply and '`20`' in reply


def test_cannot_post_in_a_server_without_admin_rights():
    sends, reply = run('/send-msg 20 oi', make_guild((10, 'geral')), make_guild((20, 'other'), admin=False))

    assert sends == {}
    assert 'Canal não encontrado' in reply


def test_non_admin_is_ignored():
    sends, reply = run('/send-msg 10 oi', make_guild((10, 'geral'), admin=False))

    assert sends == {}
    assert reply is None


def test_forwards_a_message_with_only_files(guild):
    sends, _ = run('/send-msg 10', guild, attachments=[make_attachment()])

    assert sends[10].args == (None,)
    assert sends[10].kwargs['files'] == ['file:image.png']


def test_rejects_a_file_over_the_server_limit(guild):
    big = make_attachment('big.zip', size=11 * 1024 * 1024)

    sends, reply = run('/send-msg 10 oi', guild, attachments=[big])

    assert sends == {}
    assert 'big.zip' in reply


def test_reports_a_failed_send(guild):
    guild.text_channels[0].send.side_effect = RuntimeError('boom')

    _, reply = run('/send-msg 10 oi', guild)

    assert 'Não foi possível enviar' in reply
