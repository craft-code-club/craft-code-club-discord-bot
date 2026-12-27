import difflib
import logging

import discord
from discord.ext import commands

from ._helpers import admin_guilds, find_role, send_chunked
from utils.channel_messages import duplicate_channels_message, find_channels

logger = logging.getLogger(__name__)

# What the bot's own commands and tasks need.
BOT_PERMISSIONS = (
    'view_channel', 'send_messages', 'send_messages_in_threads', 'embed_links', 'attach_files',
    'mention_everyone', 'manage_roles', 'manage_messages', 'manage_events', 'create_events',
)
# Older names the library keeps for a permission listed under its current one.
OLD_NAMES = {
    'read_messages', 'manage_permissions', 'external_emojis', 'external_stickers',
    'manage_emojis', 'manage_emojis_and_stickers', 'send_polls',
}
# Names shown by Discord that differ from the library ones.
DISCORD_NAMES = {
    'create_instant_invite': 'Create Invite',
    'manage_guild': 'Manage Server',
    'mention_everyone': 'Mention @everyone, @here, and All Roles',
    'moderate_members': 'Timeout Members',
    'view_channel': 'View Channels',
}
# With "Require 2FA for moderator actions", these also depend on the 2FA of the bot owner.
MFA_PERMISSIONS = {
    'administrator', 'ban_members', 'kick_members', 'manage_channels', 'manage_expressions', 'manage_guild',
    'manage_messages', 'manage_roles', 'manage_threads', 'manage_webhooks', 'moderate_members',
}
# Discord does not let these be used in a channel where the bot cannot send messages.
NEEDS_SEND_MESSAGES = {'attach_files', 'embed_links', 'mention_everyone', 'send_tts_messages'}
MFA_WARNING = '⚠️ O servidor exige 2FA: confirma que a conta dona do bot o tem ativo.'


def normalize(name: str) -> str:
    return '_'.join(name.lower().split())


ACCEPTED_NAMES = {name: name for name in discord.Permissions.VALID_FLAGS}
ACCEPTED_NAMES.update({normalize(shown): name for name, shown in DISCORD_NAMES.items()})


def permission_names() -> list[str]:
    return sorted(set(discord.Permissions.VALID_FLAGS) - OLD_NAMES)


def parse_query(text: str):
    """
    Splits `<permission> [target]` into (permission, target). The permission may have spaces, as shown
    by Discord, so the longest known name at the start wins. The permission is None when unknown.
    """
    words = text.split()
    for size in range(len(words), 0, -1):
        name = ACCEPTED_NAMES.get(normalize(' '.join(words[:size])))
        if name:
            return name, ' '.join(words[size:])
    return None, text


def label(name: str) -> str:
    return DISCORD_NAMES['view_channel'] if name == 'view_channel' else name.replace('_', ' ').title()


def mark(ok: bool) -> str:
    return '✅' if ok else '❌'


def expected_error(permission: str) -> str:
    """What Discord answers when the bot tries without the permission. Nothing is executed here."""
    if permission == 'mention_everyone':
        return 'Erro esperado: nenhum. O Discord publica a mensagem, mas não notifica ninguém.'
    return 'Erro esperado se tentar: `50013 (Missing Permissions)`'


def denying_overwrites(channel, me, permission: str):
    """Who the channel rules that take the permission from the bot are for, or an empty list."""
    def value(target):
        return getattr(channel.overwrites_for(target), permission)

    # Same precedence as Discord: the bot itself, then its roles (an allow wins), then @everyone.
    if value(me) is not None:
        return ['o próprio bot'] if value(me) is False else []
    roles = [role for role in me.roles if not role.is_default()]
    if any(value(role) is True for role in roles):
        return []
    denied = [f'o role {role.name}' for role in roles if value(role) is False]
    if denied:
        return denied
    return ['o role @everyone'] if value(channel.guild.default_role) is False else []


class BotPermissionsCommandBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name='bot-permissions-diagnostic', help='Mostra o que o bot tem permissão para fazer (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '[permissão | list | list granted] [role ou #canal]', 'notes': 'Exemplo: `manage_roles member`. `list` mostra os nomes das permissões e `list granted` só as que o bot tem.'})
    @commands.dm_only()
    async def diagnostic(self, ctx, *, text: str = ''):
        guilds = admin_guilds(self.bot, ctx.author.id)
        if not guilds:
            logger.warning(f'[BOT][COMMAND][BOT-PERMISSIONS-DIAGNOSTIC] User "{ctx.author.name}" is not a server admin. Ignoring')
            return

        logger.info(f'[BOT][COMMAND][BOT-PERMISSIONS-DIAGNOSTIC] Requested by "{ctx.author.name}": "{text}"')

        query = text.strip()
        listing = ' '.join(query.lower().split())
        if not query:
            report = [self.__summary(guild) for guild in guilds]
        elif listing in ('list', 'list granted'):
            report = [self.__list(guild, only_granted=listing == 'list granted') for guild in guilds]
        else:
            permission, target = parse_query(query)
            if permission is None:
                await send_chunked(ctx.author, self.__unknown(query))
                return
            report = [self.__check(guild, permission, target) for guild in guilds]

        await send_chunked(ctx.author, '\n\n'.join(report))

    def __summary(self, guild):
        granted = guild.me.guild_permissions
        top_role = guild.me.top_role
        lines = [f'**{guild.name}** (role do bot: {top_role.name}, posição {top_role.position})']
        lines += [f'{mark(getattr(granted, name))} {label(name)}' for name in BOT_PERMISSIONS]
        return '\n'.join(lines)

    def __list(self, guild, only_granted):
        granted = guild.me.guild_permissions
        names = [name for name in permission_names() if getattr(granted, name) or not only_granted]
        title = 'permissões que o bot tem' if only_granted else 'permissões (✅ o bot tem)'
        lines = [f'**{guild.name}**: {title}']
        lines += [f'{mark(getattr(granted, name))} `{name}` ({DISCORD_NAMES.get(name, label(name))})' for name in names]
        if not names:
            lines.append('O bot não tem nenhuma permissão neste servidor.')
        return '\n'.join(lines)

    def __unknown(self, query):
        words = query.split()
        candidates = [normalize(words[0]), normalize(' '.join(words[:2]))]
        suggestion = next(
            (match for candidate in candidates for match in difflib.get_close_matches(candidate, permission_names(), 1, 0.75)),
            None)

        reply = f'❌ Permissão desconhecida: `{words[0]}`.'
        if suggestion:
            reply += f'\nQuerias dizer `{suggestion}`?'
        return reply + '\nVê todas com `/bot-permissions-diagnostic list`.'

    def __check(self, guild, permission, target):
        if not target:
            lines = self.__check_guild(guild, permission)
        elif target.startswith(('#', '<#')) or target.isdigit():
            lines = self.__check_channel(guild, permission, target)
        else:
            lines = self.__check_role(guild, permission, target)

        if permission in MFA_PERMISSIONS and guild.mfa_level == discord.MFALevel.require_2fa:
            lines.append(MFA_WARNING)
        return '\n'.join(lines)

    def __check_guild(self, guild, permission):
        ok = getattr(guild.me.guild_permissions, permission)
        verb = 'tem' if ok else 'não tem'
        lines = [f'**{guild.name}**', f'{mark(ok)} O bot {verb} a permissão {label(permission)} no servidor.']
        if not ok:
            lines += self.__missing_in_server(guild, permission)
            lines.append(expected_error(permission))
        return lines

    def __missing_in_server(self, guild, permission):
        return [
            f'Porquê: nenhum role do bot tem {label(permission)}.',
            f'Como corrigir: Server Settings → Roles → {guild.me.top_role.name} → ativa {label(permission)}.',
        ]

    def __check_channel(self, guild, permission, target):
        channels = find_channels([guild], target)
        if not channels:
            return [f'**{guild.name}**', f'❌ Canal não encontrado: `{target}`.']
        if len(channels) > 1:
            return [duplicate_channels_message(channels)]

        channel = channels[0]
        ok = getattr(channel.permissions_for(guild.me), permission)
        verb = 'tem' if ok else 'não tem'
        lines = [
            f'**{guild.name}**: {label(permission)} em #{channel.name}',
            f'{mark(ok)} O bot {verb} esta permissão neste canal.',
        ]
        if not ok:
            lines += self.__explain_channel(guild, channel, permission)
        return lines

    def __explain_channel(self, guild, channel, permission):
        me = guild.me
        granted = channel.permissions_for(me)
        # A thread has no rules of its own: they are the ones of its channel.
        rules = channel.parent if isinstance(channel, discord.Thread) else channel

        if not granted.view_channel:
            cause, error = 'view_channel', 'Erro esperado se tentar: `50001 (Missing Access)`'
            lines = [] if permission == cause else ['Porquê: o bot nem sequer vê este canal (falta View Channels).']
        elif permission in NEEDS_SEND_MESSAGES and not granted.send_messages:
            cause, error = 'send_messages', expected_error('send_messages')
            lines = [f'Porquê: {label(permission)} depende de Send Messages, que o bot não tem neste canal.']
        else:
            cause, error = permission, expected_error(permission)
            lines = []

        denied = denying_overwrites(rules, me, cause)
        if denied:
            lines.append(f'Porquê: a regra do canal para {" e ".join(denied)} nega {label(cause)}.')
            fix = (f'retira a negação na regra do próprio bot' if denied == ['o próprio bot']
                   else f'permite {label(cause)} ao role {me.top_role.name}')
            lines.append(f'Como corrigir: nas permissões de #{rules.name}, {fix}.')
        elif not getattr(me.guild_permissions, cause):
            lines += self.__missing_in_server(guild, cause)
        else:
            lines.append('Não identifiquei a causa: vê as permissões do canal e se o bot está em timeout.')
        lines.append(error)
        return lines

    def __check_role(self, guild, permission, target):
        if permission != 'manage_roles':
            return [f'**{guild.name}**', '❌ Só `manage_roles` aceita um role como alvo. Para um canal usa `#nome`.']

        role_id = target.removeprefix('<@&').removesuffix('>')
        role = guild.get_role(int(role_id)) if role_id.isdigit() else find_role(guild, target)
        if role is None:
            return [f'**{guild.name}**', f'❌ Role não encontrado: `{target}`.']

        me = guild.me
        granted = me.guild_permissions.manage_roles
        above = me.top_role > role or me.id == guild.owner_id
        assignable = not role.managed and not role.is_default()
        relation = 'acima' if above else 'abaixo'
        lines = [
            f'**{guild.name}**: {label(permission)} no role "{role.name}"',
            f'{mark(granted)} O bot {"tem" if granted else "não tem"} a permissão Manage Roles',
            f'{mark(above)} Role do bot ({me.top_role.name}, {me.top_role.position}) '
            f'{relation if role != me.top_role else "igual a, e não acima,"} de "{role.name}" ({role.position})',
        ]
        if role.is_default():
            lines.append('❌ O role @everyone não pode ser atribuído')
        elif role.managed:
            lines.append('❌ Role é gerido por uma integração: o Discord não deixa atribuí-lo manualmente nem por bots')
        else:
            lines.append('✅ Role não é gerido por uma integração')

        if granted and above and assignable:
            lines.append('➡️ O bot consegue atribuir este role.')
        else:
            advice = '➡️ O bot NÃO consegue atribuir este role.'
            if not granted:
                advice += ' Ativa Manage Roles no role do bot.'
            if not above and assignable:
                advice += f' Sobe o role {me.top_role.name} acima de "{role.name}".'
            lines.append(advice)
            if assignable:
                lines.append(expected_error('manage_roles'))
        return lines
