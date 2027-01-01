"""Fonctions communes : rôles, salons, staff, durées, logs."""
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from . import config


def now() -> int:
    return int(time.time())


def today() -> str:
    return datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y-%m-%d")


def role(guild: discord.Guild, key: str) -> discord.Role | None:
    name = config.ROLES.get(key, key)
    return discord.utils.get(guild.roles, name=name)


def channel(guild: discord.Guild, key: str):
    name = config.CHANNELS.get(key, key)
    return discord.utils.get(guild.channels, name=name)


def category(guild: discord.Guild, key: str) -> discord.CategoryChannel | None:
    name = config.CATEGORIES.get(key, key)
    return discord.utils.get(guild.categories, name=name)


def staff_level(member: discord.abc.User) -> int:
    """0 = membre, 1 = Support, 2 = Modérateur, 3 = Administrateur, 4 = Fondateur/propriétaire."""
    if not isinstance(member, discord.Member):
        return 0
    if member.guild.owner_id == member.id:
        return 5
    level = 0
    names = {r.name for r in member.roles}
    for key, lvl in config.STAFF_LEVELS.items():
        if config.ROLES[key] in names:
            level = max(level, lvl)
    if member.guild_permissions.administrator and not member.bot:
        level = max(level, 4)
    return level


def can_sanction(mod: discord.Member, target: discord.Member) -> str | None:
    """Renvoie un message d'erreur si `mod` ne peut pas sanctionner `target`."""
    if target.id == mod.id:
        return "Tu ne peux pas te sanctionner toi-même."
    if target.bot:
        return "Impossible de sanctionner un bot avec cette commande."
    if target.id == target.guild.owner_id:
        return "Impossible de sanctionner le propriétaire du serveur."
    if staff_level(target) >= staff_level(mod) and staff_level(mod) < 5:
        return "Ce membre a un rang de staff égal ou supérieur au tien."
    return None


# ---------------------------------------------------------------- pseudos en jeu (cogs/grades.py)
class Refus(Exception):
    """Pseudo refusé. Le texte s'affiche tel quel à la personne."""


def propre(pseudo: str) -> str:
    return discord.utils.escape_markdown(pseudo)


def brut(texte: str) -> str:
    """Le même texte sans mise en forme Discord, pour le tableau de bord."""
    return re.sub(r"\*\*|`|\\(?=[_*~|>])", "", texte).replace("\n", " ")


def grade_texte(grade: str | None) -> str:
    return f"grade **{grade}**" if grade else "pas vu dans la guilde en jeu, son grade arrivera tout seul"


_UNITS = {"s": 1, "m": 60, "min": 60, "h": 3600, "j": 86400, "d": 86400, "sem": 604800, "w": 604800}


def parse_duration(text: str) -> int | None:
    """'10m', '2h', '1j', '1j12h', '30' (minutes) -> secondes."""
    text = text.strip().lower().replace(" ", "")
    if text.isdigit():
        return int(text) * 60
    total = 0
    for value, unit in re.findall(r"(\d+)(sem|min|s|m|h|j|d|w)", text):
        total += int(value) * _UNITS[unit]
    return total or None


def fmt_duration(seconds: int) -> str:
    parts = []
    for name, size in (("j", 86400), ("h", 3600), ("min", 60), ("s", 1)):
        if seconds >= size:
            n, seconds = divmod(seconds, size)
            parts.append(f"{n} {name}")
    return " ".join(parts) or "0 s"


def embed(title: str = None, description: str = None, color: int = config.COLOR) -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=color)
    return e


async def send_log(guild: discord.Guild, key: str, embed_: discord.Embed = None, **kwargs):
    ch = channel(guild, key)
    if ch is None:
        return None
    if embed_ is not None and embed_.timestamp is None:
        embed_.timestamp = discord.utils.utcnow()
    try:
        return await ch.send(embed=embed_, **kwargs)
    except discord.HTTPException:
        return None


def user_line(user: discord.abc.User) -> str:
    return f"{user.mention} (`{user}` · `{user.id}`)"


async def safe_dm(user: discord.abc.User, **kwargs) -> bool:
    try:
        await user.send(**kwargs)
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False
