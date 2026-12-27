import discord
from discord.ext import commands
import logging

from ._helpers import admin_guilds
from utils.channel_messages import (
    duplicate_channels_message, find_channels, message_mentions, split_reference, validate_message)

logger = logging.getLogger(__name__)

USAGE = (
    '❌ Uso incorreto. Sintaxe: `/send-msg <canal> <mensagem>`\n'
    'O `<canal>` é o id do canal ou `#nome`.'
)


class SendMessageCommandBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name='send-msg', help='Envia uma mensagem (com anexos) para um canal (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<canal> <mensagem>', 'notes': 'As menções notificam, incluindo `@everyone`. Para utilizadores usa `<@id>` e para roles `<@&id>`.'})
    @commands.dm_only()
    async def send_msg(self, ctx, *, text: str = ''):
        guilds = admin_guilds(self.bot, ctx.author.id)
        if not guilds:
            logger.warning(f'[BOT][COMMAND][SEND-MSG] User "{ctx.author.name}" is not a server admin. Ignoring')
            return

        match = split_reference(text)
        attachments = ctx.message.attachments
        if not match or not (match[1] or attachments):
            await self.__reply(ctx, USAGE)
            return

        reference, content = match

        channels = find_channels(guilds, reference)
        if not channels:
            logger.warning(f'[BOT][COMMAND][SEND-MSG] Channel "{reference}" not found (requested by "{ctx.author.name}")')
            await self.__reply(ctx, f'❌ Canal não encontrado: `{reference}`.')
            return

        if len(channels) > 1:
            await self.__reply(ctx, duplicate_channels_message(channels))
            return

        channel = channels[0]
        error = validate_message(channel, content, attachments)
        if error:
            logger.warning(f'[BOT][COMMAND][SEND-MSG] Message to channel {channel.id} rejected: {error}')
            await self.__reply(ctx, f'❌ {error}')
            return

        try:
            files = [await attachment.to_file(spoiler=attachment.is_spoiler()) for attachment in attachments]
            message = await channel.send(
                content or None,
                files=files,
                allowed_mentions=message_mentions())
        except Exception:
            logger.exception(f'[BOT][COMMAND][SEND-MSG] Failed to send message to channel {channel.id}')
            await self.__reply(ctx, '❌ Não foi possível enviar a mensagem para o canal.')
            return

        logger.info(
            f'[BOT][COMMAND][SEND-MSG] Admin "{ctx.author.name}" sent a message to channel {channel.id} '
            f'({len(content)} characters, {len(files)} file(s))')
        await self.__reply(ctx, f'✅ Mensagem enviada: {message.jump_url}')

    async def __reply(self, ctx, text):
        await ctx.author.send(text, allowed_mentions=discord.AllowedMentions.none())
