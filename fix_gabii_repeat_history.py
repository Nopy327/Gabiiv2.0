"""Keep a strict, content-aware history for General-rated Gabii searches."""
import ast
from pathlib import Path

MARKER = '# GABII_STRICT_GENERAL_HISTORY_V2'

HELPER = '''# GABII_STRICT_GENERAL_HISTORY_V2
def general_post_keys(post):
    keys = {('id', str(post['id']))}
    digest = post.get('md5')
    if isinstance(digest, str) and re.fullmatch(r'[0-9a-fA-F]{32}', digest):
        keys.add(('md5', digest.lower()))
    return frozenset(keys)


def general_post_is_recent(key, post):
    keys = general_post_keys(post)
    history = recent_posts_by_search.get(key, ())
    return any(keys & old for old in history) or any(
        (key, item) in pending_posts for item in keys
    )


async def send_unique_general_post(key, post, sender):
    # Claim both the post ID and file fingerprint before any await.
    if post.get('rating') != 'g' or general_post_is_recent(key, post):
        return False
    keys = general_post_keys(post)
    claims = {(key, item) for item in keys}
    pending_posts.update(claims)
    try:
        result = await sender()
        if result is False or result is None:
            print('Gabii General upload not acknowledged; history unchanged', flush=True)
            return False
        history = recent_posts_by_search.setdefault(key, deque(maxlen=RECENT_POST_LIMIT))
        history.append(keys)
        recent_posts_by_search.move_to_end(key)
        while len(recent_posts_by_search) > MAX_SEARCH_HISTORIES:
            recent_posts_by_search.popitem(last=False)
        print(f"Gabii General result recorded: post {post['id']}; history {len(history)}/{RECENT_POST_LIMIT}", flush=True)
        return True
    finally:
        pending_posts.difference_update(claims)


'''


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Unexpected code near {old[:90]!r}; no changes written.')
    return source.replace(old, new, 1)


def patch(source):
    if MARKER in source:
        return source
    source = replace_once(source,
        "def post_is_recent(key, post, history_limit=RECENT_POST_LIMIT):\n    post_id = str(post['id'])",
        HELPER + "def post_is_recent(key, post, history_limit=RECENT_POST_LIMIT):\n    if key[0] == 'general':\n        return general_post_is_recent(key, post)\n    post_id = str(post['id'])")
    source = replace_once(source,
        'async def send_unique_post(key, post, sender, history_limit=RECENT_POST_LIMIT):\n    # Claim before an await, including concurrent invocations of the same search.',
        "async def send_unique_post(key, post, sender, history_limit=RECENT_POST_LIMIT):\n    if key[0] == 'general':\n        return await send_unique_general_post(key, post, sender)\n    # Claim before an await, including concurrent invocations of the same search.")
    source = replace_once(source,
        "            if rating == 'general':\n                # A complete small result set should cycle rather than deadlock at 50.\n                if attempt == 0 and len(posts) < params['limit']:\n                    eligible = general_candidate_count(posts, wants_video, wants_animation, clean, max_size)\n                    history_limit = min(RECENT_POST_LIMIT, max(0, eligible - 1))\n                random.shuffle(posts)",
        "            if rating == 'general':\n                history_limit = RECENT_POST_LIMIT\n                eligible = general_candidate_count(posts, wants_video, wants_animation, clean, max_size)\n                print(f'Gabii General page {attempt + 1}: {len(posts)} posts, {eligible} eligible, history {len(recent_posts_by_search.get(search_key, ()))}', flush=True)\n                random.shuffle(posts)")
    ast.parse(source)
    return source


def main():
    path = Path('bot.py')
    source = path.read_text(encoding='utf-8')
    updated = patch(source)
    if updated == source:
        print('Already installed.')
        return
    backup = path.with_name('bot.py.before-strict-history')
    if not backup.exists():
        backup.write_text(source, encoding='utf-8')
    temp = path.with_name('bot.py.strict-history.tmp')
    temp.write_text(updated, encoding='utf-8')
    temp.replace(path)
    print('Updated bot.py; syntax checked. Backup:', backup)


if __name__ == '__main__':
    main()
