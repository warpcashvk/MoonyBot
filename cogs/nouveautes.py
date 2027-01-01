"""Rapport des mises à jour dans 🔒・fondateurs : au démarrage, le bot y résume les commits installés depuis la
dernière fois. Le texte vient du message de chaque commit : titre, puis détails."""
import asyncio
import logging
import os
import re

import aiohttp
import discord
from discord.ext import commands

from core import config
from core.utils import channel
from core.visuals import card

log = logging.getLogger("moonybot.nouveautes")
SIGNATURES = re.compile(r"^(Co-Authored-By|Claude-Session|Signed-off-by):.*$", re.I | re.M)


class Nouveautes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def commits(self, depot: str) -> list[dict]:
        """Derniers commits, du plus récent au plus ancien. Avec le jeton s'il marche, sinon comme dépôt public."""
        url = f"https://api.github.com/repos/{depot}/commits"
        params = {"sha": os.getenv("GITHUB_BRANCH") or "main", "per_page": "30"}
        async with aiohttp.ClientSession(headers={"User-Agent": "MoonyBot", "Accept": "application/vnd.github+json"},
                                         timeout=aiohttp.ClientTimeout(total=20)) as http:
            for jeton in dict.fromkeys((os.getenv("GITHUB_TOKEN") or "", "")):
                entetes = {"Authorization": f"Bearer {jeton}"} if jeton else {}
                async with http.get(url, params=params, headers=entetes, allow_redirects=False) as r:
                    if r.status == 200:
                        return await r.json()
                    log.warning("Rapport de mise à jour : GitHub a répondu %d", r.status)
        return []

    async def ensure_panels(self, guild: discord.Guild):
        """Appelé à chaque démarrage, une fois les salons prêts."""
        depot, ch = os.getenv("GITHUB_REPO"), channel(guild, "fondateurs")
        if not depot or ch is None:
            return
        try:
            tous = await self.commits(depot)
            if not tous:
                return
            vu = await self.bot.db.get_setting("maj_commit")
            rang = next((i for i, c in enumerate(tous) if c["sha"] == vu), 5 if vu is None else len(tous))
            for c in reversed(tous[:rang][:10]):
                titre, _, suite = c["commit"]["message"].partition("\n")
                e = card(f"🛠️ {titre}"[:256], SIGNATURES.sub("", suite).strip()[:3500] or None, config.COLOR_INFO)
                e.url = c["html_url"]
                par = "Claude" if "co-authored-by: claude" in suite.lower() else c["commit"]["author"]["name"]
                e.set_footer(text=f"Mise à jour de MoonyBot · par {par} · {c['sha'][:7]}")
                await ch.send(embed=e, silent=True)
                await self.bot.db.set_setting("maj_commit", c["sha"])
        except (aiohttp.ClientError, asyncio.TimeoutError, discord.HTTPException, KeyError, TypeError, ValueError) as exc:
            log.warning("Rapport de mise à jour impossible : %s", type(exc).__name__)


async def setup(bot):
    await bot.add_cog(Nouveautes(bot))
