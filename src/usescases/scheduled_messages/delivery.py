import asyncio
import io

import discord

from usescases.scheduled_messages.scheduled_message import ScheduledMessage


async def post_scheduled_message(channel, dao, message: ScheduledMessage, allowed_mentions: discord.AllowedMentions):
    """Posts the stored text and files, so a test shows exactly what the scheduled delivery will post."""
    contents = await asyncio.to_thread(dao.get_files, message) if message.files else []
    files = [
        discord.File(io.BytesIO(content), filename=info.filename, spoiler=info.spoiler, description=info.description)
        for info, content in zip(message.files, contents)
    ]
    await channel.send(message.content or None, files=files, allowed_mentions=allowed_mentions)
