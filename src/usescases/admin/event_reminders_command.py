import asyncio
from datetime import datetime
from discord.ext import commands
import logging

from ._helpers import get_dao_or_reply, get_event_or_reply, send_chunked
from usescases.community_events.community_event import ReminderTime
from utils.timezones import get_brazil_timezone

logger = logging.getLogger(__name__)


def _state(sent):
    return '✅ enviado' if sent else '⏳ pendente'


class EventRemindersCommandBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name='event-reminders', help='Mostra os lembretes já enviados de um evento, ou de todos os eventos futuros se não indicares o id (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '[eventId]'})
    @commands.dm_only()
    async def event_reminders(self, ctx, *args):
        if not args:
            await self.__send_all(ctx, args)
        else:
            await self.__send_one(ctx, args)

    async def __send_all(self, ctx, args):
        dao = await get_dao_or_reply(ctx, self.bot, 'event-reminders', args)
        if dao is None:
            return

        now = datetime.now(get_brazil_timezone()).replace(tzinfo=None)
        # the Azure Table client is synchronous: keep it off the event loop
        upcoming_events = await asyncio.to_thread(dao.get_upcoming_events, now)
        events = sorted(upcoming_events, key=lambda e: e.start_datetime)

        if not events:
            await ctx.author.send('📭 Não há eventos futuros cadastrados.')
            return

        lines = ['🔔 **Lembretes dos próximos eventos:**', '']
        for event in events:
            lines.append(f'`{event.id}` — {event.title} — {event.start_datetime.strftime("%Y/%m/%d - %H:%M")}')
            lines.append(
                f'1 semana {_state(event.a_weekly_notify)} | 3 dias {_state(event.three_days_notify)} | '
                f'1 dia {_state(event.a_day_notify)} | 1 hora {_state(event.a_hour_notify)}')
            lines.append('')

        await send_chunked(ctx.author, '\n'.join(lines))
        logger.info(f'[BOT][COMMAND][EVENT-REMINDERS] Sent reminder states of {len(events)} upcoming event(s) to admin "{ctx.author.name}"')

    async def __send_one(self, ctx, args):
        event = await get_event_or_reply(ctx, self.bot, 'event-reminders', args)
        if event is None:
            return

        now = datetime.now(get_brazil_timezone())
        due = event.reminder_time(now) if event.is_future_event() else None
        next_due = {
            ReminderTime.A_WEEK: '1 semana',
            ReminderTime.THREE_DAYS: '3 dias',
            ReminderTime.A_DAY: '1 dia',
            ReminderTime.A_HOUR: '1 hora',
        }.get(due, 'nenhum neste momento')

        lines = [
            f'🔔 **Lembretes do evento `{event.id}`:**',
            '',
            f'**1 semana:** {_state(event.a_weekly_notify)}',
            f'**3 dias:** {_state(event.three_days_notify)}',
            f'**1 dia:** {_state(event.a_day_notify)}',
            f'**1 hora:** {_state(event.a_hour_notify)}',
            '',
            f'**Janela atual:** {next_due}',
        ]

        await ctx.author.send('\n'.join(lines))
        logger.info(f'[BOT][COMMAND][EVENT-REMINDERS] Sent reminder states of event "{event.id}" to admin "{ctx.author.name}"')
