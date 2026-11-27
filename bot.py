import os
import re
import io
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

API_URL = "https://danbooru.donmai.us/posts.json"

HELP_TEXT = """
options:

1. rating:general / rating:sensitive / rating:questionable
2. two words like touhou solo



example:

/image rating:general touhou chibi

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
        print(f"Online: {self.user}")

    async def close(self):
        if self.session:
            await self.session.close()

        await super().close()


bot = GabiiBot()
guild = discord.Object(id=GUILD_ID)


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


async def search_image(interaction, query, clean=False):

    tags = query.lower().strip().split()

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

    if tags and tags[0] == "rating:general":
        tags.pop(0)

    if any(tag.startswith("rating:") for tag in tags):
        await error("Only rating:general is supported.")
        return

    if not 1 <= len(tags) <= 2:
        await error("Provide one or two tags. Use /help.")
        return

    if not all(
        re.fullmatch(r"[a-z0-9_()-]+", tag)
        and not tag.startswith("-")
        for tag in tags
    ):
        await error("Invalid search tags.")
        return

    await interaction.response.defer(thinking=True)

    params = {
        "tags": f"rating:general {' '.join(tags)}",
        "limit": 30,
        "random": "true"
    }

    auth = aiohttp.BasicAuth(
        DANBOORU_USERNAME,
        DANBOORU_API_KEY
    )

    try:

        async with bot.session.get(
            API_URL,
            params=params,
            auth=auth,
            allow_redirects=True,
            max_redirects=5
        ) as response:

            print(
                f"Danbooru status: {response.status} "
                f"| Host: {response.url.host} "
                f"| Redirects: {len(response.history)}"
            )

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

            if "json" not in response.content_type:
                await error(
                    "Danbooru returned a webpage instead of API data."
                )
                return

            posts = await response.json()

        if not isinstance(posts, list):
            await error("Invalid Danbooru response.")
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

        post, url = random.choice(valid)

        if clean:

            async with bot.session.get(url) as response:

                if response.status != 200:
                    await error("Image download failed.")
                    return

                if not response.content_type.startswith("image/"):
                    await error("Invalid image response.")
                    return

                buffer = io.BytesIO()

                async for chunk in response.content.iter_chunked(65536):

                    buffer.write(chunk)

                    if buffer.tell() > max_size:
                        await error("Image exceeds the upload limit.")
                        return

            buffer.seek(0)

            filename = f"{post['id']}.{post['file_ext']}"

            await interaction.followup.send(
                file=discord.File(
                    buffer,
                    filename=filename
                )
            )

        else:

            artists = post.get("tag_string_artist", "").split()

            artist = ", ".join(
                name.replace("_", " ")
                for name in artists
            ) or "Unknown artist"

            artist = discord.utils.escape_markdown(artist)

            score = post.get("score", 0)

            rating = "General"

            post_url = (
                f"https://danbooru.donmai.us/posts/{post['id']}"
            )

            embed = discord.Embed(
                color=0xB69CFF
            )

            embed.add_field(
                name=artist[:256],
                value=f"Score: {score} · {rating}",
                inline=True
            )

            embed.add_field(
                name="Website",
                value=f"[Danbooru]({post_url})",
                inline=True
            )

            embed.set_image(url=url)

            await interaction.followup.send(
                embed=embed
            )

    except aiohttp.TooManyRedirects:
        await error("Danbooru redirected too many times.")

    except (aiohttp.ClientError, asyncio.TimeoutError):
        await error("Could not connect to Danbooru.")

    except discord.HTTPException:
        await error("Discord could not upload the image.")


@bot.tree.command(
    name="image",
    description="Retrieve a random Danbooru image.",
    guild=guild
)
@app_commands.describe(
    query="Example: rating:general touhou solo"
)
@app_commands.checks.cooldown(
    1, 5.0,
    key=lambda i: i.user.id
)
async def image(
    interaction: discord.Interaction,
    query: str
):
    await search_image(
        interaction,
        query,
        clean=False
    )


@bot.tree.command(
    name="cleanimage",
    description="Send the original image without decoration.",
    guild=guild
)
@app_commands.describe(
    query="Example: rating:general touhou solo"
)
@app_commands.checks.cooldown(
    1, 5.0,
    key=lambda i: i.user.id
)
async def cleanimage(
    interaction: discord.Interaction,
    query: str
):
    await search_image(
        interaction,
        query,
        clean=True
    )


@bot.tree.error
async def command_error(interaction, error):

    if isinstance(error, app_commands.CommandOnCooldown):
        message = f"Wait {error.retry_after:.1f} seconds."

    else:
        print(type(error).__name__)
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