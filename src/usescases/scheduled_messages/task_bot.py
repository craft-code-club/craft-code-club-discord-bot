import asyncio
import io
import logging
import os
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks

from usescases.community_events.channel import parse_channel_id, get_or_fetch_channel
from usescases.scheduled_messages.scheduled_message import SENDING, ScheduledMessage
from usescases.scheduled_messages.scheduled_messages_dao import get_scheduled_messages_dao
from utils.channel_messages import message_mentions, validate_message

logger = logging.getLogger(__name__)

DEFAULT_MAX_DELAY_MINUTES = 10


async def setup(bot):
    await bot.add_cog(ScheduledMessagesTaskBot(bot))


class ScheduledMessagesTaskBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logs_channel_id = parse_channel_id('LOGS_CHANNEL_ID')
        self.max_delay = timedelta(minutes=self.__parse_max_delay())

        if not os.environ.get('AZURE_STORAGE_CONNECTION_STRING'):
            logger.warning('[BOT][TASK][SCHEDULED MESSAGES] AZURE_STORAGE_CONNECTION_STRING is not set. Task will not run.')
            return

        self.send_scheduled_messages.start()

    def cog_unload(self):
        self.send_scheduled_messages.cancel()

    def __parse_max_delay(self) -> int:
        raw = os.environ.get('SCHEDULE_MSG_MAX_DELAY_MINUTES', '').strip()
        if not raw:
            return DEFAULT_MAX_DELAY_MINUTES
        if not raw.isdigit() or int(raw) < 1:
            logger.warning(
                f'[BOT][TASK][SCHEDULED MESSAGES] SCHEDULE_MSG_MAX_DELAY_MINUTES must be a positive number. '
                f'Using {DEFAULT_MAX_DELAY_MINUTES}.')
            return DEFAULT_MAX_DELAY_MINUTES
        return int(raw)

    @tasks.loop(minutes=1)
    async def send_scheduled_messages(self):
        try:
            dao = await asyncio.to_thread(get_scheduled_messages_dao)
            messages = await asyncio.to_thread(dao.get_all)
        except Exception:
            logger.exception('[BOT][TASK][SCHEDULED MESSAGES] Failed to read the scheduled messages')
            return

        for message in messages:
            try:
                await self.__process(dao, message)
            except Exception:
                logger.exception(f'[BOT][TASK][SCHEDULED MESSAGES] Failed to process message "{message.id}"')

    @send_scheduled_messages.before_loop
    async def before_send_scheduled_messages(self):
        await self.bot.wait_until_ready()

    async def __process(self, dao, message: ScheduledMessage):
        """A message leaves the table once its time has passed, whether it could be sent or not."""
        now = datetime.now(timezone.utc)

        if message.is_interrupted(now):
            await self.__fail(dao, message, 'O envio foi interrompido: confirma no canal se a mensagem chegou.')
            return
        if not message.is_due(now):
            return

        if message.is_too_late(now, self.max_delay):
            if await asyncio.to_thread(dao.try_delete, message):
                await self.__notify_log_channel(message, 'não foi enviada porque o bot esteve offline.')
            return

        # Claimed before posting: whatever happens next, it is never posted twice.
        message.status, message.claimed_at = SENDING, now
        if not await asyncio.to_thread(dao.try_update, message):
            return

        try:
            channel = await get_or_fetch_channel(self.bot, message.channel_id)
            error = validate_message(channel, message.content, message.files)
            if error:
                await self.__fail(dao, message, error)
                return

            contents = await asyncio.to_thread(dao.get_files, message) if message.files else []
            files = [
                discord.File(io.BytesIO(content), filename=info.filename, spoiler=info.spoiler, description=info.description)
                for info, content in zip(message.files, contents)
            ]
            await channel.send(message.content or None, files=files, allowed_mentions=message_mentions())
        except Exception:
            logger.exception(f'[BOT][TASK][SCHEDULED MESSAGES] Failed to send message "{message.id}"')
            await self.__fail(dao, message, 'Não foi possível enviar a mensagem para o canal.')
            return

        logger.info(f'[BOT][TASK][SCHEDULED MESSAGES] Sent message "{message.id}" to channel {message.channel_id}')
        await asyncio.to_thread(dao.delete, message.id)

    async def __fail(self, dao, message: ScheduledMessage, reason: str):
        if not await asyncio.to_thread(dao.try_delete, message):
            return

        await self.__notify_log_channel(message, f'não foi enviada: {reason}')
        try:
            author = self.bot.get_user(message.author_id) or await self.bot.fetch_user(message.author_id)
            await author.send(
                f'❌ A mensagem agendada `{message.id}` não foi enviada: {reason}',
                allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception(f'[BOT][TASK][SCHEDULED MESSAGES] Could not warn the author of message "{message.id}"')

    async def __notify_log_channel(self, message: ScheduledMessage, outcome: str):
        text = (
            f'⚠️ A mensagem agendada `{message.id}` para <#{message.channel_id}> às {message.formatted_send_at()} '
            f'{outcome}')
        if self.logs_channel_id:
            try:
                channel = await get_or_fetch_channel(self.bot, self.logs_channel_id)
                await channel.send(text, allowed_mentions=discord.AllowedMentions.none())
                logger.info(f'[BOT][TASK][SCHEDULED MESSAGES] Message "{message.id}" removed without being confirmed as sent')
                return
            except Exception:
                logger.exception('[BOT][TASK][SCHEDULED MESSAGES] Could not write to the log channel')

        # No notice could be written: leave at least a warning in the application log.
        logger.warning(f'[BOT][TASK][SCHEDULED MESSAGES] {text}')
