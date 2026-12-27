import logging
from datetime import time, timezone

from discord.ext import commands, tasks

from usescases.community_events.channel import get_or_fetch_channel, parse_channel_id
from utils.members import load_members, member_section, send_document, without_role

logger = logging.getLogger(__name__)

REPORT_TIME = time(hour=22, tzinfo=timezone.utc)


async def setup(bot):
    await bot.add_cog(ServerReportTaskBot(bot))


async def members_without_role(guild):
    """One check of the report: returns its section, or None when there is nothing to warn about."""
    members = without_role(await load_members(guild))
    return member_section('Sem role', members) if members else None


# A new check is a function like the one above, added here.
CHECKS = (members_without_role,)


class ServerReportTaskBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logs_channel_id = parse_channel_id('LOGS_CHANNEL_ID')

        if not self.logs_channel_id:
            logger.warning('[BOT][TASK][SERVER REPORT] LOGS_CHANNEL_ID is not set. Task will not run.')
            return

        self.report.start()

    def cog_unload(self):
        self.report.cancel()

    @tasks.loop(time=REPORT_TIME)
    async def report(self):
        try:
            channel = await get_or_fetch_channel(self.bot, self.logs_channel_id)
            # Only the server of the channel: names of one server are never posted in another.
            guild = channel.guild
        except Exception:
            logger.exception('[BOT][TASK][SERVER REPORT] Could not open the log channel')
            return

        sections = []
        for check in CHECKS:
            try:
                section = await check(guild)
                if section:
                    sections.append(section)
            except Exception:
                logger.exception(f'[BOT][TASK][SERVER REPORT] Check "{check.__name__}" failed')

        if not sections:
            logger.info(f'[BOT][TASK][SERVER REPORT] Nothing to report in guild "{guild.name}"')
            return

        title = f'# ⚠️ Relatório do servidor: {guild.name}'
        # Each section starts with its heading, which has the count.
        totals = '\n'.join(section.split('\n', 1)[0] for section in sections)
        try:
            # Sent directly rather than logged: the log handler truncates and wraps in a code block.
            await send_document(
                channel, '\n\n'.join([title, *sections]),
                summary=f'{title}\n{totals}\nA lista completa segue no ficheiro.',
                filename='server-report.md')
            logger.info(f'[BOT][TASK][SERVER REPORT] Report sent for guild "{guild.name}"')
        except Exception:
            logger.exception('[BOT][TASK][SERVER REPORT] Failed to send the report')

    @report.before_loop
    async def before_report(self):
        await self.bot.wait_until_ready()
