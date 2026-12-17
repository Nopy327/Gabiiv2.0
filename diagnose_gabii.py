"""Install redacted diagnostics for Gabii startup and general commands.
Does not alter media selection, authentication, or access restrictions.
"""
from pathlib import Path
import ast


def patch(source: str) -> str:
    if '# GABII_DIAGNOSTICS_V1' in source:
        return source

    def replace_once(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError('Unexpected bot.py version; no changes made.')
        source = source.replace(old, new, 1)

    replace_once('import logging\n', 'import logging\nimport traceback\n')
    replace_once("TOKEN = os.environ['DISCORD_TOKEN']\n", '''# GABII_DIAGNOSTICS_V1
_required_settings = (
    'DISCORD_TOKEN', 'GUILD_ID', 'DANBOORU_USERNAME', 'DANBOORU_API_KEY',
    'DANBOORU_USER_ID', 'DANBOORU_AUTOCOMPLETE_KEY',
)
_missing_settings = [name for name in _required_settings if not os.getenv(name, '').strip()]
if _missing_settings:
    raise SystemExit('Missing Railway variables: ' + ', '.join(_missing_settings))
if not os.environ['GUILD_ID'].strip().isdigit():
    raise SystemExit('GUILD_ID must contain only digits.')

TOKEN = os.environ['DISCORD_TOKEN']
''')
    replace_once("            async with bot.session.get(API_URL, params=params, headers=auth_headers, allow_redirects=False) as response:\n                if 300 <= response.status < 400:\n", '''            async with bot.session.get(API_URL, params=params, headers=auth_headers, allow_redirects=False) as response:
                if rating == 'general' and response.status != 200:
                    print(f'Gabii general posts request: HTTP {response.status}; '
                          f'JSON response: {response.content_type == "application/json"}; '
                          f'Cloudflare challenge: {response.headers.get("cf-mitigated") == "challenge"}', flush=True)
                if 300 <= response.status < 400:
''')
    replace_once("        print(type(error).__name__, flush=True)\n        message = 'An unexpected error occurred.'", """        if interaction.command and interaction.command.name in {'image', 'cleanimage', 'help'}:
            frames = traceback.extract_tb(original.__traceback__)
            locations = ' > '.join(f'{frame.name}:{frame.lineno}' for frame in frames[-5:])
            print(f'Gabii command failure: {type(original).__name__}; {locations}', flush=True)
        else:
            print(type(error).__name__, flush=True)
        message = 'An unexpected error occurred.'""")
    replace_once("        logging.getLogger('gabii').error('Bot stopped: %s', type(exc).__name__)\n", """        frames = traceback.extract_tb(exc.__traceback__)
        locations = ' > '.join(f'{frame.name}:{frame.lineno}' for frame in frames[-5:])
        logging.getLogger('gabii').error('Bot stopped: %s; %s', type(exc).__name__, locations)
""")
    ast.parse(source)
    return source


if __name__ == '__main__':
    path = Path('bot.py')
    source = path.read_text(encoding='utf-8')
    result = patch(source)
    if source == result:
        print('Diagnostics already installed.')
    else:
        backup = Path('bot.py.before-diagnostics')
        if not backup.exists():
            backup.write_text(source, encoding='utf-8')
        path.write_text(result, encoding='utf-8')
        print('Diagnostics installed; syntax checked. Backup:', backup)
