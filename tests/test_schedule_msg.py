"""
Tests of the scheduled messages: DAO against an in-memory table, commands and task with fake Discord objects.
"""
import asyncio
import re
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from discord.ext.commands.view import StringView

from usescases.scheduled_messages import command_bot, scheduled_messages_dao, task_bot
from usescases.scheduled_messages.scheduled_message import SENDING, ScheduledFile, ScheduledMessage
from utils import timezones


class Entity(dict):
    def __init__(self, data, etag):
        super().__init__(data)
        self.metadata = {'etag': etag}


class FakeTable:
    def __init__(self):
        self.rows, self.version, self.exists = {}, 0, False

    def create_table(self):
        if self.exists:
            raise ResourceExistsError()
        self.exists = True

    def __check_exists(self):
        if not self.exists:
            raise ResourceNotFoundError()

    def __store(self, entity):
        self.version += 1
        self.rows[entity['PartitionKey'], entity['RowKey']] = Entity(entity, str(self.version))
        return {'etag': str(self.version)}

    def create_entity(self, entity):
        self.__check_exists()
        return self.__store(entity)

    def update_entity(self, entity, mode, etag, match_condition):
        current = self.rows.get((entity['PartitionKey'], entity['RowKey']))
        if current is None:
            raise ResourceNotFoundError()
        if current.metadata['etag'] != etag:
            raise ResourceModifiedError()
        return self.__store(entity)

    def get_entity(self, partition_key, row_key):
        self.__check_exists()
        if (partition_key, row_key) not in self.rows:
            raise ResourceNotFoundError()
        return self.rows[partition_key, row_key]

    def query_entities(self, query, select=None):
        self.__check_exists()
        partition = re.fullmatch(r"PartitionKey eq '(.+)'", query)[1]
        return [entity for key, entity in self.rows.items() if key[0] == partition]

    def delete_entity(self, partition_key, row_key, etag=None, match_condition=None):
        current = self.rows.get((partition_key, row_key))
        if etag and current is not None and current.metadata['etag'] != etag:
            raise ResourceModifiedError()
        self.rows.pop((partition_key, row_key), None)


@pytest.fixture
def dao(monkeypatch):
    dao = scheduled_messages_dao.ScheduledMessagesDao(FakeTable())
    monkeypatch.setattr(command_bot, 'get_scheduled_messages_dao', lambda: dao)
    monkeypatch.setattr(task_bot, 'get_scheduled_messages_dao', lambda: dao)
    monkeypatch.delenv('AZURE_STORAGE_CONNECTION_STRING', raising=False)
    monkeypatch.delenv('SCHEDULE_MSG_MAX_DELAY_MINUTES', raising=False)
    monkeypatch.setenv('LOGS_CHANNEL_ID', '99')
    return dao


def make_channel(channel_id, guild):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name, channel.guild = channel_id, 'geral', guild
    channel.permissions_for.return_value = discord.Permissions.all()
    channel.send = AsyncMock()
    return channel


def make_bot(admin=True):
    guild = MagicMock(id=1, filesize_limit=25 * 1024 * 1024)
    guild.get_member.return_value = MagicMock(guild_permissions=discord.Permissions(administrator=admin))
    channel = make_channel(10, guild)
    guild.text_channels, guild.voice_channels, guild.stage_channels, guild.threads = [channel], [], [], []
    guild.get_channel_or_thread = lambda i: channel if i == 10 else None

    logs = make_channel(99, guild)
    bot = MagicMock(guilds=[guild])
    bot.get_channel = lambda i: {10: channel, 99: logs}.get(i)
    bot.get_user.return_value.send = AsyncMock()
    bot.channel, bot.logs = channel, logs
    return bot


def make_attachment(content=b'data', filename='image.png'):
    attachment = MagicMock(filename=filename, size=len(content), description=None)
    attachment.is_spoiler.return_value = False
    attachment.read = AsyncMock(return_value=content)
    return attachment


def run(bot, cog_class, message, attachments=()):
    """Invokes the command of `cog_class` with `message`. Returns the replies to the author."""
    cog = cog_class(bot)
    command = cog.get_commands()[0]
    command.cog = cog
    ctx = MagicMock()
    ctx.author.id, ctx.author.name, ctx.author.send = 5, 'ana', AsyncMock()
    ctx.message.attachments = list(attachments)
    ctx.view = StringView(message)
    ctx.view.skip_string(f'/{command.name}')

    async def invoke():
        await command._parse_arguments(ctx)
        await command.callback(*ctx.args, **ctx.kwargs)

    asyncio.run(invoke())
    return [str(call.args[0]) if call.args else '' for call in ctx.author.send.await_args_list]


def tick(bot):
    cog = task_bot.ScheduledMessagesTaskBot(bot)
    asyncio.run(cog.send_scheduled_messages.coro(cog))


def add(dao, minutes=-1, content='olá @everyone', files=(), **fields):
    message = ScheduledMessage(
        id=fields.pop('id', 'abc123'), send_at=datetime.now(timezone.utc) + timedelta(minutes=minutes),
        guild_id=1, channel_id=10, author_id=5, author_name='ana', content=content,
        files=[ScheduledFile(f'file{i}.bin', len(data)) for i, data in enumerate(files)], **fields)
    dao.add(message, list(files))
    return message


def test_the_table_is_only_created_by_the_first_message(dao):
    bot = make_bot()

    assert dao.get_all() == []
    assert dao.get('abc123') is None
    assert 'Não há' in run(bot, command_bot.ScheduleMessageListCommandBot, '/schedule-msg-list')[0]
    assert 'não encontrada' in run(bot, command_bot.ScheduleMessageDetailsCommandBot, '/schedule-msg-details abc123')[0]
    tick(bot)
    assert not dao.table.exists

    add(dao)
    add(dao, id='def456')
    assert dao.table.exists and len(dao.get_all()) == 2


def test_schedules_text_and_files(dao):
    big = bytes(range(256)) * 10_000  # more than one part

    replies = run(make_bot(), command_bot.ScheduleMessageCommandBot,
                  '/schedule-msg 2999-01-02 10:30 #geral linha 1\n  linha 2', [make_attachment(big)])

    [message] = dao.get_all()
    assert message.content == 'linha 1\n  linha 2'
    assert message.formatted_send_at() == '2999-01-02 10:30 UTC'
    assert (message.channel_id, message.status) == (10, 'pending')
    assert dao.get_files(message) == [big]
    assert f'`{message.id}`' in replies[0]


@pytest.mark.parametrize('command, error', [
    ('/schedule-msg', 'Uso incorreto'),
    ('/schedule-msg amanhã #geral oi', 'Uso incorreto'),
    ('/schedule-msg 2999-13-01 10:00 #geral oi', 'Uso incorreto'),
    ('/schedule-msg 2999-01-01 10:00 #geral', 'Uso incorreto'),
    ('/schedule-msg 2000-01-01 10:00 #geral oi', 'futuro'),
    ('/schedule-msg 2999-01-01 10:00 #nada oi', 'Canal não encontrado'),
    ('/schedule-msg 2999-01-01 10:00 #geral ' + 'a' * 2001, '2001'),
])
def test_rejects_a_wrong_schedule(dao, command, error):
    replies = run(make_bot(), command_bot.ScheduleMessageCommandBot, command)

    assert dao.get_all() == []
    assert error in replies[0]


def test_rejects_attachments_over_the_total_limit(dao):
    files = [make_attachment(b'x' * (6 * 1024 * 1024)) for _ in range(2)]

    replies = run(make_bot(), command_bot.ScheduleMessageCommandBot, '/schedule-msg 2999-01-01 10:00 10 oi', files)

    assert dao.get_all() == []
    assert '10 MB' in replies[0]


def test_non_admin_is_ignored(dao):
    assert run(make_bot(admin=False), command_bot.ScheduleMessageCommandBot, '/schedule-msg 2999-01-01 10:00 10 oi') == []
    assert dao.get_all() == []


def test_lists_shows_and_deletes(dao):
    add(dao, minutes=60, files=[b'123'])
    bot = make_bot()

    assert 'abc123' in run(bot, command_bot.ScheduleMessageListCommandBot, '/schedule-msg-list')[0]
    details = run(bot, command_bot.ScheduleMessageDetailsCommandBot, '/schedule-msg-details ABC123')
    assert 'file0.bin' in details[0] and details[1] == 'olá @everyone'
    assert 'apagada' in run(bot, command_bot.ScheduleMessageDeleteCommandBot, '/schedule-msg-delete abc123')[0]
    assert dao.table.rows == {}
    assert 'Não há' in run(bot, command_bot.ScheduleMessageListCommandBot, '/schedule-msg-list')[0]


@pytest.mark.parametrize('command, error', [
    ('/schedule-msg-delete', 'Uso incorreto'),
    ('/schedule-msg-delete zzz', 'não encontrada'),
    ("/schedule-msg-delete x'or'1", 'não encontrada'),
])
def test_delete_of_an_unknown_message(dao, command, error):
    assert error in run(make_bot(), command_bot.ScheduleMessageDeleteCommandBot, command)[0]


def test_does_not_delete_a_message_being_sent(dao):
    add(dao, status=SENDING, claimed_at=datetime.now(timezone.utc))

    replies = run(make_bot(), command_bot.ScheduleMessageDeleteCommandBot, '/schedule-msg-delete abc123')

    assert 'a ser enviada' in replies[0]
    assert dao.get('abc123') is not None


def test_sends_a_due_message_once(dao):
    add(dao, files=[b'123'])
    bot = make_bot()

    tick(bot)
    tick(bot)

    bot.channel.send.assert_awaited_once()
    assert bot.channel.send.await_args.args == ('olá @everyone',)
    assert bot.channel.send.await_args.kwargs['files'][0].fp.read() == b'123'
    assert dao.table.rows == {}


def test_keeps_a_future_message(dao):
    add(dao, minutes=5)
    bot = make_bot()

    tick(bot)

    bot.channel.send.assert_not_awaited()
    assert dao.get('abc123').status == 'pending'


def test_reports_a_missed_message_in_the_log_channel(dao):
    add(dao, minutes=-11)
    bot = make_bot()

    tick(bot)
    tick(bot)

    bot.channel.send.assert_not_awaited()
    bot.logs.send.assert_awaited_once()
    assert dao.table.rows == {}


def test_the_allowed_delay_is_configurable(dao, monkeypatch):
    monkeypatch.setenv('SCHEDULE_MSG_MAX_DELAY_MINUTES', '30')
    add(dao, minutes=-11)
    bot = make_bot()

    tick(bot)

    bot.channel.send.assert_awaited_once()


def test_a_failed_send_warns_the_author_and_is_not_retried(dao):
    add(dao)
    bot = make_bot()
    bot.channel.send.side_effect = RuntimeError('boom')

    tick(bot)
    tick(bot)

    bot.channel.send.assert_awaited_once()
    bot.get_user.return_value.send.assert_awaited_once()
    bot.logs.send.assert_awaited_once()
    assert 'abc123' in bot.logs.send.await_args.args[0]
    assert dao.table.rows == {}


def test_a_rejected_message_is_reported_in_the_log_channel(dao):
    add(dao)
    bot = make_bot()
    bot.channel.permissions_for.return_value = discord.Permissions.none()

    tick(bot)

    bot.channel.send.assert_not_awaited()
    assert 'permissões' in bot.logs.send.await_args.args[0]
    assert dao.table.rows == {}


def test_an_interrupted_send_is_not_repeated(dao):
    add(dao, status=SENDING, claimed_at=datetime.now(timezone.utc) - timedelta(hours=1))
    bot = make_bot()

    tick(bot)

    bot.channel.send.assert_not_awaited()
    bot.get_user.return_value.send.assert_awaited_once()
    assert dao.table.rows == {}


def test_a_message_changed_meanwhile_is_not_claimed(dao):
    add(dao)
    stale = dao.get('abc123')
    assert dao.try_update(dao.get('abc123'))

    assert not dao.try_update(stale)


def test_a_message_claimed_meanwhile_is_not_deleted(dao):
    add(dao)
    stale = dao.get('abc123')
    assert dao.try_update(dao.get('abc123'))

    assert not dao.try_delete(stale)
    assert dao.get('abc123') is not None


def test_list_shows_only_the_first_20_characters(dao):
    add(dao, minutes=60, content='abcdefghij\nklmnopqrstuvwxyz')

    [reply] = run(make_bot(), command_bot.ScheduleMessageListCommandBot, '/schedule-msg-list')

    assert '💬 abcdefghij klmnopqrs…' in reply
    assert 'tuvwxyz' not in reply


@pytest.mark.parametrize('cog_class, command', [
    (command_bot.ScheduleMessageListCommandBot, '/schedule-msg-list'),
    (command_bot.ScheduleMessageDetailsCommandBot, '/schedule-msg-details abc123'),
])
def test_shows_the_send_time_in_each_timezone(dao, monkeypatch, cog_class, command):
    # Fixed offsets: the result must not depend on the timezone data of the machine running the tests.
    for name, hours in (('portugal', 1), ('brazil', -3), ('canada', -7)):
        zone = timezone(timedelta(hours=hours))
        monkeypatch.setattr(timezones, f'get_{name}_timezone', lambda zone=zone: zone)
    message = add(dao, minutes=60)
    message.send_at = datetime(2999, 1, 2, 1, 30, tzinfo=timezone.utc)
    stored = dao.get(message.id)
    stored.send_at = message.send_at
    dao.try_update(stored)

    reply = run(make_bot(), cog_class, command)[0]

    for expected in ('🌐 UTC: 2999-01-02 01:30', '🇵🇹 PT: 2999-01-02 02:30',
                     '🇧🇷 BR: 2999-01-01 22:30', '🇨🇦 CA: 2999-01-01 18:30', 'faltam '):
        assert expected in reply


@pytest.mark.parametrize('left, expected', [
    (timedelta(days=2, hours=3, minutes=5), 'faltam 2d 3h 5m'),
    (timedelta(hours=1), 'faltam 1h'),
    (timedelta(seconds=10), 'faltam 1m'),
    (timedelta(seconds=-10), 'a enviar agora'),
])
def test_time_remaining(left, expected):
    now = datetime(2999, 1, 1, tzinfo=timezone.utc)
    message = ScheduledMessage('a', now + left, 1, 10, 5, 'ana', 'x')

    assert message.time_remaining(now) == expected


def add_test_channel(bot):
    other = make_channel(11, bot.channel.guild)
    other.name = 'testes'
    bot.channel.guild.text_channels.append(other)
    return other


def run_test(bot, arguments):
    return run(bot, command_bot.ScheduleMessageTestCommandBot, arguments)


def test_tests_in_the_stored_channel_without_touching_the_message(dao):
    add(dao, minutes=60, files=[b'123'])
    before = dict(dao.table.rows)
    bot = make_bot()

    replies = run_test(bot, ' abc123 -f')

    assert bot.channel.send.await_args.args == ('olá @everyone',)
    assert bot.channel.send.await_args.kwargs['files'][0].fp.read() == b'123'
    mentions = bot.channel.send.await_args.kwargs['allowed_mentions']
    assert (mentions.everyone, mentions.users, mentions.roles) == (False, False, False)
    assert 'Teste enviado para <#10>' in replies[-1]
    assert dao.table.rows == before


@pytest.mark.parametrize('reference', ['#testes', '11', '<#11>'])
def test_tests_in_the_given_channel_only(dao, reference):
    add(dao, minutes=60)
    before = dict(dao.table.rows)
    bot = make_bot()
    other = add_test_channel(bot)
    bot.channel.guild.get_channel_or_thread = lambda i: {10: bot.channel, 11: other}.get(i)

    replies = run_test(bot, f' abc123 {reference}')

    other.send.assert_awaited_once()
    bot.channel.send.assert_not_awaited()
    assert 'Teste enviado para <#11>' in replies[-1] and 'em <#10>' in replies[-1]
    assert dao.table.rows == before
    assert dao.get('abc123').channel_id == 10


@pytest.mark.parametrize('arguments, error', [
    ('', 'Sintaxe: `/schedule-msg-test <schedule-msg-id> [canal] [-f]`'),
    (' nada', 'não encontrada'),
    (' abc123 #nada', 'Canal não encontrado'),
])
def test_rejects_a_wrong_test(dao, arguments, error):
    add(dao, minutes=60)
    bot = make_bot()

    assert error in run_test(bot, arguments)[-1]
    bot.channel.send.assert_not_awaited()


@pytest.mark.parametrize('arguments, command', [
    (' abc123', '/schedule-msg-test abc123 -f'),
    (' abc123 #geral', '/schedule-msg-test abc123 #geral -f'),
    (' abc123 10', '/schedule-msg-test abc123 10 -f'),
])
def test_the_scheduled_channel_needs_a_confirmation(dao, arguments, command):
    add(dao, minutes=60)
    bot = make_bot()

    reply = run_test(bot, arguments)[-1]

    bot.channel.send.assert_not_awaited()
    assert 'o teste não foi enviado' in reply and f'`{command}`' in reply


@pytest.mark.parametrize('arguments', [' abc123 -f', ' abc123 #geral -f', ' abc123 <#10> -F'])
def test_force_confirms_the_scheduled_channel(dao, arguments):
    add(dao, minutes=60)
    bot = make_bot()

    run_test(bot, arguments)

    bot.channel.send.assert_awaited_once()
    assert dao.get('abc123') is not None


def test_a_test_needs_the_permissions_of_the_real_delivery(dao):
    add(dao, minutes=60)
    bot = make_bot()
    bot.channel.permissions_for.return_value = discord.Permissions.none()

    assert 'não tem as permissões' in run_test(bot, ' abc123 -f')[-1]
    bot.channel.send.assert_not_awaited()


def test_a_failed_test_keeps_the_message(dao):
    add(dao, minutes=60)
    bot = make_bot()
    bot.channel.send.side_effect = RuntimeError('boom')

    assert 'Não foi possível enviar o teste' in run_test(bot, ' abc123 -f')[-1]
    assert dao.get('abc123') is not None


def test_non_admin_cannot_test(dao):
    add(dao, minutes=60)
    bot = make_bot(admin=False)

    assert run_test(bot, ' abc123') == []
    bot.channel.send.assert_not_awaited()
