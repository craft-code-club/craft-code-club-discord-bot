from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import re

from utils.timezones import get_brazil_timezone, get_canada_timezone, get_portugal_timezone

PENDING = 'pending'
SENDING = 'sending'

MAX_ATTACHMENTS_SIZE = 10 * 1024 * 1024
# A message still "sending" after this long was interrupted: it may or may not have been posted.
STALE_SENDING_AFTER = timedelta(minutes=15)
DATE_FORMAT = '%Y-%m-%d %H:%M'


@dataclass
class ScheduledFile:
    filename: str
    size: int
    spoiler: bool = False
    description: str | None = None


@dataclass
class ScheduledMessage:
    id: str
    send_at: datetime
    guild_id: int
    channel_id: int
    author_id: int
    author_name: str
    content: str
    files: list[ScheduledFile] = field(default_factory=list)
    status: str = PENDING
    claimed_at: datetime | None = None
    etag: str | None = None

    def is_due(self, now: datetime) -> bool:
        return self.status == PENDING and self.send_at <= now

    def is_too_late(self, now: datetime, max_delay: timedelta) -> bool:
        return now - self.send_at > max_delay

    def is_interrupted(self, now: datetime) -> bool:
        return self.status == SENDING and self.claimed_at is not None and now - self.claimed_at > STALE_SENDING_AFTER

    def formatted_send_at(self) -> str:
        return f'{self.send_at.strftime(DATE_FORMAT)} UTC'

    def send_at_by_timezone(self) -> list[str]:
        zones = (
            ('🌐 UTC', timezone.utc),
            ('🇵🇹 PT', get_portugal_timezone()),
            ('🇧🇷 BR', get_brazil_timezone()),
            ('🇨🇦 CA', get_canada_timezone()),
        )
        return [f'{label}: {self.send_at.astimezone(zone).strftime(DATE_FORMAT)}' for label, zone in zones]

    def time_remaining(self, now: datetime) -> str:
        seconds = (self.send_at - now).total_seconds()
        if seconds <= 0:
            return 'a enviar agora'

        # Rounded up, so it never reads zero while there is still time left.
        days, minutes = divmod(math.ceil(seconds / 60), 24 * 60)
        hours, minutes = divmod(minutes, 60)
        parts = [f'{value}{unit}' for value, unit in ((days, 'd'), (hours, 'h'), (minutes, 'm')) if value]
        return f'faltam {" ".join(parts)}'


def parse_schedule(text: str):
    """
    Splits `<yyyy-MM-dd HH:mm> <rest>` into (send_at in UTC, rest), or None when the format is wrong.
    """
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+(\S.*)', text, re.DOTALL)
    if not match:
        return None

    try:
        send_at = datetime.strptime(f'{match[1]} {match[2]}', DATE_FORMAT)
    except ValueError:
        return None

    return send_at.replace(tzinfo=timezone.utc), match[3]
