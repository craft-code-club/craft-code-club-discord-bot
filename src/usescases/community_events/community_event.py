from typing import List, Optional
from datetime import datetime
from dataclasses import dataclass
from enum import Enum

from utils.timezones import get_brazil_timezone, get_canada_timezone, get_portugal_timezone


class ReminderTime(Enum):
    A_WEEK = "1_week"
    THREE_DAYS = "3_days"
    A_DAY = "1_day"
    A_HOUR = "1_hour"


@dataclass
class CommunityEvent:
    id: str
    title: str
    description: str
    start_datetime: datetime
    end_datetime: datetime

    github_url: Optional[str] = None
    discord_event_id: Optional[str] = None

    location: Optional[str] = None
    type: Optional[str] = None
    banner: Optional[str] = None

    is_live: bool = False
    open_session: bool = False
    session_link: Optional[str] = None

    registration_link: Optional[str] = None
    recording_link: Optional[str] = None
    post_link: Optional[str] = None

    speakers: Optional[List[str]] = None
    tags: Optional[List[str]] = None

    a_weekly_notify: bool = False
    three_days_notify: bool = False
    a_day_notify: bool = False
    a_hour_notify: bool = False

    def event_details_url(self) -> str:
        return f"https://craftcodeclub.io/events/{self.id}"

    def banner_url(self) -> Optional[str]:
        return self.banner

    def discord_event_location(self) -> str:
        if self.has_recording_link() and self.is_live_event():
            return self.recording_link
        return self.event_details_url()

    def has_recording_link(self) -> bool:
        return bool(self.recording_link and self.recording_link.strip())

    def is_live_event(self) -> bool:
        return self.is_live

    def is_future_event(self) -> bool:
        now = datetime.now(get_brazil_timezone())
        event_time = self.start_datetime
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=now.tzinfo)
        return event_time > now

    def brazil_datetime(self) -> str:
        return self.start_datetime.strftime("%Y/%m/%d - %H:%M")

    def canada_datetime(self) -> str:
        # Convert from Brazil timezone (UTC-3) to Canada Pacific timezone (UTC-8/-7)
        brazil_tz = get_brazil_timezone()
        canada_tz = get_canada_timezone()

        # Localize the datetime to Brazil timezone if it's naive
        if self.start_datetime.tzinfo is None:
            brazil_time = self.start_datetime.replace(tzinfo=brazil_tz)
        else:
            brazil_time = self.start_datetime.astimezone(brazil_tz)

        # Convert to Canada timezone
        canada_time = brazil_time.astimezone(canada_tz)

        return canada_time.strftime("%Y/%m/%d - %H:%M")

    def portugal_datetime(self) -> str:
        # Convert from Brazil timezone (UTC-3) to Portugal timezone (UTC+0/+1)
        brazil_tz = get_brazil_timezone()
        portugal_tz = get_portugal_timezone()

        # Localize the datetime to Brazil timezone if it's naive
        if self.start_datetime.tzinfo is None:
            brazil_time = self.start_datetime.replace(tzinfo=brazil_tz)
        else:
            brazil_time = self.start_datetime.astimezone(brazil_tz)

        # Convert to Portugal timezone
        portugal_time = brazil_time.astimezone(portugal_tz)

        return portugal_time.strftime("%Y/%m/%d - %H:%M")

    def days_until_event(self, now: Optional[datetime] = None) -> int:
        if now is None:
            now = datetime.now(get_brazil_timezone())
        event_date = self.start_datetime
        if event_date.tzinfo is None:
            event_date = event_date.replace(tzinfo=now.tzinfo)
        else:
            event_date = event_date.astimezone(now.tzinfo)
        return (event_date.date() - now.date()).days

    def time_remaining(self, now: Optional[datetime] = None) -> str:
        if now is None:
            now = datetime.now(get_brazil_timezone())
        event_date = self.start_datetime
        if event_date.tzinfo is None:
            event_date = event_date.replace(tzinfo=now.tzinfo)
        else:
            event_date = event_date.astimezone(now.tzinfo)

        delta = event_date - now
        days = delta.days
        hours = delta.seconds // 3600

        if days >= 7 and days % 7 == 0:
            weeks = days // 7
            return '1 semana' if weeks == 1 else f'{weeks} semanas'
        if days >= 1:
            return '1 dia' if days == 1 else f'{days} dias'
        if days == 0 and hours >= 1:
            return '1 hora' if hours == 1 else f'{hours} horas'
        return 'menos de 1 hora'

    def reminder_time(self, now: Optional[datetime] = None) -> Optional[ReminderTime]:
        if now is None:
            now = datetime.now(get_brazil_timezone())
        now_date_only = now.date()

        event_date = self.start_datetime
        if event_date.tzinfo is None:
            event_date = event_date.replace(tzinfo=now.tzinfo)
        else:
            event_date = event_date.astimezone(now.tzinfo)
        event_date_only = event_date.date()

        delta_days = (event_date_only - now_date_only).days
        delta_hours = (event_date - now).total_seconds() / 3600

        if delta_hours <= 1:
            return ReminderTime.A_HOUR

        if delta_days == 1:
            return ReminderTime.A_DAY

        if delta_days == 3: # 3 days
            return ReminderTime.THREE_DAYS

        if 4 <= delta_days <= 7: # 1 week (catch-up from day 4)
            return ReminderTime.A_WEEK

        return None
