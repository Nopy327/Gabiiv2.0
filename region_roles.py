"""One-time region panel and numbered reaction role handling for Gabii."""
import asyncio
import os
import discord

CHANNEL_ID = 1574107406676267100
ROLE_NAMES = (
    'UTC+1 / Europe', 'UTC+7 / Asia', 'UTC+2 / Africa',
    'UTC-6 / North America', 'UTC-4 / South America', 'UTC+10 / Oceania',
    'UTC+0 / Antarctica', 'UTC+15 / Moon',
)
EMOJIS = tuple(f'{i}\ufe0f\u20e3' for i in range(1, 9))
BLUE = 0x3498DB
MESSAGE = (
    '**Select your region**\n'
    '```text\n'
    '1. UTC+1  / Europe\n'
    '2. UTC+7  / Asia\n'
    '3. UTC+2  / Africa\n'
    '4. UTC-6  / North America\n'
    '5. UTC-4  / South America\n'
    '6. UTC+10 / Oceania\n'
    '7. UTC+0  / Antarctica\n'
    '8. UTC+15 / Moon\n\n'
    'Notice: The UTC timezone represents the approximate\n'
    'middle of each continent.\n```'
)
REASON = 'Gabii region reaction roles'


def emoji_index(emoji):
    if getattr(emoji, 'id', None) is not None:
        return None
    value = str(emoji).replace('\ufe0f', '')
    if len(value) == 2 and value[0] in '12345678' and value[1] == '\u20e3':
        return int(value[0]) - 1
    return None


class RegionRoles:
    def __init__(self):
        self.message_id = None
        self.channel = None
        self.guild_id = None
        self.role_ids = ()
        self.setup_lock = asyncio.Lock()
        self.user_locks = [asyncio.Lock() for _ in range(64)]

    @staticmethod
    def _manageable(role, me):
        return (role is not None and not role.managed and not role.is_default()
                and role.permissions.value == 0 and role < me.top_role)

    async def _resolve_roles(self, guild, me, create=False):
        existing = await guild.fetch_roles()
        selected = []
        # Validate all existing names before changing anything.
        for name in ROLE_NAMES:
            matches = [role for role in existing if role.name == name]
            if len(matches) > 1:
                raise RuntimeError(f'Duplicate region role: {name}')
            role = matches[0] if matches else None
            if role is not None and not self._manageable(role, me):
                raise RuntimeError(f'Unsafe or unmanageable region role: {name}')
            if role is None and not create:
                raise RuntimeError(f'Missing region role: {name}')
            selected.append(role)
        for i, role in enumerate(selected):
            if role is None:
                role = await guild.create_role(name=ROLE_NAMES[i], permissions=discord.Permissions.none(),
                    colour=discord.Colour(BLUE), hoist=False, mentionable=False, reason=REASON)
            elif create and role.colour.value != BLUE:
                role = await role.edit(colour=discord.Colour(BLUE), reason=REASON)
            if not self._manageable(role, me):
                raise RuntimeError(f'Role must be below Gabii: {ROLE_NAMES[i]}')
            selected[i] = role
        return selected

    async def ready(self, client, guild_id):
        setting = os.getenv('GABII_REGION_MESSAGE_ID', '').strip()
        if not setting:
            return  # Unconfigured: never create or post anything.
        async with self.setup_lock:
            if self.message_id is not None:
                return
            if setting != 'setup' and (not setting.isascii() or not setting.isdecimal()):
                print('Gabii region roles: invalid GABII_REGION_MESSAGE_ID', flush=True)
                return
            try:
                channel = client.get_channel(CHANNEL_ID) or await client.fetch_channel(CHANNEL_ID)
                if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild_id:
                    raise RuntimeError('Region channel is not a text channel in the configured server')
                guild = channel.guild
                me = guild.me or await guild.fetch_member(client.user.id)
                perms = channel.permissions_for(me)
                if not me.guild_permissions.manage_roles or not all((perms.view_channel, perms.read_message_history,
                        perms.send_messages, perms.add_reactions, perms.manage_messages)):
                    raise RuntimeError('Missing region-role or channel permissions')
                if setting == 'setup':
                    # Recover the exact existing bot-authored message, even after a crash.
                    # A complete history scan is deliberate: never assume absence on a partial scan.
                    found = []
                    async for msg in channel.history(limit=None):
                        if msg.author.id == client.user.id and msg.content == MESSAGE:
                            found.append(msg)
                            if len(found) > 1:
                                raise RuntimeError('Multiple existing region panels; select the message ID manually')
                    roles = await self._resolve_roles(guild, me, create=True)
                    message = found[0] if found else await channel.send(MESSAGE, allowed_mentions=discord.AllowedMentions.none())
                    for i, emoji in enumerate(EMOJIS):
                        if not any(r.me and emoji_index(r.emoji) == i for r in message.reactions):
                            await message.add_reaction(emoji)
                else:
                    # Normal startup only fetches and validates. It NEVER sends a message.
                    message = await channel.fetch_message(int(setting))
                    if message.author.id != client.user.id or message.content != MESSAGE:
                        raise RuntimeError('Configured message is not the expected Gabii region panel')
                    roles = await self._resolve_roles(guild, me, create=False)
                self.channel = channel
                self.guild_id = guild_id
                self.role_ids = tuple(role.id for role in roles)
                self.message_id = message.id
                print(f'Gabii region roles ready. GABII_REGION_MESSAGE_ID={message.id}', flush=True)
            except discord.HTTPException as exc:
                print(f'Gabii region setup failed: HTTP {exc.status} (Discord code {exc.code})', flush=True)
            except RuntimeError as exc:
                print(f'Gabii region setup failed: {exc}', flush=True)

    async def reaction(self, client, payload, added):
        if (self.message_id is None or payload.message_id != self.message_id
                or payload.channel_id != CHANNEL_ID or payload.guild_id != self.guild_id
                or payload.user_id == client.user.id):
            return
        index = emoji_index(payload.emoji)
        if index is None:
            return
        async with self.user_locks[payload.user_id % len(self.user_locks)]:
            try:
                guild = self.channel.guild
                member = await guild.fetch_member(payload.user_id)
                if member.bot:
                    return
                me = guild.me or await guild.fetch_member(client.user.id)
                roles = [guild.get_role(role_id) for role_id in self.role_ids]
                if not all(self._manageable(role, me) and role.name == name
                           for role, name in zip(roles, ROLE_NAMES)):
                    print('Gabii region roles: role changed or is no longer manageable', flush=True)
                    return
                chosen = roles[index]
                if added:
                    # Individual atomic role operations preserve unrelated roles.
                    if chosen not in member.roles:
                        await member.add_roles(chosen, reason=REASON)
                    old_roles = [role for role in roles if role != chosen and role in member.roles]
                    if old_roles:
                        await member.remove_roles(*old_roles, reason=REASON)
                    # Remove only this member's other numbered reactions, never the bot's.
                    message = await self.channel.fetch_message(self.message_id)
                    for i, emoji in enumerate(EMOJIS):
                        if i != index:
                            await message.remove_reaction(emoji, member)
                elif chosen in member.roles:
                    # Ignore a stale remove event if the member has already re-added it.
                    message = await self.channel.fetch_message(self.message_id)
                    for reaction in message.reactions:
                        if emoji_index(reaction.emoji) == index:
                            async for user in reaction.users(limit=None):
                                if user.id == member.id:
                                    return
                    await member.remove_roles(chosen, reason=REASON)
            except discord.NotFound:
                # Member left, or the configured panel was deleted. Never repost here.
                return
            except discord.HTTPException as exc:
                print(f'Gabii region reaction failed: HTTP {exc.status} (Discord code {exc.code})', flush=True)
