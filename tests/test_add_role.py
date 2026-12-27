"""
Tests of `/add-role` with fake Discord objects.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from usescases.admin.add_role_command import AddRoleCommandBot


def make_member(name, error=None):
    member = MagicMock()
    member.name = name
    member.add_roles = AsyncMock(side_effect=error)
    return member


def add_role_to_all(members):
    role = MagicMock()
    role.name = 'member'
    guild = MagicMock(roles=[role])
    guild.name = 'guild'
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions(administrator=True))

    async def fetch_members(limit):
        for member in members:
            yield member

    guild.fetch_members = fetch_members
    cog = AddRoleCommandBot(MagicMock(guilds=[guild]))
    ctx = MagicMock()
    ctx.author.send = AsyncMock()

    asyncio.run(cog.add_role.callback(cog, ctx, '@all', role_name='member'))

    return ctx.author.send.await_args.args[0]


def http_error(error_class, status):
    return error_class(MagicMock(status=status, reason='error'), 'error')


def test_stops_at_the_first_missing_permission():
    members = [make_member('a'), make_member('b', http_error(discord.Forbidden, 403)), make_member('c')]

    summary = add_role_to_all(members)

    members[2].add_roles.assert_not_awaited()
    assert 'Operação interrompida (1 de 3' in summary


def test_goes_on_after_any_other_error():
    members = [make_member('a', http_error(discord.HTTPException, 500)), make_member('b')]

    summary = add_role_to_all(members)

    members[1].add_roles.assert_awaited_once()
    assert 'adicionado a 1 utilizador(es) (1 falha(s)' in summary
