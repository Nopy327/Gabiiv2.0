import os
import re
import io
import time
import asyncio
import random

import aiohttp
import discord
from discord import app_commands

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])

DANBOORU_USERNAME = os.environ["DANBOORU_USERNAME"]
DANBOORU_API_KEY = os.environ["DANBOORU_API_KEY"]
DANBOORU_USER_ID = os.environ["DANBOORU_USER_ID"]
AUTOCOMPLETE_KEY = os.environ["DANBOORU_AUTOCOMPLETE_KEY"]

API_URL = "https://danbooru.donmai.us/posts.json"
AUTOCOMPLETE_URL = "https://danbooru.donmai.us/autocomplete.json"

autocomplete_cache = {}
api_lock = asyncio.Lock()
last_request = 0.0

HELP_TEXT = """
options:

1. tag1: required
2. tag2: optional
3. use autocomplete to find matching tags


example:

/image tag1:touhou tag2:chibi

i will display a random image from that search


/cleanimage will display the full image without details
"""


class GabiiBot(discord.Client):

    def __init__(self):
        super().__init__(
            intents=discord.Intents.default(),
            allowed_mentions=discord.AllowedMentions.none()
        )

        self.tree = app_commands.CommandTree(self)
        self.session = None

    async def setup_hook(self):

        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30),
            headers={
                "User-Agent": (
                    f"Gabiiv2.0/2.0 (user #{DANBOORU_USER_ID})"
                )
            }
        )

        await self.tree.sync(
            guild=discord.Object(id=GUILD_ID)
        )

    async def on_ready(self):
        print(f"Online: {self.user}", flush=True)

    async def close(self):
        if self.session:
            await self.session.close()

        await super().close()


bot = GabiiBot()
guild = discord.Object(id=GUILD_ID)


async def rate_limit():
    global last_request

    async with api_lock:

        remaining = 1.0 - (
            time.monotonic() - last_request
        )

        if remaining > 0:
            await asyncio.sleep(remaining)

        last_request = time.monotonic()


def valid_tag(tag):
    return (
        bool(re.fullmatch(r"[a-z0-9_()-]+", tag))
        and not tag.startswith("-")
        and tag not in {"or", "and", "not"}
    )


def get_author(post):

    artists = post.get("tag_string_artist", "").split()

    artists = [
        artist.replace("_", " ")
        for artist in artists
        if artist not in {
            "artist_request",
            "unknown_artist",
            "anonymous_artist"
        }
    ]

    if not artists:
        return "Unknown"

    return discord.utils.escape_markdown(
        ", ".join(artists)
    )[:1800]


def log_redirect(response):

    location = response.headers.get("Location")

    if not location:
        print("Danbooru redirect: missing location", flush=True)
        return

    try:
        target = response.url.join(
            response.url.__class__(location)
        )

        print(
            f"Danbooru redirect: {target.host}{target.path}",
            flush=True
        )

    except (ValueError, TypeError):
        print("Invalid redirect destination", flush=True)


async def fetch_suggestions(term):

    await rate_limit()

    async with bot.session.get(
        AUTOCOMPLETE_URL,
        params={
            "search[query]": term,
            "search[type]": "tag_query",
            "limit": 25,
            "version": 1
        },
        auth=aiohttp.BasicAuth(
            DANBOORU_USERNAME,
            AUTOCOMPLETE_KEY
        ),
        timeout=aiohttp.ClientTimeout(total=2),
        allow_redirects=False
    ) as response:

        if 300 <= response.status < 400:
            log_redirect(response)
            return None

        if response.status != 200:
            print(
                f"Autocomplete error: {response.status}",
                flush=True
            )
            return None

        results = await response.json()

        return results if isinstance(results, list) else None


async def tag_autocomplete(
    interaction: discord.Interaction,
    current: str
):

    term = current.lower().strip()

    if len(term) < 2 or not valid_tag(term):
        return []

    cached = autocomplete_cache.get(term)

    if cached and time.monotonic() - cached[0] < 300:

        results = cached[1]

    else:

        try:
            results = await asyncio.wait_for(
                fetch_suggestions(term),
                timeout=2.3
            )

            if results is None:
                return []

            if len(autocomplete_cache) >= 1000:
                autocomplete_cache.clear()

            autocomplete_cache[term] = (
                time.monotonic(),
                results
            )

        except (
            aiohttp.ClientError,
            asyncio.TimeoutError,
            ValueError
        ):
            return []

    choices = []
    seen = set()

    for item in results:

        if not isinstance(item, dict):
            continue

        tag = item.get("value") or item.get("name")

        if not isinstance(tag, str):
            continue

        if not valid_tag(tag):
            continue

        if len(tag) > 100 or tag in seen:
            continue

        seen.add(tag)

        choices.append(
            app_commands.Choice(
                name=tag,
                value=tag
            )
        )

        if len(choices) >= 25:
            break

    return choices


@bot.tree.command(
    name="help",
    description="Display image search instructions.",
    guild=guild
)
async def help_command(interaction: discord.Interaction):

    await interaction.response.send_message(
        f"```\n{HELP_TEXT.strip()}\n```",
        ephemeral=True
    )


async def search_image(
    interaction,
    tag1,
    tag2=None,
    clean=False
):

    tags = [tag1.lower().strip()]

    if tag2:
        tags.append(tag2.lower().strip())

    tags = list(dict.fromkeys(tags))

    async def error(message):

        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True
            )

    if not all(valid_tag(tag) for tag in tags):
        await error("Invalid search tags.")
        return

    await interaction.response.defer(thinking=True)

    params = {
        "tags": f"rating:general {' '.join(tags)} random:5",
        "limit": 5
    }

    auth = aiohttp.BasicAuth(
        DANBOORU_USERNAME,
        DANBOORU_API_KEY
    )

    try:

        await rate_limit()

        async with bot.session.get(
            API_URL,
            params=params,
            auth=auth,
            allow_redirects=False
        ) as response:

            if 300 <= response.status < 400:
                log_redirect(response)
                await error("Danbooru redirected the request.")
                return

            if response.status == 403:
                await error("Danbooru denied access.")
                return

            if response.status == 401:
                await error("Invalid Danbooru credentials.")
                return

            if response.status == 429:
                await error("Rate limit reached. Try again later.")
                return

            if response.status != 200:
                await error(f"Danbooru error: {response.status}")
                return

            posts = await response.json()

        if not isinstance(posts, list):
            await error("Unexpected Danbooru response.")
            return

        valid = []

        max_size = min(
            getattr(
                interaction.guild,
                "filesize_limit",
                10 * 1024 * 1024
            ),
            10 * 1024 * 1024
        )

        for post in posts:

            if post.get("rating") != "g":
                continue

            if post.get("is_deleted") or post.get("is_banned"):
                continue

            if post.get("file_ext") not in {
                "jpg", "jpeg", "png", "gif", "webp"
            }:
                continue

            if clean:

                url = post.get("file_url")

                if (post.get("file_size") or 0) > max_size:
                    continue

            else:

                url = (
                    post.get("large_file_url")
                    or post.get("file_url")
                )

            if not url or not url.startswith("https://"):
                continue

            valid.append((post, url))

        if not valid:
            await error("No matching image found.")
            return

        random.shuffle(valid)

        if clean:

            for post, url in valid:

                try:

                    with io.BytesIO() as buffer:

                        async with bot.session.get(url) as response:

                            if response.status != 200:
                                continue

                            oversized = False

                            async for chunk in response.content.iter_chunked(65536):

                                buffer.write(chunk)

                                if buffer.tell() > max_size:
                                    oversized = True
                                    break

                            if oversized or buffer.tell() == 0:
                                continue

                        buffer.seek(0)

                        filename = f"{post['id']}.{post['file_ext']}"
                        author = get_author(post)

                        await interaction.followup.send(
                            content=f"Author: {author}",
                            file=discord.File(
                                buffer,
                                filename=filename
                            ),
                            allowed_mentions=discord.AllowedMentions.none()
                        )

                        return

                except (
                    aiohttp.ClientError,
                    asyncio.TimeoutError
                ):
                    continue

            await error(
                "No image could be downloaded within the upload limit."
            )

        else:

            post, url = valid[0]

            embed = discord.Embed(
                color=0xB69CFF
            )

            embed.set_image(url=url)

            embed.set_footer(
                text=" · ".join(tags)
            )

            await interaction.followup.send(
                embed=embed
            )

    except (aiohttp.ClientError, asyncio.TimeoutError):
        await error("Could not connect to Danbooru.")

    except discord.HTTPException:
        await error("Discord could not upload the image.")

    except ValueError:
        await error("Invalid response from Danbooru.")


@bot.tree.command(
    name="image",
    description="Retrieve a random Danbooru image.",
    guild=guild
)
@app_commands.describe(
    tag1="First search tag",
    tag2="Second search tag (optional)"
)
@app_commands.autocomplete(
    tag1=tag_autocomplete,
    tag2=tag_autocomplete
)
@app_commands.checks.cooldown(
    1, 5.0,
    key=lambda i: i.user.id
)
async def image(
    interaction: discord.Interaction,
    tag1: str,
    tag2: str | None = None
):

    await search_image(
        interaction,
        tag1,
        tag2,
        clean=False
    )


@bot.tree.command(
    name="cleanimage",
    description="Send the original image with artist credit.",
    guild=guild
)
@app_commands.describe(
    tag1="First search tag",
    tag2="Second search tag (optional)"
)
@app_commands.autocomplete(
    tag1=tag_autocomplete,
    tag2=tag_autocomplete
)
@app_commands.checks.cooldown(
    1, 5.0,
    key=lambda i: i.user.id
)
async def cleanimage(
    interaction: discord.Interaction,
    tag1: str,
    tag2: str | None = None
):

    await search_image(
        interaction,
        tag1,
        tag2,
        clean=True
    )


@bot.tree.error
async def command_error(interaction, error):

    if interaction.type == discord.InteractionType.autocomplete:
        return

    original = getattr(error, "original", error)

    if isinstance(original, discord.HTTPException):
        if original.code in {40060, 10062}:
            return

    if isinstance(error, app_commands.CommandOnCooldown):
        message = f"Wait {error.retry_after:.1f} seconds."

    else:
        print(type(error).__name__, flush=True)
        message = "An unexpected error occurred."

    if interaction.response.is_done():
        await interaction.followup.send(
            message,
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            message,
            ephemeral=True
        )


bot.run(TOKEN)