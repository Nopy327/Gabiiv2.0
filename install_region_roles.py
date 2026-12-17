"""Install region-role hooks into the existing bot.py without replacing other features."""
from pathlib import Path
import ast


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected exactly one matching bot.py anchor: {old.splitlines()[0]}')
    return source.replace(old, new, 1)


def patch(source):
    if 'from region_roles import RegionRoles' in source:
        if all(x in source for x in ('self.region_roles = RegionRoles()', 'await self.region_roles.ready(self, GUILD_ID)', 'async def on_raw_reaction_add(', 'async def on_raw_reaction_remove(')):
            return source
        raise ValueError('Partial region-role installation detected; no changes made.')
    if 'async def on_raw_reaction_add(' in source or 'async def on_raw_reaction_remove(' in source:
        raise ValueError('Existing reaction handlers detected; merge manually.')
    source = replace_once(source, 'from discord import app_commands\n', 'from discord import app_commands\nfrom region_roles import RegionRoles\n')
    source = replace_once(source, '        intents = discord.Intents.default()\n', '        intents = discord.Intents.default()\n        intents.guild_reactions = True\n')
    source = replace_once(source, '        self.ai = GabiiAI()\n', '        self.ai = GabiiAI()\n        self.region_roles = RegionRoles()\n')
    source = replace_once(source, '    async def on_message(self, message):\n        await self.ai.on_message(self, message)\n', '    async def on_raw_reaction_add(self, payload):\n        await self.region_roles.reaction(self, payload, added=True)\n\n    async def on_raw_reaction_remove(self, payload):\n        await self.region_roles.reaction(self, payload, added=False)\n\n    async def on_message(self, message):\n        await self.ai.on_message(self, message)\n')
    source = replace_once(source, "        print(redact_secrets(f'Online: {self.user}; AI enabled: {ENABLED}'), flush=True)\n", "        print(redact_secrets(f'Online: {self.user}; AI enabled: {ENABLED}'), flush=True)\n        await self.region_roles.ready(self, GUILD_ID)\n")
    ast.parse(source)
    return source


if __name__ == '__main__':
    path = Path('bot.py')
    module = Path('region_roles.py')
    if not module.is_file():
        raise SystemExit('Extract region_roles.py beside bot.py first.')
    ast.parse(module.read_text(encoding='utf-8'))
    original = path.read_text(encoding='utf-8')
    updated = patch(original)
    if updated != original:
        backup = Path('bot.py.before-region-roles')
        if not backup.exists():
            backup.write_text(original, encoding='utf-8')
        path.write_text(updated, encoding='utf-8')
        print('Region roles installed. Syntax checked. Backup:', backup)
    else:
        print('Region roles are already installed.')
