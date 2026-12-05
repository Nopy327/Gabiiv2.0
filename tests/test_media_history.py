import asyncio
import os
import tempfile
import unittest
from pathlib import Path

_history_dir = tempfile.TemporaryDirectory()
os.environ.setdefault('DISCORD_TOKEN', 'test-token')
os.environ.setdefault('GUILD_ID', '1')
os.environ.setdefault('DANBOORU_USERNAME', 'test-user')
os.environ.setdefault('DANBOORU_API_KEY', 'test-key')
os.environ.setdefault('DANBOORU_USER_ID', '1')
os.environ.setdefault('DANBOORU_AUTOCOMPLETE_KEY', 'test-autocomplete-key')
os.environ['GABII_MEDIA_HISTORY_DB_PATH'] = str(
    Path(_history_dir.name) / 'media-history.sqlite3'
)

import bot


class MediaHistoryTests(unittest.TestCase):
    def setUp(self):
        bot.media_history_db.execute('DELETE FROM recent_media')
        bot.media_history_db.commit()
        bot.recent_posts_by_search.clear()
        bot.pending_posts.clear()

    def test_sent_result_stays_seen_after_in_memory_history_is_cleared(self):
        key = bot.media_search_key('questionable', ['nitori', 'animated_gif'])
        post = {'id': 123, 'md5': 'a' * 32, 'rating': 'q'}

        async def send():
            return object()

        self.assertTrue(
            asyncio.run(bot.send_unique_post(key, post, send))
        )
        bot.recent_posts_by_search.clear()
        bot.load_recent_media_history(key)

        self.assertTrue(bot.post_is_recent(key, post))

    def test_different_searches_keep_independent_history(self):
        first = bot.media_search_key('questionable', ['nitori', 'animated_gif'])
        second = bot.media_search_key('questionable', ['nitori'])
        post = {'id': 123, 'md5': 'a' * 32, 'rating': 'q'}
        bot.persist_media_history(first, post)
        bot.load_recent_media_history(first)
        bot.load_recent_media_history(second)

        self.assertTrue(bot.post_is_recent(first, post))
        self.assertFalse(bot.post_is_recent(second, post))

    def test_zero_count_keeps_deduplication_enabled(self):
        self.assertEqual(bot.result_history_limit(0), bot.RECENT_POST_LIMIT)
        self.assertEqual(bot.result_history_limit(1), 1)
        self.assertEqual(bot.eligible_history_limit(1), 1)

    def test_small_animated_search_cycles_after_all_distinct_results(self):
        key = bot.media_search_key('questionable', ['nitori', 'animated_gif'])
        posts = [
            {
                'id': str(post_id),
                'rating': 'q',
                'file_ext': 'gif',
                'file_url': f'https://cdn.donmai.us/{post_id}.gif',
            }
            for post_id in range(10)
        ]
        eligible = bot.media_candidate_count(
            posts, False, True, False, 10 * 1024 * 1024, {'q'},
        )
        history_limit = bot.eligible_history_limit(eligible)
        for post in posts:
            bot.persist_media_history(key, post)
        bot.load_recent_media_history(key)

        self.assertEqual(eligible, 10)
        self.assertEqual(history_limit, 9)
        self.assertFalse(bot.post_is_recent(key, posts[0], history_limit))
        self.assertTrue(bot.post_is_recent(key, posts[1], history_limit))


if __name__ == '__main__':
    unittest.main()
