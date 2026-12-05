"""Install strict history and bounded autocomplete for all five rating options.
Run next to bot.py, after the previous strict General history patch.
"""
import ast
from pathlib import Path

MARKER = '# GABII_SAFE_SEARCH_V3'


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Unexpected code near {old[:100]!r}; no changes written.')
    return source.replace(old, new, 1)


def patch(source):
    if MARKER in source:
        return source
    source = replace_once(source,
        '# GABII_STRICT_GENERAL_HISTORY_V2\n',
        '# GABII_STRICT_GENERAL_HISTORY_V2\n' + MARKER + '\nHISTORY_RATINGS = frozenset({"general", "sensitive", "questionable", "explicit", "any"})\n')
    source = replace_once(source,
        "    if post.get('rating') != 'g' or general_post_is_recent(key, post):",
        "    permitted = {'general': {'g'}, 'sensitive': {'s'}, 'questionable': {'q'}, 'explicit': {'e'}, 'any': {'g', 's'}}.get(key[0], set())\n"
        "    if post.get('rating') not in permitted or general_post_is_recent(key, post):")
    source = replace_once(source,
        "def general_post_is_recent(key, post):\n"
        "    keys = general_post_keys(post)\n"
        "    history = recent_posts_by_search.get(key, ())",
        "def general_post_is_recent(key, post, history_limit=RECENT_POST_LIMIT):\n"
        "    keys = general_post_keys(post)\n"
        "    history = recent_posts_by_search.get(key, ())\n"
        "    history = tuple(history)[-history_limit:] if history_limit else ()")
    source = replace_once(source,
        "async def send_unique_general_post(key, post, sender):",
        "async def send_unique_general_post(key, post, sender, history_limit=RECENT_POST_LIMIT):")
    source = replace_once(source,
        "general_post_is_recent(key, post):",
        "general_post_is_recent(key, post, history_limit):")
    source = replace_once(source,
        "    if key[0] == 'general':\n        return general_post_is_recent(key, post)",
        "    if key[0] in HISTORY_RATINGS:\n        return general_post_is_recent(key, post, history_limit)")
    source = replace_once(source,
        "    if key[0] == 'general':\n        return await send_unique_general_post(key, post, sender)",
        "    if key[0] in HISTORY_RATINGS:\n        return await send_unique_general_post(key, post, sender, history_limit)")
    source = source.replace('Gabii General upload not acknowledged', 'Gabii safe-media upload not acknowledged').replace('Gabii General result recorded:', 'Gabii safe-media result recorded:')
    source = replace_once(source,
        "        selected_rating = getattr(interaction.namespace, 'rating', None)\n"
        "        selected_rating = getattr(selected_rating, 'value', selected_rating)\n",
        '')
    source = replace_once(source,
        "command_name in {'ratedimage', 'cleanratedimage'} and selected_rating == 'general'",
        "command_name in {'ratedimage', 'cleanratedimage'}")
    source = replace_once(source,
        'await asyncio.wait_for(asyncio.shield(task), timeout=1.6)',
        'await asyncio.wait_for(asyncio.shield(task), timeout=1.9)')
    source = replace_once(source,
        "    rating_filter = '-rating:e' if rating == 'any' else f'rating:{rating}'",
        "    rating_filter = 'rating:g,s' if rating == 'any' else f'rating:{rating}'")
    source = replace_once(source,
        "            allowed_ratings = NON_EXPLICIT_RATINGS if rating == 'any' else {RATINGS[rating]}",
        "            allowed_ratings = {'g', 's'} if rating == 'any' else {RATINGS[rating]}")
    source = replace_once(source,
        "                history_limit = recent_result_limit(result_count)",
        "                history_limit = min(RECENT_POST_LIMIT, max(0, result_count - 1))")
    source = replace_once(source,
        "            if count_unavailable and attempt == 0 and len(posts) < params['limit']:\n"
        "                history_limit = min(recent_result_limit(len(posts)), len(posts) - 1)",
        "            if attempt == 0 and len(posts) < params['limit']:\n"
        "                history_limit = min(history_limit, max(0, len(posts) - 1))")
    source = replace_once(source,
        "                history_limit = RECENT_POST_LIMIT\n"
        "                eligible = general_candidate_count(posts, wants_video, wants_animation, clean, max_size)",
        "                eligible = general_candidate_count(posts, wants_video, wants_animation, clean, max_size)")
    # Preserve the existing permission checks and request handling while
    # randomizing candidate ordering for every rating.
    source = replace_once(source,
        "                random.shuffle(posts)\n            for post in posts:",
        "                random.shuffle(posts)\n            elif rating in HISTORY_RATINGS:\n                random.shuffle(posts)\n            for post in posts:")
    source = replace_once(source,
        "                valid = valid[:10] if rating == 'general' else valid[:3]",
        "                valid = valid[:10] if rating in HISTORY_RATINGS else valid[:3]")
    if source.count("if rating != 'general' or oversized_video is None:") != 3:
        raise ValueError('Unexpected oversized-video implementation; no changes written.')
    source = source.replace("if rating != 'general' or oversized_video is None:",
                            "if rating not in HISTORY_RATINGS or oversized_video is None:")
    if source.count("name='Any (excluding explicit)'") != 2:
        raise ValueError('Unexpected rating choices; no changes written.')
    source = source.replace("name='Any (excluding explicit)'", "name='Any (General/Sensitive)'")
    source = source.replace('Repeat avoidance adjusts to the number of matching results; searches under three results can repeat.',
                            'All five ratings keep separate histories of up to 50 results; smaller searches cycle when exhausted.')
    ast.parse(source)
    return source


def main():
    path = Path('bot.py')
    source = path.read_text(encoding='utf-8')
    updated = patch(source)
    if updated == source:
        print('Already installed.')
        return
    backup = Path('bot.py.before-safe-search-v3')
    if not backup.exists():
        backup.write_text(source, encoding='utf-8')
    temp = Path('bot.py.safe-search.tmp')
    temp.write_text(updated, encoding='utf-8')
    temp.replace(path)
    print('Updated bot.py. Syntax checked. Backup:', backup)


if __name__ == '__main__':
    main()
