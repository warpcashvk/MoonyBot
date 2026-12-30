"""Relevé des ventes de l'HDV pour la page « Meilleures ventes » du site Warp Cash.

L'API VikingCraft ne garde les ventes que 30 minutes, et GitHub ne lance pas son relevé automatique à l'heure.
Toutes les VENTES_MINUTES minutes, MoonyBot compare donc les ventes de l'API à celles déjà enregistrées. S'il en
manque, il demande à GitHub de lancer le relevé du site (.github/workflows/ventes-hdv.yml). Le bot n'écrit
rien lui-même : son jeton n'a besoin que du droit « Actions », il ne peut pas modifier le site.
"""
import asyncio
import logging

import aiohttp
from discord.ext import commands, tasks

from core import config

log = logging.getLogger("moonybot.ventes")
ERREURS = (aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError, AttributeError)
ENTETES = {"User-Agent": "MoonyBot (bot Discord de guilde)", "Accept": "application/json"}
DONNEES = f"https://raw.githubusercontent.com/{config.VENTES_DEPOT}/donnees/ventes-hdv.json"
RELEVE = f"https://api.github.com/repos/{config.VENTES_DEPOT}/actions/workflows/ventes-hdv.yml/dispatches"


class Ventes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        if config.VENTES_TOKEN:
            self.boucle.start()
        else:
            log.info("Relevé de l'HDV éteint : VENTES_TOKEN n'est pas dans le .env")

    def cog_unload(self):
        self.boucle.cancel()

    async def manquantes(self, http: aiohttp.ClientSession) -> int:
        """Nombre de ventes de l'API que le site n'a pas encore."""
        api: set[str] = set()
        for offset in range(0, 5000, 250):
            async with http.get(f"{config.MARKET_API}/module/hdv/sales?limit=250&offset={offset}") as r:
                r.raise_for_status()
                page = (await r.json())["data"]["sales"]
            api |= {str(v["saleId"]) for v in page}
            if len(page) < 250:
                break
            await asyncio.sleep(0.6)               # l'API accepte 2 requêtes par seconde
        if not api:
            return 0
        async with http.get(DONNEES) as r:
            if r.status == 404:                    # tout premier relevé
                return len(api)
            r.raise_for_status()
            connues = {str(v["id"]) for v in (await r.json(content_type=None))["ventes"]}
        return len(api - connues)

    async def controle(self):
        async with aiohttp.ClientSession(headers=ENTETES, timeout=aiohttp.ClientTimeout(total=30)) as http:
            n = await self.manquantes(http)
            if not n:
                return
            # le jeton n'est envoyé qu'à api.github.com
            entetes = {"Authorization": f"Bearer {config.VENTES_TOKEN}", "Accept": "application/vnd.github+json"}
            async with http.post(RELEVE, json={"ref": "main"}, headers=entetes, allow_redirects=False) as r:
                if r.status in (200, 204):
                    log.info("Relevé de l'HDV lancé, %d vente(s) à ajouter", n)
                elif r.status in (401, 403, 404):
                    log.warning("Relevé de l'HDV refusé par GitHub (%d) : VENTES_TOKEN est expiré, ou n'a pas "
                                "le droit Actions sur %s", r.status, config.VENTES_DEPOT)
                else:
                    log.warning("Relevé de l'HDV : GitHub a répondu %d", r.status)

    @tasks.loop(minutes=config.VENTES_MINUTES)
    async def boucle(self):
        try:
            await self.controle()
        except ERREURS as exc:
            log.warning("Relevé de l'HDV reporté : %s", type(exc).__name__)

    @boucle.before_loop
    async def _attend(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Ventes(bot))
