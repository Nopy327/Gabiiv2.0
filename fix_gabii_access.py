from pathlib import Path
import ast


def patch(source):
    start = source.index('    try:\n        await rate_limit()\n        async with bot.session.get(\n            COUNT_URL,', source.index('async def _search_image('))
    end = source.index('    oversized_video = None', start)
    original = source[start:end]
    if 'history_limit = recent_result_limit(result_count)' not in original:
        raise ValueError('Unexpected search implementation; no changes made.')
    # General media needs only the public documented post-list operation.
    # No credentials are changed and denial from the post endpoint is respected.
    replacement = (
        '    if rating == "general":\n'
        '        auth_headers["User-Agent"] = f"Gabiiv2.0/2.0 (user #{DANBOORU_USER_ID})"\n'
        '        history_limit = RECENT_POST_LIMIT\n'
        '        attempts = 12\n'
        '    else:\n' + ''.join('    ' + line if line.strip() else line for line in original.splitlines(keepends=True))
    )
    replacement = replacement.replace("403: 'Danbooru denied access.'", "403: 'Danbooru denied access to the count endpoint (HTTP 403).'")
    source = source[:start] + replacement + source[end:]
    start = source.index('async def _search_image(')
    before, after = source[:start], source[start:]
    after = after.replace("403: 'Danbooru denied access.'", "403: 'Danbooru denied access to the posts endpoint (HTTP 403). Check account permissions.'", 1)
    anchor = '            valid = []\n            guild_limit = interaction.guild.filesize_limit'
    if after.count(anchor) != 1:
        raise ValueError('Unexpected post loop; no changes made.')
    after = after.replace(anchor, '            if rating == "general" and not posts:\n                break\n' + anchor, 1)
    result = before + after
    ast.parse(result)
    return result


if __name__ == '__main__':
    path = Path('bot.py')
    source = path.read_text(encoding='utf-8')
    result = patch(source)
    backup = Path('bot.py.before-access-fix')
    if not backup.exists():
        backup.write_text(source, encoding='utf-8')
    path.write_text(result, encoding='utf-8')
    print('Updated bot.py; syntax checked. Backup:', backup)
