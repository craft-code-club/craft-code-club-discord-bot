"""
Tests of `/bot-permissions-diagnostic` with fake Discord objects.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from usescases.admin.bot_permissions_command import BotPermissionsCommandBot, parse_query, permission_names


class Role:
    def __init__(self, name, position, managed=False, default=False):
        self.name, self.position, self.managed, self.default, self.id = name, position, managed, default, position

    def __gt__(self, other):
        return self.position > other.position

    def is_default(self):
        return self.default


def make_guild(granted=None, mfa=False, channel_permissions=None, denied=None):
    """`denied` maps 'everyone', 'role' or 'bot' to the permission its channel rule denies."""
    roles = [
        Role('@everyone', 0, default=True), Role('member', 2), Role('membro apoiador', 3), Role('linked', 4, managed=True),
        Role('CodeCraftyBot', 7), Role('Admin', 8),
    ]
    guild = MagicMock(roles=roles, owner_id=1, mfa_level=discord.MFALevel.require_2fa if mfa else discord.MFALevel.disabled)
    guild.name = 'guild'
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions(administrator=True))
    guild.get_role = lambda i: next((r for r in roles if r.id == i), None)
    guild.me.id = 99
    guild.me.top_role = roles[4]
    guild.me.roles = [roles[0], roles[4]]
    guild.default_role = roles[0]
    guild.me.guild_permissions = discord.Permissions(manage_roles=True, send_messages=True) if granted is None else granted

    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name, channel.guild = 10, 'anuncios', guild
    channel.permissions_for.return_value = channel_permissions or discord.Permissions.none()
    targets = {'everyone': roles[0], 'role': roles[4], 'bot': guild.me}
    rules = {targets[who]: discord.PermissionOverwrite(**{name: False}) for who, name in (denied or {}).items()}
    channel.overwrites_for = lambda target: rules.get(target, discord.PermissionOverwrite())
    guild.text_channels, guild.voice_channels, guild.stage_channels, guild.threads = [channel], [], [], []
    guild.get_channel_or_thread = lambda i: channel if i == 10 else None
    return guild


def run(text, guild=None):
    cog = BotPermissionsCommandBot(MagicMock(guilds=[guild or make_guild()]))
    context = MagicMock()
    context.author.send = AsyncMock()

    asyncio.run(cog.diagnostic.callback(cog, context, text=text))

    return '\n'.join(call.args[0] for call in context.author.send.await_args_list)


def test_without_arguments_shows_what_the_bot_needs():
    reply = run('')

    assert 'CodeCraftyBot, posição 7' in reply
    assert '✅ Manage Roles' in reply and '❌ Mention Everyone' in reply


def test_list_shows_every_permission_once():
    reply = run('list')

    assert '✅ `manage_roles` (Manage Roles)' in reply
    assert '❌ `manage_guild` (Manage Server)' in reply
    assert 'manage_emojis`' not in reply
    values = [discord.Permissions.VALID_FLAGS[name] for name in permission_names()]
    assert len(values) == len(set(values))


def test_list_granted_shows_only_what_the_bot_has():
    reply = run('List  Granted')

    assert reply.splitlines()[1:] == ['✅ `manage_roles` (Manage Roles)', '✅ `send_messages` (Send Messages)']


def test_list_granted_without_any_permission():
    reply = run('list granted', make_guild(granted=discord.Permissions(view_channel=False)))

    assert 'não tem nenhuma permissão' in reply


@pytest.mark.parametrize('text, expected', [
    ('manage_roles member', ('manage_roles', 'member')),
    ('Manage Roles membro apoiador', ('manage_roles', 'membro apoiador')),
    ('Manage Server', ('manage_guild', '')),
    ('Mention @everyone, @here, and All Roles #geral', ('mention_everyone', '#geral')),
    ('voar', (None, 'voar')),
])
def test_reads_the_permission_and_the_target(text, expected):
    assert parse_query(text) == expected


@pytest.mark.parametrize('text, expected', [
    ('manage_roles', '✅ O bot tem a permissão Manage Roles no servidor'),
    ('mention_everyone', '❌ O bot não tem a permissão Mention Everyone no servidor'),
    ('manage_roles member', '➡️ O bot consegue atribuir este role'),
    ('manage_roles <@&2>', '➡️ O bot consegue atribuir este role'),
    ('manage_roles Admin', 'Sobe o role CodeCraftyBot acima de "Admin"'),
    ('manage_roles CodeCraftyBot', 'igual a, e não acima,'),
    ('manage_roles linked', '❌ Role é gerido por uma integração'),
    ('manage_roles @everyone', '@everyone não pode ser atribuído'),
    ('manage_roles xpto', 'Role não encontrado'),
    ('send_messages member', 'Só `manage_roles` aceita um role'),
    ('send_messages #anuncios', '50001 (Missing Access)'),
    ('mention_everyone', 'nenhum role do bot tem Mention Everyone'),
    ('manage_roles Admin', '50013 (Missing Permissions)'),
    ('send_messages 10', '❌ O bot não tem esta permissão neste canal'),
    ('send_messages #nada', 'Canal não encontrado'),
    ('manage_role member', 'Querias dizer `manage_roles`?'),
    ('voar', 'Permissão desconhecida: `voar`'),
])
def test_answers_the_query(text, expected):
    assert expected in run(text)


def test_without_manage_roles_the_role_cannot_be_assigned():
    reply = run('manage_roles member', make_guild(granted=discord.Permissions(send_messages=True)))

    assert 'Ativa Manage Roles' in reply


def test_allowed_in_the_channel():
    reply = run('send_messages #anuncios', make_guild(channel_permissions=discord.Permissions(send_messages=True)))

    assert '✅ O bot tem esta permissão neste canal' in reply


def test_warns_when_the_server_requires_2fa():
    assert '2FA' in run('manage_roles member', make_guild(mfa=True))
    assert '2FA' not in run('send_messages', make_guild(mfa=True))


def test_non_admin_is_ignored():
    guild = make_guild()
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions.none())

    assert run('', guild) == ''


VISIBLE = discord.Permissions(view_channel=True)


@pytest.mark.parametrize('denied, cause, fix', [
    ({'everyone': 'send_messages'}, 'o role @everyone nega Send Messages', 'ao role CodeCraftyBot'),
    ({'role': 'send_messages', 'everyone': 'send_messages'}, 'o role CodeCraftyBot nega', 'ao role CodeCraftyBot'),
    ({'bot': 'send_messages'}, 'o próprio bot nega', 'retira a negação'),
])
def test_names_the_channel_rule_that_denies(denied, cause, fix):
    reply = run('send_messages #anuncios', make_guild(channel_permissions=VISIBLE, denied=denied))

    assert cause in reply and fix in reply
    assert '50013' in reply


def test_explains_a_channel_the_bot_cannot_see():
    reply = run('send_messages #anuncios', make_guild(denied={'everyone': 'view_channel'}))

    assert 'nem sequer vê este canal' in reply
    assert 'o role @everyone nega View Channels' in reply
    assert '50001' in reply


def test_explains_a_permission_that_depends_on_sending():
    reply = run('attach_files #anuncios', make_guild(channel_permissions=VISIBLE, denied={'everyone': 'send_messages'}))

    assert 'depende de Send Messages' in reply
    assert 'o role @everyone nega Send Messages' in reply


def test_a_missing_mention_permission_raises_no_error():
    reply = run('mention_everyone')

    assert 'Erro esperado: nenhum' in reply
    assert '50013' not in reply
