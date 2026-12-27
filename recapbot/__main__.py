"""Start the bot with: python -m recapbot"""

import asyncio
import os
import sys

import discord
from dotenv import load_dotenv

from .bot import RecapBot
from .db import Database


async def main() -> None:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        sys.exit("No bot token found. Copy .env.example to .env and put your token in it.")

    discord.utils.setup_logging()
    db = await Database.open(os.getenv("DATABASE_PATH") or "recap.db")
    try:
        async with RecapBot(db) as bot:
            await bot.start(token)
    except discord.LoginFailure:
        sys.exit("Discord didn't accept that token. Reset it in the Developer Portal and update .env.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Turn on Message Content Intent on the Bot page of the Developer Portal, then try again.")
    finally:
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
