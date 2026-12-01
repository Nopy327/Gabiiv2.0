"""Install per-search non-explicit result history, preserving the earlier update."""
from pathlib import Path
import subprocess
import tempfile
import sys
import ast


def patch(s):
    if 'RECENT_POST_LIMIT = 50' in s:
        raise ValueError('Per-search history already installed.')
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError('Unexpected bot.py version; nothing written: ' + old[:100])
        s = s.replace(old, new, 1)
    start = s.index('RECENT_VIDEO_LIMIT = 50')
    end = s.index('\n', s.index('        pending_video_ids.discard(post_id)', start))
    s = s[:start] + '''RECENT_POST_LIMIT = 50
MAX_SEARCH_HISTORIES = 1024
recent_posts_by_search = OrderedDict()
pending_posts = set()


def media_search_key(rating, tags):
    return rating, tuple(sorted(set(tags)))


def post_is_recent(key, post):
    post_id = str(post['id'])
    history = recent_posts_by_search.get(key, ())
    return post_id in history or (key, post_id) in pending_posts


async def send_unique_post(key, post, sender):
    # Claim before an await, including concurrent invocations of the same search.
    post_id = str(post['id'])
    if post_is_recent(key, post):
        return False
    claim = (key, post_id)
    pending_posts.add(claim)
    try:
        result = await sender()
        if result is False or result is None:
            return False
        history = recent_posts_by_search.setdefault(key, deque(maxlen=RECENT_POST_LIMIT))
        history.append(post_id)
        recent_posts_by_search.move_to_end(key)
        while len(recent_posts_by_search) > MAX_SEARCH_HISTORIES:
            recent_posts_by_search.popitem(last=False)
        return True
    finally:
        pending_posts.discard(claim)
''' + s[end:]
    replace("    attempts = 8 if enhanced else 3", "    search_key = media_search_key(rating, tags)\n    attempts = 12 if enhanced else 3")
    replace("'limit': 15, 'page': attempt + 1", "'limit': 25, 'page': attempt + 1")
    replace("    enhanced = rating != 'explicit'", "    enhanced = True")
    replace('if enhanced and is_animation and video_is_recent(post):', 'if enhanced and post_is_recent(search_key, post):')
    # Both still-image upload paths and the existing video paths use the same history.
    if s.count("if enhanced and wants_animation and ext == 'gif':") != 2:
        raise ValueError('Unexpected still-image upload branches.')
    s = s.replace("if enhanced and wants_animation and ext == 'gif':", 'if enhanced:')
    if s.count('send_unique_video(') != 4:
        raise ValueError('Unexpected video upload branches.')
    s = s.replace('send_unique_video(', 'send_unique_post(search_key, ')
    s = s.replace('had_recent_video', 'had_recent_post')
    replace('No unseen suitable video found. Recent videos become eligible after 50 other video results.', 'No unseen suitable result found for this search. Recent results become eligible after 50 other results from the same search.')
    replace('Recent non-explicit videos avoid repeats; compression when possible.', 'Non-explicit searches avoid their last 50 results; compression when possible.')
    ast.parse(s)
    compile(s, 'bot.py', 'exec')
    return s


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else 'bot.py')
    original = path.read_bytes()
    s = original.decode('utf-8')
    if 'RECENT_VIDEO_LIMIT = 50' not in s and 'RECENT_POST_LIMIT = 50' not in s:
        with tempfile.TemporaryDirectory() as d:
            temp = Path(d) / 'bot.py'
            temp.write_bytes(original)
            subprocess.run([sys.executable, str(Path(__file__).with_name('previous_update.py')), str(temp)], check=True)
            s = temp.read_text(encoding='utf-8')
    updated = patch(s)
    backup = path.with_suffix(path.suffix + '.before-per-search-update')
    if backup.exists():
        raise SystemExit(f'Backup already exists: {backup}; nothing was written.')
    backup.write_bytes(original)
    path.write_text(updated, encoding='utf-8')
    print(f'Updated {path}. Backup: {backup}. Python syntax validated.')


if __name__ == '__main__':
    main()
