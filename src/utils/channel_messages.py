"""
Rules of a message an administrator posts to a channel through the bot, now or scheduled.
"""
import re
import discord

MAX_MESSAGE_LENGTH = 2000


def split_reference(text: str):
    """
    Splits `<channel> <message>` into (channel, message), or None when there is no channel.
    Only the separator after the channel is dropped: the message itself stays as typed.
    """
    match = re.fullmatch(r'(\S+)(?:[^\S\n]*\n|[^\S\n]+)?(.*)', text, re.DOTALL)
    return match.groups() if match else None


def find_channels(guilds, reference):
    """
    Channels of `guilds` that can receive messages and match `reference`:
    a channel id, a `<#id>` mention or `#name`.
    """
    match = re.fullmatch(r'<#(\d+)>', reference) or re.fullmatch(r'(\d+)', reference)
    if match:
        channels = (guild.get_channel_or_thread(int(match.group(1))) for guild in guilds)
        return [c for c in channels if isinstance(c, discord.abc.Messageable)]

    if not reference.startswith('#'):
        return []

    name = reference[1:].lower()
    return [
        channel
        for guild in guilds
        for channel in [*guild.text_channels, *guild.voice_channels, *guild.stage_channels, *guild.threads]
        if channel.name.lower() == name
    ]


def duplicate_channels_message(channels) -> str:
    options = '\n'.join(f'- {channel.guild.name}: #{channel.name} (`{channel.id}`)' for channel in channels)
    return f'❌ Há vários canais com esse nome. Usa o id:\n{options}'


def validate_message(channel, content: str, attachments):
    """
    Returns the reason the message cannot be sent as is, or None.
    `attachments` are objects with `filename` and `size`.
    """
    if len(content) > MAX_MESSAGE_LENGTH:
        return f'A mensagem tem {len(content)} caracteres e o limite é {MAX_MESSAGE_LENGTH}.'

    too_big = [a.filename for a in attachments if a.size > channel.guild.filesize_limit]
    if too_big:
        limit = channel.guild.filesize_limit // (1024 * 1024)
        return f'Ficheiros acima do limite do servidor ({limit} MB): {", ".join(too_big)}.'

    permissions = channel.permissions_for(channel.guild.me)
    missing = []
    if not permissions.view_channel:
        missing.append('View Channel')
    if isinstance(channel, discord.Thread):
        if not permissions.send_messages_in_threads:
            missing.append('Send Messages in Threads')
    elif not permissions.send_messages:
        missing.append('Send Messages')
    if attachments and not permissions.attach_files:
        missing.append('Attach Files')
    # Without it Discord posts the text but silently notifies nobody.
    if _needs_mention_permission(channel.guild, content) and not permissions.mention_everyone:
        missing.append('Mention Everyone')

    if missing:
        return f'O bot não tem as permissões necessárias em #{channel.name}: {", ".join(missing)}.'
    return None


def message_mentions() -> discord.AllowedMentions:
    """Every mention written in the message notifies."""
    return discord.AllowedMentions(everyone=True, users=True, roles=True)


def _needs_mention_permission(guild, content):
    if '@everyone' in content or '@here' in content:
        return True

    roles = (guild.get_role(int(role_id)) for role_id in re.findall(r'<@&(\d+)>', content))
    return any(role is not None and not role.mentionable for role in roles)
