import asyncio
import logging
import os

import discord
from dotenv import load_dotenv

from nexus.bot import NexusBot


def main() -> None:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("Falta DISCORD_TOKEN. Configúralo en el entorno o en .env.")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    intents = discord.Intents.default()
    intents.guilds = True
    intents.members = True
    intents.voice_states = True
    intents.emojis_and_stickers = True
    intents.guild_messages = True
    intents.message_content = True

    async def run() -> None:
        async with NexusBot(intents=intents) as bot:
            await bot.start(token)

    asyncio.run(run())


if __name__ == "__main__":
    main()
