"""MoonyBot : bot Discord de la guilde Moonasty.

Lancement :  python bot.py
"""
import asyncio
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

import maj

if __name__ == "__main__":
    maj.run()   # avant les autres imports : ils doivent charger le code à jour
ENV = dict(os.environ)   # avant la lecture du .env, pour que /restart le relise en entier

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.db import Database

COGS = [
    "cogs.structure",
    "cogs.onboarding",
    "cogs.roles",
    "cogs.tickets",
    "cogs.moderation",
    "cogs.security",
    "cogs.logs",
    "cogs.levels",
    "cogs.utility",
    "cogs.annuaire",
    "cogs.grades",
    "cogs.nouveautes",
    "cogs.voice",
    "cogs.market",
    "cogs.ventes",
    "cogs.dashboard",
]

log = logging.getLogger("moonybot")


def setup_logging():
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    file = RotatingFileHandler(config.LOG_DIR / "moonybot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    file.setFormatter(fmt)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file)
    root.addHandler(console)
    logging.getLogger("discord.http").setLevel(logging.WARNING)


class MoonyBot(commands.Bot):
    def __init__(self, presences: bool = False):
        intents = discord.Intents.default()
        intents.presences = presences
        intents.members = True
        intents.message_content = True
        intents.voice_states = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=True, users=True),
            activity=discord.Activity(type=discord.ActivityType.watching, name="la guilde Moonasty 🌙"),
        )
        self.db = Database()
        self.guild_obj = discord.Object(id=config.GUILD_ID)
        self.structure_ready = asyncio.Event()
        self.controls = {}     # salon : fonction(guild) qui donne les vues à placer dans son message (core/texts.py)
        self.restart = False   # mis à True par /restart

    async def setup_hook(self):
        await self.db.connect()
        for cog in COGS:
            await self.load_extension(cog)
            log.info("Module chargé : %s", cog)
        self.tree.on_error = self.on_app_command_error
        self.tree.copy_global_to(guild=self.guild_obj)
        synced = await self.tree.sync(guild=self.guild_obj)
        log.info("%d commandes slash synchronisées", len(synced))

    async def on_ready(self):
        log.info("Connecté en tant que %s (%s)", self.user, self.user.id)

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions) or isinstance(error, app_commands.CheckFailure):
            msg = "⛔ Tu n'as pas la permission d'utiliser cette commande."
        elif isinstance(error, app_commands.CommandOnCooldown):
            msg = f"⏳ Patiente encore {error.retry_after:.0f} s."
        else:
            log.exception("Erreur dans /%s", interaction.command.name if interaction.command else "?", exc_info=error)
            msg = "❗ Une erreur est survenue. Le staff a été prévenu dans les logs."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    async def close(self):
        await self.db.close()
        await super().close()

    @property
    def guild(self) -> discord.Guild | None:
        return self.get_guild(config.GUILD_ID)


async def presences_allowed() -> bool:
    """« Presence Intent » activé dans le portail Discord ? (facultatif : statuts du staff sur le tableau de bord)"""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get("https://discord.com/api/v10/applications/@me",
                             headers={"Authorization": f"Bot {config.TOKEN}"}) as r:
                return r.status == 200 and bool((await r.json()).get("flags", 0) & ((1 << 12) | (1 << 13)))
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return False


def main():
    setup_logging()
    if not config.TOKEN or not config.GUILD_ID:
        log.error("DISCORD_TOKEN ou GUILD_ID manquant dans le fichier .env")
        sys.exit(1)
    bot = MoonyBot(asyncio.run(presences_allowed()))
    try:
        bot.run(config.TOKEN, log_handler=None)
    except discord.PrivilegedIntentsRequired:
        log.error("Active « Server Members Intent » et « Message Content Intent » "
                  "dans le portail développeur Discord (onglet Bot).")
        sys.exit(2)
    if bot.restart:
        log.info("Redémarrage demandé")
        logging.shutdown()
        os.execve(sys.executable, [sys.executable, *sys.argv], ENV)


if __name__ == "__main__":
    main()
