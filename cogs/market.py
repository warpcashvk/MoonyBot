"""Veille des prix du Warp Cash.

Toutes les MARKET_CHECK_MINUTES minutes, MoonyBot lit les shops publics de VikingCraft (et l'HDV) et compare
chaque item vendu ou racheté par le Warp Cash à la concurrence :
  • vente  : alerte si un autre joueur (ou l'HDV) vend le même item moins cher, à l'unité ;
  • rachat : alerte si un autre joueur rachète le même item plus cher.

Un message par item, avec l'icône du bloc (émoji du serveur créé automatiquement pour chaque item de nos shops).
Anti-harcèlement : tant que rien ne change, aucun nouveau message. Une nouvelle alerte (avec ping) ne part que
si un nouveau concurrent passe devant, si le concurrent baisse encore son prix ou si notre prix change.
Quand on redevient le moins cher, le message de l'item passe au vert (sans ping).
"""
import asyncio
import io
import json
import logging
from dataclasses import dataclass

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from PIL import Image

from core import config
from core.utils import channel, now, role, staff_level
from core.visuals import card

log = logging.getLogger("moonybot.market")
HEADERS = {"User-Agent": "MoonyBot (bot Discord de guilde)", "Accept": "application/json"}
STATE_KEY = "market:v2"                          # état par item : concurrent, prix, message
OLD_TITLES = ("📊 Veille des prix", "🚨 Un concurrent", "✅ De nouveau")   # ancien format, remplacé
ICON_URL = "https://minecraft.wiki/w/Special:FilePath/Invicon_{}.png"
ICON_NAMES = {"EXPERIENCE_BOTTLE": "Bottle_o'_Enchanting"}  # noms différents sur le wiki
SMALL_WORDS = {"of", "the", "and", "on", "a", "with"}


@dataclass
class Issue:
    key: str            # « sell:COBBLESTONE » : un item, dans un sens
    kind: str           # "sell" ou "buy"
    name: str           # nom français de l'item (nom de notre shop)
    material: str
    ours: float         # notre meilleur prix à l'unité pour cet item
    rival: str          # joueur concurrent, ou « HDV »
    rival_price: float
    where: str
    count: int          # nombre de nos shops pour cet item

    @property
    def gap(self) -> float:
        return abs(self.ours - self.rival_price) / self.ours * 100 if self.ours else 0


def unit(shop) -> float:
    return float(shop["price"]) / max(1, int(shop.get("stackAmount") or 1))


def fmt(v: float) -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def pct(v: float) -> str:
    return (f"{v:.1f}".replace(".", ",") if v < 10 else f"{v:.0f}") + " %"


def emoji_name(material: str) -> str:
    return ("mc_" + material.lower())[:32]


def is_ours(shop) -> bool:
    return shop.get("ownerName", "").lower() in {o.lower() for o in config.MARKET_OWNERS}


def analyse(shops: list[dict], hdv: list[dict]) -> tuple[list[Issue], int]:
    """Items du Warp Cash battus par la concurrence, et nombre d'items comparés."""
    ours, rivals = {}, {}
    for s in shops:
        if s.get("material") in config.MARKET_VARIANTS:
            continue
        k = (s["type"], s["material"])
        if is_ours(s):
            if s["type"] == "sell" and int(s.get("remainingStock") or 0) <= 0:
                continue                                         # shop vide : ignoré
            ours.setdefault(k, []).append(s)
        elif int(s.get("remainingStock") or 0) > 0:
            rivals.setdefault(k, []).append(s)
    hdv_min = {}
    for h in hdv:
        mat, price = h.get("material"), h.get("minUnitPrice")
        if mat and price is not None and mat not in config.MARKET_VARIANTS:
            hdv_min[mat] = min(float(price), hdv_min.get(mat, float("inf")))

    issues = []
    for (kind, mat), mine in ours.items():
        cands = rivals.get((kind, mat), [])
        if kind == "sell":
            best_ours = min(mine, key=unit)
            me = unit(best_ours)
            rival, price, where = None, None, ""
            if cands:
                b = min(cands, key=unit)
                rival, price, where = b["ownerName"], unit(b), f"x {b['x']} · z {b['z']}"
            if mat in hdv_min and (price is None or hdv_min[mat] < price):
                rival, price, where = "HDV", hdv_min[mat], "Hôtel des ventes"
            beaten = price is not None and price < me
        else:
            best_ours = max(mine, key=unit)
            me = unit(best_ours)
            rival, price, where = None, None, ""
            if cands:
                b = max(cands, key=unit)
                rival, price, where = b["ownerName"], unit(b), f"x {b['x']} · z {b['z']}"
            beaten = price is not None and price > me
        if beaten:
            issues.append(Issue(f"{kind}:{mat}", kind, best_ours.get("name") or mat, mat, me, rival, price, where,
                                len(mine)))
    issues.sort(key=lambda i: (i.kind != "sell", -i.gap))
    return issues, len(ours)


class Market(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.icon_failed: set[str] = set()
        self.last: tuple[list[Issue], int] | None = None
        self.ours: list[dict] = []            # nos shops au dernier contrôle
        self.checked_at = 0
        self.check_loop.change_interval(minutes=config.MARKET_CHECK_MINUTES)
        if config.MARKET_OWNERS:
            self.check_loop.start()
        else:
            log.warning("Veille des prix en pause : MARKET_OWNERS manque dans le .env")

    def cog_unload(self):
        self.check_loop.cancel()
        if self.session:
            asyncio.create_task(self.session.close())

    # -------------------------------------------------------------- réseau
    def _session(self) -> aiohttp.ClientSession:
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=30))
        return self.session

    async def _all(self, path: str, field: str, limit: int) -> list[dict]:
        items, offset = [], 0
        while True:
            async with self._session().get(f"{config.MARKET_API}{path}?limit={limit}&offset={offset}") as r:
                r.raise_for_status()
                page = (await r.json())["data"].get(field) or []
            items += page
            if len(page) < limit or offset > 20000:
                return items
            offset += limit
            await asyncio.sleep(0.6)               # l'API accepte 2 requêtes par seconde

    async def fetch(self) -> tuple[list[dict], list[dict]]:
        shops = await self._all("/module/shop/shops", "shops", 500)
        await asyncio.sleep(0.6)
        hdv = await self._all("/module/hdv/market", "market", 100)
        return shops, hdv

    # -------------------------------------------------------------- émojis des blocs
    async def _icon(self, material: str) -> bytes | None:
        wiki = ICON_NAMES.get(material) or "_".join(
            w.lower() if i and w.lower() in SMALL_WORDS else w.capitalize()
            for i, w in enumerate(material.split("_")))
        async with self._session().get(ICON_URL.format(wiki)) as r:
            if r.status != 200:
                return None
            raw = await r.read()
        img = Image.open(io.BytesIO(raw))
        img.seek(0)                                   # 1re image si l'icône est animée
        img = img.convert("RGBA")
        if img.getbbox():
            img = img.crop(img.getbbox())
        side = max(img.size)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        square = square.resize((128, 128), Image.NEAREST if side <= 64 else Image.LANCZOS)
        out = io.BytesIO()
        square.save(out, "PNG", optimize=True)
        return out.getvalue()

    async def ensure_emojis(self, guild: discord.Guild, materials: set[str]):
        """Crée l'émoji de chaque item de nos shops qui n'en a pas encore."""
        existing = {e.name for e in guild.emojis}
        for mat in sorted(materials):
            name = emoji_name(mat)
            if name in existing or mat in self.icon_failed:
                continue
            static = sum(1 for e in guild.emojis if not e.animated)
            if static >= guild.emoji_limit:
                log.warning("Plus de place pour les émojis (%s/%s)", static, guild.emoji_limit)
                return
            try:
                data = await self._icon(mat)
                if data is None:
                    self.icon_failed.add(mat)
                    log.info("Pas d'icône trouvée pour %s", mat)
                    continue
                await guild.create_custom_emoji(name=name, image=data, reason="Veille des prix : icône d'item")
                existing.add(name)
                log.info("Émoji créé : %s", name)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, discord.HTTPException) as exc:
                self.icon_failed.add(mat)
                log.warning("Émoji impossible pour %s : %s", mat, exc)
            await asyncio.sleep(1.5)

    def emoji(self, guild: discord.Guild, material: str):
        return discord.utils.get(guild.emojis, name=emoji_name(material))

    # -------------------------------------------------------------- messages
    def alert_embed(self, guild, i: Issue) -> discord.Embed:
        em = self.emoji(guild, i.material)
        icon = f"{em} " if em else ""
        if i.kind == "sell":
            who = "L'**hôtel des ventes**" if i.rival == "HDV" else f"**{i.rival}**"
            e = card(f"{i.name} · prix battu", f"{icon}{who} vend moins cher que nous.", config.COLOR_BAD)
            gap = f"−{pct(i.gap)}"
        else:
            e = card(f"{i.name} · rachat battu", f"{icon}**{i.rival}** rachète plus cher que nous.", config.LANTERN)
            gap = f"+{pct(i.gap)}"
        e.add_field(name="Notre prix", value=f"**{fmt(i.ours)}**")
        e.add_field(name="Son prix", value=f"**{fmt(i.rival_price)}**")
        e.add_field(name="Écart", value=f"**{gap}**")
        e.add_field(name="📍 Où", value=i.where)
        if i.count > 1:
            e.add_field(name="🏪 Nos shops", value=f"{i.count} shops")
        if em:
            e.set_thumbnail(url=em.url)
        e.set_footer(text="Prix à l'unité • Veille des prix Warp Cash")
        e.timestamp = discord.utils.utcnow()
        return e

    def solved_embed(self, guild, material: str, name: str, kind: str) -> discord.Embed:
        em = self.emoji(guild, material)
        text = "Plus personne ne vend moins cher que nous." if kind == "sell" else \
            "Plus personne ne rachète plus cher que nous."
        e = card(f"{name} · meilleur prix ✅", f"{em or '✅'} {text}", config.COLOR_OK)
        if em:
            e.set_thumbnail(url=em.url)
        e.set_footer(text="Veille des prix Warp Cash")
        e.timestamp = discord.utils.utcnow()
        return e

    async def _msg(self, ch, mid):
        if not mid:
            return None
        try:
            return await ch.fetch_message(int(mid))
        except discord.HTTPException:
            return None

    async def remove_old_format(self, ch):
        async for m in ch.history(limit=100):
            if m.author.id == self.bot.user.id and m.embeds and (m.embeds[0].title or "").startswith(OLD_TITLES):
                try:
                    await m.delete()
                except discord.HTTPException:
                    pass

    async def publish(self, guild: discord.Guild, issues: list[Issue]):
        ch = channel(guild, config.MARKET_CHANNEL)
        if ch is None:
            return
        raw = await self.bot.db.get_setting(STATE_KEY)
        migrating = raw is None
        state = json.loads(raw) if raw else {}
        if migrating:
            await self.remove_old_format(ch)       # l'ancien gros message est remplacé, sans nouveau ping

        ping = role(guild, "fondateur")
        pinged = migrating                          # les items déjà signalés ne re-pinguent pas
        current = {i.key for i in issues}

        for i in issues:
            prev = state.get(i.key)
            changed = prev is None or prev["rival"] != i.rival or abs(prev["ours"] - i.ours) > 1e-9 or (
                i.rival_price < prev["rival_price"] - 1e-9 if i.kind == "sell"
                else i.rival_price > prev["rival_price"] + 1e-9)
            e = self.alert_embed(guild, i)
            if changed:
                old = await self._msg(ch, prev and prev.get("msg"))
                if old:
                    await old.delete()
                content = ping.mention if ping and not pinged else None
                msg = await ch.send(content=content, embed=e,
                                    allowed_mentions=discord.AllowedMentions(roles=True))
                pinged = True
                await asyncio.sleep(1)
            else:
                msg = await self._msg(ch, prev.get("msg"))
                if msg and abs(prev["rival_price"] - i.rival_price) > 1e-9:
                    await msg.edit(embed=e)          # le concurrent remonte mais nous bat encore : mise à jour discrète
                elif msg is None:
                    msg = await ch.send(embed=e)
            state[i.key] = {"rival": i.rival, "rival_price": i.rival_price, "ours": i.ours, "name": i.name,
                            "msg": msg.id if msg else None}

        for key in [k for k in state if k not in current]:
            prev = state.pop(key)
            kind, mat = key.split(":", 1)
            msg = await self._msg(ch, prev.get("msg"))
            if msg:
                await msg.edit(content=None, embed=self.solved_embed(guild, mat, prev["name"], kind))
        await self.bot.db.set_setting(STATE_KEY, json.dumps(state))

    # -------------------------------------------------------------- boucle
    @tasks.loop(minutes=15)
    async def check_loop(self):
        await self.bot.structure_ready.wait()
        guild = self.bot.guild
        if guild is None:
            return
        try:
            shops, hdv = await self.fetch()
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError) as exc:
            log.warning("Veille des prix : API injoignable (%s)", exc)
            return
        await self.ensure_emojis(guild, {s["material"] for s in shops
                                         if is_ours(s) and s["material"] not in config.MARKET_VARIANTS})
        issues, compared = analyse(shops, hdv)
        self.last = (issues, compared)
        self.ours = [s for s in shops if is_ours(s)]
        self.checked_at = now()
        await self.publish(guild, issues)

    @check_loop.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @check_loop.error
    async def _error(self, exc):
        log.exception("Veille des prix : erreur", exc_info=exc)

    # -------------------------------------------------------------- commande
    @app_commands.command(name="market", description="Voir les items du Warp Cash battus par la concurrence")
    @app_commands.default_permissions(administrator=True)
    async def market(self, interaction: discord.Interaction):
        if staff_level(interaction.user) < config.STAFF_LEVELS["fondateur"]:
            return await interaction.response.send_message("⛔ Réservé aux fondateurs.", ephemeral=True)
        if not config.MARKET_OWNERS:
            return await interaction.response.send_message(
                "⏸️ Veille en pause : ajoute MARKET_OWNERS dans le .env du bot.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            shops, hdv = await self.fetch()
            self.last = analyse(shops, hdv)
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError):
            if self.last is None:
                return await interaction.followup.send("❌ L'API de VikingCraft ne répond pas, réessaie plus tard.",
                                                       ephemeral=True)
        issues, compared = self.last
        g = interaction.guild
        if not issues:
            return await interaction.followup.send(embed=card(
                "✅ Tous nos items sont au meilleur prix", f"{compared} items comparés.", config.COLOR_OK),
                ephemeral=True)
        lines = []
        for i in issues:
            em = self.emoji(g, i.material) or "•"
            sens = "" if i.kind == "sell" else " (rachat)"
            lines.append(f"{em} **{i.name}**{sens} · {fmt(i.ours)} › {i.rival} {fmt(i.rival_price)}")
        e = card("📊 Veille des prix", f"**{len(issues)}** items battus sur **{compared}**.\n\n" + "\n".join(lines),
                 config.COLOR_BAD)
        await interaction.followup.send(embed=e, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Market(bot))
