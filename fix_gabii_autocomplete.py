"""Patch Gabii's General media searches and autocomplete. Run beside bot.py."""
import ast
from pathlib import Path

MARKER = '# GABII_GENERAL_SEARCH_FIX_V1'

HELPER = '''# GABII_GENERAL_SEARCH_FIX_V1
def general_candidate_count(posts, wants_video, wants_animation, clean, max_size):
    ids = set()
    for post in posts:
        if not isinstance(post, dict) or post.get('rating') != 'g':
            continue
        if post.get('is_deleted') or post.get('is_banned'):
            continue
        pid = str(post.get('id', ''))
        if not pid.isascii() or not pid.isdigit() or len(pid) > 24 or redact_secrets(pid) != pid:
            continue
        if not allowed_media_url(post.get('file_url')):
            continue
        ext = post.get('file_ext')
        if ext in {'mp4', 'webm'}:
            if not wants_animation:
                continue
        elif wants_video or ext not in {'jpg', 'jpeg', 'png', 'gif', 'webp'}:
            continue
        elif clean:
            if (post.get('file_size') or 0) > max_size:
                continue
        elif not (wants_animation and ext == 'gif'):
            if (post.get('image_width') or 0) < 600 or (post.get('image_height') or 0) < 400:
                continue
        ids.add(pid)
    return len(ids)


'''

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected exactly one code anchor: {old[:85]!r}. No changes written.')
    return source.replace(old, new, 1)


def patch(source):
    if MARKER in source:
        return source
    # Await the existing bounded task on a cold cache, but only for General commands.
    start = source.index('async def tag_autocomplete(')
    end = source.index('\n@bot.tree.command(', start)
    block = source[start:end]
    old = '''        results = []
        from_prefix = True
        for length in range(len(term) - 1, 1, -1):'''
    new = '''        results = []
        from_prefix = True
        command_name = getattr(interaction.command, 'name', '')
        selected_rating = getattr(interaction.namespace, 'rating', None)
        selected_rating = getattr(selected_rating, 'value', selected_rating)
        general_search = command_name in {'image', 'cleanimage'} or (
            command_name in {'ratedimage', 'cleanratedimage'} and selected_rating == 'general')
        task = autocomplete_tasks.get(term)
        if general_search and task is not None:
            # Keep within Discord's response deadline; allow the shared fetch to finish.
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=1.6)
            except asyncio.TimeoutError:
                pass
            fresh = autocomplete_cache.get(term)
            if fresh and time.monotonic() - fresh[0] < 300:
                results = fresh[1]
                from_prefix = False
        for length in (range(len(term) - 1, 1, -1) if from_prefix else ()):'''
    block = replace_once(block, old, new)
    source = source[:start] + block + source[end:]
    start = source.index('async def _search_image(')
    end = source.index('\n@bot.tree.command(', start)
    block = source[start:end]
    block = replace_once(block, '            for post in posts:\n', '''            if rating == 'general':
                # A complete small result set should cycle rather than deadlock at 50.
                if attempt == 0 and len(posts) < params['limit']:
                    eligible = general_candidate_count(posts, wants_video, wants_animation, clean, max_size)
                    history_limit = min(RECENT_POST_LIMIT, max(0, eligible - 1))
                random.shuffle(posts)
            for post in posts:
''')
    block = replace_once(block, '                valid = valid[:3]\n', "                valid = valid[:10] if rating == 'general' else valid[:3]\n")
    # Keep one randomized oversized General candidate, rather than always the last one.
    lines = block.splitlines(keepends=True)
    found = 0
    for i, line in enumerate(lines):
        if line.strip() == 'oversized_video = post':
            indent = line[:len(line) - len(line.lstrip())]
            lines[i] = indent + "if rating != 'general' or oversized_video is None:\n" + '    ' + line
            found += 1
    if found != 3:
        raise ValueError('Unexpected oversized video code; no changes written.')
    block = ''.join(lines)
    source = source[:start] + HELPER + block + source[end:]
    ast.parse(source)
    return source


def main():
    path = Path('bot.py')
    source = path.read_text(encoding='utf-8')
    updated = patch(source)
    if source == updated:
        print('Already installed. No changes made.')
        return
    backup = path.with_name('bot.py.before-autocomplete-fix')
    if not backup.exists():
        backup.write_text(source, encoding='utf-8')
    path.write_text(updated, encoding='utf-8')
    print('Updated bot.py. Syntax checked. Backup:', backup)


if __name__ == '__main__':
    main()
