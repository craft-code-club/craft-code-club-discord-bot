from datetime import datetime
import discord
from discord.ext import commands
import logging

from ._helpers import get_event_or_reply
from usescases.community_events.channel import parse_channel_id, get_or_fetch_channel
from usescases.community_events.community_event_formatter import event_formatter
from utils.timezones import get_brazil_timezone

logger = logging.getLogger(__name__)


class EventNotifyCommandBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name='event-notify', help='Envia agora o lembrete de um evento para o canal, sem alterar o estado dos lembretes (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '<eventId>', 'notes': 'Não altera a base de dados: os lembretes automáticos continuam.'})
    @commands.dm_only()
    async def event_notify(self, ctx, *args):
        event = await get_event_or_reply(ctx, self.bot, 'event-notify', args)
        if event is None:
            return

        if not event.is_future_event():
            await ctx.author.send(f'❌ O evento `{event.id}` já começou ou terminou.')
            return

        channel_id = parse_channel_id('COMMUNITY_EVENTS_CHANNEL_ID')
        if not channel_id:
            logger.warning('[BOT][COMMAND][EVENT-NOTIFY] COMMUNITY_EVENTS_CHANNEL_ID is not set')
            await ctx.author.send('❌ O canal de eventos não está configurado (COMMUNITY_EVENTS_CHANNEL_ID).')
            return

        try:
            now = datetime.now(get_brazil_timezone())
            channel = await get_or_fetch_channel(self.bot, channel_id)
            embed = event_formatter.format_to_message(
                event, now, event.reminder_time(now), title=f'Evento em {event.time_remaining(now)}!')

            # Nothing is persisted: the automatic reminders keep their own state.
            await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception(f'[BOT][COMMAND][EVENT-NOTIFY] Failed to send notification of event "{event.id}"')
            await ctx.author.send('❌ Não foi possível enviar a notificação para o canal.')
            return

        await ctx.author.send(f'✅ Notificação do evento `{event.id}` enviada ({event.time_remaining(now)} para o início).')
        logger.info(f'[BOT][COMMAND][EVENT-NOTIFY] Admin "{ctx.author.name}" forced a notification of event "{event.id}"')
