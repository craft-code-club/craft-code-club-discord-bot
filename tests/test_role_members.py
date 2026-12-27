"""
Tests of `/role-members` and of the daily server report with fake Discord objects.
"""
import asyncio
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.ext import tasks

from usescases.admin.role_members_command import RoleMembersCommandBot
from usescases.server_report.task_bot import ServerReportTaskBot
from utils import timezones
from utils.members import joined_at


class Role:
    def __init__(self, name, position, default=False, bot_managed=False):
        self.name, self.position, self.default, self.bot_managed = name, position, default, bot_managed
        self.id = 100 + position

    def is_default(self):
        return self.default

    def is_bot_managed(self):
        return self.bot_managed


EVERYONE = Role('@everyone', 0, default=True)
MEMBER = Role('member', 1)
ADMIN = Role('Admin', 2)


JOINED = datetime(2026, 3, 14, 18, 5, 9, tzinfo=timezone.utc)
WHEN = ' - joined 🌐 UTC 2026-03-14 18:05:09 · 🇵🇹 PT 2026-03-14 19:05:09 · 🇧🇷 BR 2026-03-14 15:05:09 · 🇨🇦 CA 2026-03-14 11:05:09'


@pytest.fixture(autouse=True)
def fixed_offsets(request, monkeypatch):
    """The result must not depend on the timezone data of the machine running the tests."""
    if 'real_timezones' in request.keywords:
        return
    for name, hours in (('portugal', 1), ('brazil', -3), ('canada', -7)):
        zone = timezone(timedelta(hours=hours))
        monkeypatch.setattr(timezones, f'get_{name}_timezone', lambda zone=zone: zone)


def person(name, roles=(), nickname=None, bot=False, joined=JOINED):
    member = MagicMock(bot=bot, roles=[EVERYONE, *roles], display_name=nickname or name, joined_at=joined)
    member.name = name
    return member


def make_guild(members, extra_roles=()):
    guild = MagicMock(roles=[EVERYONE, MEMBER, ADMIN, *extra_roles], members=members, chunked=True)
    guild.name = 'guild'
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions(administrator=True))
    guild.get_role = lambda i: next((r for r in guild.roles if r.id == i), None)
    return guild


def people():
    return [
        person('ana_s', [MEMBER], nickname='Ana'), person('rsutil', [MEMBER, ADMIN], nickname='Rui'),
        person('marcos.carraro', nickname='Marcos'), person('robot', bot=True),
    ]


def run(text, guild=None):
    cog = RoleMembersCommandBot(MagicMock(guilds=[guild or make_guild(people())]))
    context = MagicMock()
    context.author.send = AsyncMock()

    asyncio.run(cog.role_members.callback(cog, context, role=text))

    return context.author.send.await_args_list


def reply(text, guild=None):
    return run(text, guild)[0].args[0]


def test_without_argument_lists_every_role_and_those_without_one():
    assert reply('') == '\n'.join([
        '# Utilizadores por role: guild', '',
        '## Admin (1)', '- rsutil ➜ Rui' + WHEN, '',
        '## member (2)', '- ana\\_s ➜ Ana' + WHEN, '- rsutil ➜ Rui' + WHEN, '',
        '## Sem role (1)', '- marcos.carraro ➜ Marcos' + WHEN,
    ])


def test_roles_of_bots_are_left_out():
    assert 'CodeCrafty' not in reply('', make_guild(people(), [Role('CodeCrafty', 3, bot_managed=True)]))


@pytest.mark.parametrize('text', ['MEMBER', '@member', '<@&101>', '101'])
def test_one_role_by_name_mention_or_id(text):
    answer = reply(text)

    assert '## member (2)' in answer
    assert 'Admin' not in answer and 'Sem role' not in answer


def test_every_role_with_the_same_name_is_listed():
    twin = Role('member', 5)
    guild = make_guild(people() + [person('zed', [twin])], [twin])

    answer = reply('member', guild)

    assert '## member (2)' in answer and '## member (1)\n- zed ➜ zed' in answer


def test_a_role_named_with_digits_is_found_by_name():
    year = Role('2024', 4)

    assert '## 2024 (0)' in reply('2024', make_guild(people(), [year]))


def test_no_role_argument():
    answer = reply('{no-role}')

    assert answer.endswith('## Sem role (1)\n- marcos.carraro ➜ Marcos' + WHEN)
    assert 'member' not in answer


def test_a_real_role_with_the_no_role_name_is_shown_too():
    odd = Role('{no-role}', 6)
    guild = make_guild(people() + [person('zed', [odd])], [odd])

    answer = reply('{no-role}', guild)

    assert '## {no-role} (role) (1)\n- zed ➜ zed' in answer
    assert '## Sem role (1)' in answer


def test_unknown_role():
    assert 'Role não encontrado: `xpto`' in reply('xpto')


def test_markdown_in_names_is_escaped():
    answer = reply('{no-role}', make_guild([person('x', nickname='**bold**')]))

    assert '\\*\\*bold\\*\\*' in answer


def test_a_long_list_is_sent_as_a_markdown_file_with_everyone():
    guild = make_guild([person(f'user{i:03}', [MEMBER]) for i in range(200)])

    call = run('member', guild)[0]

    file = call.kwargs['file']
    content = file.fp.read().decode('utf-8')
    assert file.filename == 'role-members.md'
    assert '## member (200)' in content and 'user199 ➜ user199' in content
    assert 'segue no ficheiro' in call.args[0]


def test_non_admin_is_ignored():
    guild = make_guild(people())
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions.none())

    assert run('', guild) == []


def run_report(monkeypatch, members):
    monkeypatch.setenv('LOGS_CHANNEL_ID', '5')
    monkeypatch.setattr(tasks.Loop, 'start', lambda self: None)
    channel = MagicMock(guild=make_guild(members))
    channel.send = AsyncMock()
    cog = ServerReportTaskBot(MagicMock(get_channel=lambda i: channel))

    asyncio.run(cog.report.coro(cog))

    return channel.send


def test_report_lists_the_members_without_role(monkeypatch):
    send = run_report(monkeypatch, people())

    assert send.await_args.args[0] == (
        '# ⚠️ Relatório do servidor: guild\n\n## Sem role (1)\n- marcos.carraro ➜ Marcos' + WHEN)


def test_a_long_report_shows_the_total_and_attaches_everyone(monkeypatch):
    send = run_report(monkeypatch, [person(f'user{i:03}') for i in range(200)])

    file = send.await_args.kwargs['file']
    assert '## Sem role (200)' in send.await_args.args[0]
    assert file.filename == 'server-report.md'
    assert 'user199 ➜ user199' in file.fp.read().decode('utf-8')


def test_report_is_not_sent_when_there_is_nothing_to_warn_about(monkeypatch):
    send = run_report(monkeypatch, [person('ana', [MEMBER]), person('robot', bot=True)])

    send.assert_not_awaited()


def test_report_runs_daily_at_22_utc(monkeypatch):
    monkeypatch.delenv('LOGS_CHANNEL_ID', raising=False)
    cog = ServerReportTaskBot(MagicMock())

    assert cog.report.time == [time(22, tzinfo=timezone.utc)]
    assert not cog.report.is_running()


def test_a_member_without_join_date():
    assert reply('{no-role}', make_guild([person('x', joined=None)])).endswith('- x ➜ x - data desconhecida')


@pytest.mark.real_timezones
def test_join_dates_follow_daylight_saving_time():
    try:
        ZoneInfo('Europe/Lisbon')
    except ZoneInfoNotFoundError:
        pytest.skip('no timezone data on this machine')

    summer = joined_at(person('x', joined=datetime(2026, 7, 1, 12, tzinfo=timezone.utc)))
    winter = joined_at(person('x', joined=datetime(2026, 1, 1, 12, tzinfo=timezone.utc)))

    assert '🇵🇹 PT 2026-07-01 13:00:00' in summer
    assert '🇵🇹 PT 2026-01-01 12:00:00' in winter
