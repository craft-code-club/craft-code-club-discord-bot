import discord
from usescases.community_events.community_event import CommunityEvent, ReminderTime
from utils.image_service import image_service
from datetime import datetime, timezone

from utils.timezones import get_brazil_timezone

class EventMessageFormatter:
    def __init__(self):
        self.notification_titles = {
            ReminderTime.A_WEEK: "Evento em 1 semana!",
            ReminderTime.THREE_DAYS: "Evento em 3 dias!",
            ReminderTime.A_DAY: "Evento amanhã!",
            ReminderTime.A_HOUR: "Evento começando em 1 hora!"
        }

    async def format_to_discord_event(self, event: CommunityEvent) -> dict[str, object]:
        # Convert from São Paulo time to UTC
        sao_paulo_tz = get_brazil_timezone()
        utc_tz = timezone.utc

        # Ensure the datetime objects have timezone info
        start_time_utc = event.start_datetime.replace(tzinfo=sao_paulo_tz).astimezone(utc_tz)
        end_time_utc = event.end_datetime.replace(tzinfo=sao_paulo_tz).astimezone(utc_tz)

        # Build event creation parameters
        event_params: dict[str, object] = {
            'name': event.title,
            'description': event.description,
            'start_time': start_time_utc,
            'end_time': end_time_utc,
            'privacy_level': discord.PrivacyLevel.guild_only,
            'entity_type': discord.EntityType.external,
            'location': event.discord_event_location()
        }

        banner_url = event.banner_url()
        if banner_url:
            image_bytes = await image_service.download_image_bytes(banner_url)
        else:
            image_bytes = None

        if image_bytes:
            event_params['image'] = image_bytes

        return event_params

    def format_to_message(self, event: CommunityEvent, now: datetime | None = None, reminder_time: ReminderTime | None = None, title: str | None = None) -> discord.Embed:
        brazil_tz = get_brazil_timezone()
        if now is None:
            now = datetime.now(brazil_tz)
        elif now.tzinfo is None:
            now = now.replace(tzinfo=brazil_tz)
        else:
            now = now.astimezone(brazil_tz)
        reminder_time = reminder_time or event.reminder_time(now)
        if title:
            reminder_title = title
        elif reminder_time == ReminderTime.A_WEEK:
            days = event.days_until_event(now)
            reminder_title = "Evento em 1 semana!" if days == 7 else f"Evento em {days} dias!"
        else:
            reminder_title = self.notification_titles.get(reminder_time) if reminder_time else None
            reminder_title = reminder_title or "Evento"
        safe_title = discord.utils.escape_mentions(event.title)
        safe_description = discord.utils.escape_mentions(event.description)
        event_description = f"***{reminder_title}***\n\n{safe_description}"

        # Create the embed
        embed = discord.Embed(
            title = f"📢 {safe_title}",
            description = event_description,
            color = 0x2ecc71 # Green color
        )

        embed.add_field(
            name = "🇧🇷",
            value = f"*{event.brazil_datetime()}*",
            inline = True)

        embed.add_field(
            name = "🇨🇦",
            value = f"*{event.canada_datetime()}*",
            inline = True)

        embed.add_field(
            name = "🇵🇹",
            value = f"*{event.portugal_datetime()}*",
            inline = True)

        if (event.session_link and event.session_link.strip()) and event.open_session and reminder_time == ReminderTime.A_HOUR:
            safe_session_link = event.session_link.strip().replace(')', '%29')
            embed.add_field(
                name = "🧑‍💻 Participar",
                value = f"[Clique aqui para participar conosco]({safe_session_link})",
                inline = False)

        if event.recording_link and event.recording_link.strip():
            safe_recording_link = event.recording_link.strip().replace(')', '%29')
            embed.add_field(
                name = "📺 Live",
                value = f"[Clique aqui para assistir a live]({safe_recording_link})",
                inline = False)

        embed.add_field(
            name = "🔗 Detalhes",
            value = f"[Clique aqui para ver os detalhes do evento]({event.event_details_url()})",
            inline = False)

        embed.set_author(
            name = "Ver detalhes completos",
            url = event.event_details_url(),
            icon_url = "https://craftcodeclub.io/logo.png")

        banner_url = event.banner_url()
        if banner_url:
            embed.set_image(url = banner_url)

        return embed


# Global instance
event_formatter = EventMessageFormatter()
