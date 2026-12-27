from .version_command import VersionCommandBot
from .info_command import InfoCommandBot
from .add_role_command import AddRoleCommandBot
from .event_session_link_command import EventSessionLinkCommandBot
from .event_recording_link_command import EventRecordingLinkCommandBot
from .server_status_command import ServerStatusCommandBot
from .events_command import EventsCommandBot, EventDetailsCommandBot
from .event_reminders_command import EventRemindersCommandBot
from .event_notify_command import EventNotifyCommandBot
from .send_message_command import SendMessageCommandBot
from .bot_permissions_command import BotPermissionsCommandBot
from .role_members_command import RoleMembersCommandBot


async def setup(bot):
    await bot.add_cog(VersionCommandBot(bot))
    await bot.add_cog(InfoCommandBot(bot))
    await bot.add_cog(AddRoleCommandBot(bot))
    await bot.add_cog(EventSessionLinkCommandBot(bot))
    await bot.add_cog(EventRecordingLinkCommandBot(bot))
    await bot.add_cog(ServerStatusCommandBot(bot))
    await bot.add_cog(EventsCommandBot(bot))
    await bot.add_cog(EventDetailsCommandBot(bot))
    await bot.add_cog(EventRemindersCommandBot(bot))
    await bot.add_cog(EventNotifyCommandBot(bot))
    await bot.add_cog(SendMessageCommandBot(bot))
    await bot.add_cog(BotPermissionsCommandBot(bot))
    await bot.add_cog(RoleMembersCommandBot(bot))
