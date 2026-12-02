import os
import logging

logger = logging.getLogger(__name__)


def parse_channel_id(env_var: str) -> int:
    raw = os.environ.get(env_var, '').strip()
    if raw and not raw.isdigit():
        logger.warning(f'[SERVICES][CHANNEL] {env_var} must be a Discord channel ID (digits).')
        return 0
    return int(raw) if raw.isdigit() else 0


async def get_or_fetch_channel(bot, channel_id: int):
    channel = bot.get_channel(channel_id)
    if channel is None:
        channel = await bot.fetch_channel(channel_id)
    return channel
