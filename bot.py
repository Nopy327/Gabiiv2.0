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

1. two words like touhou solo


example:

/image touhou chibi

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
            allow_redirects=False
        ) as response:

            if response.status == 403:
                await error(
                    "Danbooru denied access. Check API permissions or hosting restrictions."
                )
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


@bot.tree.command(
    name="image",
    description="Retrieve a random Danbooru image.",
    guild=guild
)
@app_commands.describe(
    query="Example: touhou solo"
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
    query="Example: touhou solo"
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