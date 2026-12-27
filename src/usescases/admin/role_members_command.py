import logging

from discord.ext import commands

from ._helpers import admin_guilds
from utils.members import load_members, member_section, send_document, without_role

logger = logging.getLogger(__name__)

# Asks for the members without any role. A real role could have this name: then both are shown.
NO_ROLE_ARGUMENT = '{no-role}'
NO_ROLE_TITLE = 'Sem role'


def find_roles(guild, text: str) -> list:
    """Every role matching a mention, an id or a name. Discord allows several roles with the same name."""
    role_id = text.removeprefix('<@&').removesuffix('>')
    if role_id.isdigit():
        role = guild.get_role(int(role_id))
        if role:
            return [role]
    def named(name):
        return [role for role in guild.roles if role.name.lower() == name.lower()]

    # In a DM Discord does not turn `@role` into a mention. The exact name goes first: it may start with @.
    return named(text) or named(text.removeprefix('@'))


def role_section(role, members: list, title: str = None) -> str:
    return member_section(title or role.name, [member for member in members if role in member.roles])


class RoleMembersCommandBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name='role-members', help='Lista os utilizadores por role (apenas administradores, via DM)', extras={'admin': True, 'scope': 'DM', 'usage': '[role | {no-role}]', 'notes': 'Sem argumento lista todos os roles. `{no-role}` mostra quem não tem nenhum.'})
    @commands.dm_only()
    async def role_members(self, ctx, *, role: str = ''):
        guilds = admin_guilds(self.bot, ctx.author.id)
        if not guilds:
            logger.warning(f'[BOT][COMMAND][ROLE-MEMBERS] User "{ctx.author.name}" is not a server admin. Ignoring')
            return

        query = role.strip()
        logger.info(f'[BOT][COMMAND][ROLE-MEMBERS] Requested by "{ctx.author.name}": "{query}"')

        for guild in guilds:
            members = await load_members(guild)
            sections = self.__sections(guild, members, query)
            title = f'# Utilizadores por role: {guild.name}'
            if not sections:
                sections = [f'❌ Role não encontrado: `{query}`.']
            await send_document(
                ctx.author, '\n\n'.join([title, *sections]),
                summary=f'{title}\nA lista é demasiado grande para uma mensagem: segue no ficheiro.',
                filename='role-members.md')

    def __sections(self, guild, members, query):
        if not query:
            # Highest first, as in the server settings. Roles of bots would always be empty.
            roles = sorted(guild.roles, key=lambda r: r.position, reverse=True)
            sections = [role_section(r, members) for r in roles if not r.is_default() and not r.is_bot_managed()]
            return sections + [member_section(NO_ROLE_TITLE, without_role(members))]

        roles = find_roles(guild, query)
        if query.lower() != NO_ROLE_ARGUMENT:
            return [role_section(r, members) for r in roles]

        sections = [role_section(r, members, title=f'{r.name} (role)') for r in roles]
        return sections + [member_section(NO_ROLE_TITLE, without_role(members))]
