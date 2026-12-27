import re
import discord
from discord.ext import commands
import logging

from ._helpers import admin_guilds, find_channels

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 2000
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

        # Only the separator after the channel is dropped: the message itself stays as typed.
        match = re.fullmatch(r'(\S+)(?:[^\S\n]*\n|[^\S\n]+)?(.*)', text, re.DOTALL)
        attachments = ctx.message.attachments
        if not match or not (match.group(2) or attachments):
            await self.__reply(ctx, USAGE)
            return

        reference, content = match.groups()

        channels = find_channels(guilds, reference)
        if not channels:
            logger.warning(f'[BOT][COMMAND][SEND-MSG] Channel "{reference}" not found (requested by "{ctx.author.name}")')
            await self.__reply(ctx, f'❌ Canal não encontrado: `{reference}`.')
            return

        if len(channels) > 1:
            options = '\n'.join(f'- {channel.guild.name}: #{channel.name} (`{channel.id}`)' for channel in channels)
            await self.__reply(ctx, f'❌ Há vários canais com esse nome. Usa o id:\n{options}')
            return

        channel = channels[0]
        error = self.__validate(channel, content, attachments)
        if error:
            logger.warning(f'[BOT][COMMAND][SEND-MSG] Message to channel {channel.id} rejected: {error}')
            await self.__reply(ctx, f'❌ {error}')
            return

        try:
            files = [await attachment.to_file(spoiler=attachment.is_spoiler()) for attachment in attachments]
            message = await channel.send(
                content or None,
                files=files,
                allowed_mentions=discord.AllowedMentions(everyone=True, users=True, roles=True))
        except Exception:
            logger.exception(f'[BOT][COMMAND][SEND-MSG] Failed to send message to channel {channel.id}')
            await self.__reply(ctx, '❌ Não foi possível enviar a mensagem para o canal.')
            return

        logger.info(
            f'[BOT][COMMAND][SEND-MSG] Admin "{ctx.author.name}" sent a message to channel {channel.id} '
            f'({len(content)} characters, {len(files)} file(s))')
        await self.__reply(ctx, f'✅ Mensagem enviada: {message.jump_url}')

    def __validate(self, channel, content, attachments):
        """Returns the reason the message cannot be sent as is, or None."""
        if len(content) > MAX_MESSAGE_LENGTH:
            return f'A mensagem tem {len(content)} caracteres e o limite é {MAX_MESSAGE_LENGTH}.'

        too_big = [a.filename for a in attachments if a.size > channel.guild.filesize_limit]
        if too_big:
            limit = channel.guild.filesize_limit // (1024 * 1024)
            return f'Ficheiros acima do limite do servidor ({limit} MB): {", ".join(too_big)}.'

        permissions = channel.permissions_for(channel.guild.me)
        missing = []
        if not permissions.view_channel:
            missing.append('View Channel')
        if isinstance(channel, discord.Thread):
            if not permissions.send_messages_in_threads:
                missing.append('Send Messages in Threads')
        elif not permissions.send_messages:
            missing.append('Send Messages')
        if attachments and not permissions.attach_files:
            missing.append('Attach Files')
        # Without it Discord posts the text but silently notifies nobody.
        if self.__needs_mention_permission(channel.guild, content) and not permissions.mention_everyone:
            missing.append('Mention Everyone')

        if missing:
            return f'O bot não tem as permissões necessárias em #{channel.name}: {", ".join(missing)}.'
        return None

    def __needs_mention_permission(self, guild, content):
        if '@everyone' in content or '@here' in content:
            return True

        roles = (guild.get_role(int(role_id)) for role_id in re.findall(r'<@&(\d+)>', content))
        return any(role is not None and not role.mentionable for role in roles)

    async def __reply(self, ctx, text):
        await ctx.author.send(text, allowed_mentions=discord.AllowedMentions.none())
