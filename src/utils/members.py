"""
Members of a server grouped by role, formatted for Discord. Bots are never listed.
"""
import io

import discord

from utils.timezones import in_community_timezones

DISCORD_MESSAGE_LIMIT = 2000
# Never occurs in a username. Discord bans no symbol in nicknames, so none is guaranteed absent there.
NAME_SEPARATOR = '➜'
JOINED_FORMAT = '%Y-%m-%d %H:%M:%S'


async def load_members(guild) -> list:
    if not guild.chunked:
        await guild.chunk()
    return [member for member in guild.members if not member.bot]


def without_role(members: list) -> list:
    """Members that only have @everyone."""
    return [member for member in members if all(role.is_default() for role in member.roles)]


def joined_at(member) -> str:
    """When the member joined the server. Discord does not always give it."""
    if member.joined_at is None:
        return 'data desconhecida'
    dates = ' · '.join(
        f'{label} {local.strftime(JOINED_FORMAT)}' for label, local in in_community_timezones(member.joined_at))
    return f'joined {dates}'


def member_line(member) -> str:
    username = discord.utils.escape_markdown(member.name)
    name = discord.utils.escape_markdown(member.display_name)
    return f' {NAME_SEPARATOR} '.join((f'- {username}', name, joined_at(member)))


def member_section(title: str, members: list) -> str:
    lines = [f'## {discord.utils.escape_markdown(title)} ({len(members)})']
    lines += [member_line(member) for member in sorted(members, key=lambda m: m.name.lower())]
    return '\n'.join(lines)


async def send_document(destination, document: str, summary: str, filename: str) -> None:
    """Sends the document as a message or, when too long for one, as a Markdown file with a summary."""
    no_mentions = discord.AllowedMentions.none()
    if len(document) <= DISCORD_MESSAGE_LIMIT:
        await destination.send(document, allowed_mentions=no_mentions)
        return

    file = discord.File(io.BytesIO(document.encode('utf-8')), filename=filename)
    await destination.send(summary, file=file, allowed_mentions=no_mentions)
