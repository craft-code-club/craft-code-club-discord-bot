import asyncio
import io
import logging
import secrets
from datetime import datetime, timezone

import discord
from discord.ext import commands

from usescases.admin._helpers import admin_guilds, send_chunked
from usescases.community_events.channel import get_or_fetch_channel
from usescases.scheduled_messages.delivery import post_scheduled_message
from usescases.scheduled_messages.scheduled_message import (
    MAX_ATTACHMENTS_SIZE, SENDING, ScheduledFile, ScheduledMessage, parse_schedule)
from usescases.scheduled_messages.scheduled_messages_dao import get_scheduled_messages_dao
from utils.channel_messages import (
    duplicate_channels_message, find_channels, split_reference, validate_message)

logger = logging.getLogger(__name__)

PREVIEW_LENGTH = 20
# Confirms a test in the channel the message is scheduled for.
FORCE_FLAG = '-f'
TEST_USAGE = f'<schedule-msg-id> [canal] [{FORCE_FLAG}]'
USAGE = (
    '❌ Uso incorreto. Sintaxe: `/schedule-msg <yyyy-MM-dd HH:mm> <canal> <mensagem>`\n'
    'A data e hora são em UTC. O `<canal>` é o id do canal ou `#nome`.'
)


async def setup(bot):
    await bot.add_cog(ScheduleMessageCommandBot(bot))
    await bot.add_cog(ScheduleMessageListCommandBot(bot))
    await bot.add_cog(ScheduleMessageDetailsCommandBot(bot))
    await bot.add_cog(ScheduleMessageDeleteCommandBot(bot))
    await bot.add_cog(ScheduleMessageTestCommandBot(bot))


class _ScheduleCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def reply(self, ctx, text, **kwargs):
        await ctx.author.send(text, allowed_mentions=discord.AllowedMentions.none(), **kwargs)

    async def open(self, ctx, command_name):
        """Returns (admin guilds, DAO), or None if the command must not go on."""
        guilds = admin_guilds(self.bot, ctx.author.id)
        if not guilds:
            logger.warning(f'[BOT][COMMAND][{command_name}] User "{ctx.author.name}" is not a server admin. Ignoring')
            return None

        try:
            dao = await asyncio.to_thread(get_scheduled_messages_dao)
        except Exception:
            logger.exception(f'[BOT][COMMAND][{command_name}] Failed to connect to the storage')
            await self.reply(ctx, '❌ Não foi possível ligar ao armazenamento. Verifica a configuração do Azure Storage.')
            return None

        return guilds, dao

    async def find_message(self, ctx, command_name, message_id, usage='<schedule-msg-id>'):
        """Returns (message, DAO) for a message of a server the author administers, or None."""
        opened = await self.open(ctx, command_name)
        if opened is None:
            return None
        guilds, dao = opened

        if not message_id:
            await self.reply(ctx, f'❌ Uso incorreto. Sintaxe: `/{command_name.lower()} {usage}`')
            return None

        message = None
        try:
            if message_id.isalnum():
                message = await asyncio.to_thread(dao.get, message_id.lower())
        except Exception:
            logger.exception(f'[BOT][COMMAND][{command_name}] Failed to read scheduled message "{message_id}"')
            await self.reply(ctx, '❌ Não foi possível ler a mensagem agendada.')
            return None

        if message is None or message.guild_id not in [g.id for g in guilds]:
            await self.reply(ctx, f'❌ Mensagem agendada não encontrada: `{message_id}`.')
            return None

        return message, dao


class ScheduleMessageCommandBot(_ScheduleCog):
    @commands.command(name='schedule-msg', help='Agenda uma mensagem (com anexos) para um canal (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<yyyy-MM-dd HH:mm> <canal> <mensagem>', 'notes': 'Hora em UTC. Mesmas regras do `/send-msg`.'})
    @commands.dm_only()
    async def schedule_msg(self, ctx, *, text: str = ''):
        opened = await self.open(ctx, 'SCHEDULE-MSG')
        if opened is None:
            return
        guilds, dao = opened

        attachments = ctx.message.attachments
        schedule = parse_schedule(text)
        target = split_reference(schedule[1]) if schedule else None
        if not target or not (target[1] or attachments):
            await self.reply(ctx, USAGE)
            return

        send_at, (reference, content) = schedule[0], target
        if send_at <= datetime.now(timezone.utc):
            await self.reply(ctx, '❌ A data tem de ser no futuro (hora UTC).')
            return

        channels = find_channels(guilds, reference)
        if not channels:
            await self.reply(ctx, f'❌ Canal não encontrado: `{reference}`.')
            return
        if len(channels) > 1:
            await self.reply(ctx, duplicate_channels_message(channels))
            return

        channel = channels[0]
        error = validate_message(channel, content, attachments)
        if not error and sum(a.size for a in attachments) > MAX_ATTACHMENTS_SIZE:
            error = f'Os anexos excedem {MAX_ATTACHMENTS_SIZE // (1024 * 1024)} MB no total.'
        if error:
            await self.reply(ctx, f'❌ {error}')
            return

        message = ScheduledMessage(
            id=secrets.token_hex(4),
            send_at=send_at,
            guild_id=channel.guild.id,
            channel_id=channel.id,
            author_id=ctx.author.id,
            author_name=ctx.author.name,
            content=content,
            files=[ScheduledFile(a.filename, a.size, a.is_spoiler(), a.description) for a in attachments])

        try:
            contents = [await attachment.read() for attachment in attachments]
            await asyncio.to_thread(dao.add, message, contents)
        except Exception:
            logger.exception(f'[BOT][COMMAND][SCHEDULE-MSG] Failed to store a message for channel {channel.id}')
            await self.reply(ctx, '❌ Não foi possível agendar a mensagem.')
            return

        logger.info(
            f'[BOT][COMMAND][SCHEDULE-MSG] Admin "{ctx.author.name}" scheduled message "{message.id}" '
            f'for channel {channel.id} at {message.formatted_send_at()}')
        await self.reply(ctx, f'✅ Mensagem agendada para {message.formatted_send_at()} em <#{channel.id}>. Id: `{message.id}`')


class ScheduleMessageListCommandBot(_ScheduleCog):
    @commands.command(name='schedule-msg-list', help='Lista as mensagens agendadas (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM'})
    @commands.dm_only()
    async def schedule_msg_list(self, ctx):
        opened = await self.open(ctx, 'SCHEDULE-MSG-LIST')
        if opened is None:
            return
        guilds, dao = opened

        try:
            messages = await asyncio.to_thread(dao.get_all)
        except Exception:
            logger.exception('[BOT][COMMAND][SCHEDULE-MSG-LIST] Failed to read the scheduled messages')
            await self.reply(ctx, '❌ Não foi possível ler as mensagens agendadas.')
            return

        guild_ids = [g.id for g in guilds]
        now = datetime.now(timezone.utc)
        entries = [self.__entry(m, now) for m in messages if m.guild_id in guild_ids]
        if not entries:
            await self.reply(ctx, 'Não há mensagens agendadas.')
            return

        await send_chunked(ctx.author, '\n\n'.join(entries))

    def __entry(self, message, now):
        preview = ' '.join(message.content.split())
        if len(preview) > PREVIEW_LENGTH:
            preview = preview[:PREVIEW_LENGTH] + '…'
        lines = [
            f'`{message.id}` · <#{message.channel_id}> · {message.status} · {len(message.files)} ficheiro(s)',
            ' · '.join(message.send_at_by_timezone()),
            f'⏳ {message.time_remaining(now)}',
        ]
        if preview:
            lines.append(f'💬 {discord.utils.escape_markdown(preview)}')
        return '\n'.join(lines)


class ScheduleMessageDetailsCommandBot(_ScheduleCog):
    @commands.command(name='schedule-msg-details', help='Mostra uma mensagem agendada (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<schedule-msg-id>'})
    @commands.dm_only()
    async def schedule_msg_details(self, ctx, message_id: str = ''):
        found = await self.find_message(ctx, 'SCHEDULE-MSG-DETAILS', message_id)
        if found is None:
            return
        message, dao = found

        lines = [
            f'**Id:** `{message.id}`',
            '**Envio:**',
            *message.send_at_by_timezone(),
            f'⏳ {message.time_remaining(datetime.now(timezone.utc))}',
            f'**Canal:** <#{message.channel_id}>',
            f'**Autor:** {message.author_name}',
            f'**Estado:** {message.status}',
        ]
        lines += [f'**Ficheiro:** {f.filename} ({f.size} bytes)' for f in message.files]
        await send_chunked(ctx.author, '\n'.join(lines))

        # The text goes on its own, exactly as it will be posted.
        if message.content:
            await self.reply(ctx, message.content)

        if message.files:
            try:
                contents = await asyncio.to_thread(dao.get_files, message)
                for info, content in zip(message.files, contents):
                    await ctx.author.send(file=discord.File(
                        io.BytesIO(content), filename=info.filename, spoiler=info.spoiler))
            except Exception:
                logger.exception(f'[BOT][COMMAND][SCHEDULE-MSG-DETAILS] Failed to send the files of "{message.id}"')
                await self.reply(ctx, '❌ Não foi possível mostrar os ficheiros.')


class ScheduleMessageDeleteCommandBot(_ScheduleCog):
    @commands.command(name='schedule-msg-delete', help='Apaga uma mensagem agendada (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<schedule-msg-id>'})
    @commands.dm_only()
    async def schedule_msg_delete(self, ctx, message_id: str = ''):
        found = await self.find_message(ctx, 'SCHEDULE-MSG-DELETE', message_id)
        if found is None:
            return
        message, dao = found

        if message.status == SENDING and not message.is_interrupted(datetime.now(timezone.utc)):
            await self.reply(ctx, f'❌ A mensagem `{message.id}` está a ser enviada.')
            return

        try:
            if not await asyncio.to_thread(dao.try_delete, message):
                await self.reply(ctx, f'❌ A mensagem `{message.id}` mudou entretanto. Vê o estado e tenta de novo.')
                return
        except Exception:
            logger.exception(f'[BOT][COMMAND][SCHEDULE-MSG-DELETE] Failed to delete scheduled message "{message.id}"')
            await self.reply(ctx, '❌ Não foi possível apagar a mensagem agendada.')
            return

        logger.info(f'[BOT][COMMAND][SCHEDULE-MSG-DELETE] Admin "{ctx.author.name}" deleted scheduled message "{message.id}"')
        await self.reply(ctx, f'✅ Mensagem agendada `{message.id}` apagada.')


class ScheduleMessageTestCommandBot(_ScheduleCog):
    @commands.command(name='schedule-msg-test', help='Envia já uma mensagem agendada, para testar (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<schedule-msg-id> [canal] [-f]', 'notes': 'Não altera o agendamento nem notifica menções. `-f` confirma o envio no canal agendado.'})
    @commands.dm_only()
    async def schedule_msg_test(self, ctx, message_id: str = '', *, arguments: str = ''):
        """Only reads the storage: the message stays scheduled, for its own channel."""
        found = await self.find_message(ctx, 'SCHEDULE-MSG-TEST', message_id, TEST_USAGE)
        if found is None:
            return
        message, dao = found

        words = arguments.split()
        force = bool(words) and words[-1].lower() == FORCE_FLAG
        reference = ' '.join(words[:-1] if force else words)

        channel = await self.__channel(ctx, message, reference)
        if channel is None:
            return

        error = validate_message(channel, message.content, message.files)
        if error:
            await self.reply(ctx, f'❌ {error}')
            return

        # There the members would read it before its time.
        if channel.id == message.channel_id and not force:
            command = ' '.join(filter(None, ['/schedule-msg-test', message.id, reference, FORCE_FLAG]))
            await self.reply(
                ctx,
                f'⚠️ <#{channel.id}> é o canal onde a mensagem está agendada: o teste não foi enviado. '
                f'Para enviar mesmo assim: `{command}`')
            return

        try:
            # Nobody is notified: a test must not ping the server.
            await post_scheduled_message(channel, dao, message, discord.AllowedMentions.none())
        except Exception:
            logger.exception(f'[BOT][COMMAND][SCHEDULE-MSG-TEST] Failed to send "{message.id}" to channel {channel.id}')
            await self.reply(ctx, '❌ Não foi possível enviar o teste para o canal.')
            return

        logger.info(
            f'[BOT][COMMAND][SCHEDULE-MSG-TEST] Admin "{ctx.author.name}" tested message "{message.id}" '
            f'in channel {channel.id}')
        await self.reply(
            ctx,
            f'✅ Teste enviado para <#{channel.id}>, sem notificar as menções. '
            f'A mensagem continua agendada para {message.formatted_send_at()} em <#{message.channel_id}>.')

    async def __channel(self, ctx, message, reference):
        """The channel given for the test, or else the stored one. Replies and returns None when there is none."""
        if not reference:
            try:
                return await get_or_fetch_channel(self.bot, message.channel_id)
            except Exception:
                logger.exception(f'[BOT][COMMAND][SCHEDULE-MSG-TEST] Could not open channel {message.channel_id}')
                await self.reply(ctx, f'❌ Não foi possível abrir o canal agendado (`{message.channel_id}`).')
                return None

        channels = find_channels(admin_guilds(self.bot, ctx.author.id), reference)
        if not channels:
            await self.reply(ctx, f'❌ Canal não encontrado: `{reference}`.')
            return None
        if len(channels) > 1:
            await self.reply(ctx, duplicate_channels_message(channels))
            return None
        return channels[0]
