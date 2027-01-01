"""Images et mise en forme des messages : bannières, mascotte, cadres.

Les images sont dessinées à l'avance et livrées dans assets/. Le même modèle sert partout : une ligne de contexte en
petit, un grand titre, l'essentiel, puis l'action. La couleur et la pose de MoonyBot disent le sujet.
"""
import re
from pathlib import Path

import discord

from . import config

BANNERS = config.BASE_DIR / "assets" / "bannieres"
MASCOT = "https://raw.githubusercontent.com/warpcashvk/MoonyBot/main/assets/mascotte/{}.png"
POSES = {p.stem for p in (config.BASE_DIR / "assets" / "mascotte").glob("*.png")}
# émojis au début d'un titre : la couleur et la mascotte suffisent
LEADING = re.compile(r"^(?:[^\w\s<`*«(#@&|~>/\\.+-]+\s+)+")


def banner_path(key: str) -> Path | None:
    path = BANNERS / f"{key}-v{config.LAYOUT_VERSION}.png"
    return path if path.exists() else None


def mascot(pose: str) -> str:
    """Adresse de l'image de MoonyBot : avatar, salut, lanterne, cash, alerte, fete ou dodo."""
    return MASCOT.format(pose if pose in POSES else "avatar")


def ansi(*lines: tuple[str, str] | str) -> str:
    """Bloc de code mis en avant. Chaque ligne : (couleur, texte) ou texte brut.

    Les couleurs ANSI de Discord forment une palette fixe et sombre, illisible sur beaucoup de thèmes :
    on n'en utilise plus. Les lignes « couleur » sont en gras, à la couleur de texte normale du thème
    (lisible partout) ; les lignes « gris » restent en texte normal, comme information secondaire.
    """
    out = []
    for line in lines:
        if isinstance(line, str):
            out.append(line)
        else:
            color, text = line
            out.append(text if color == "gris" else f"\u001b[1m{text}\u001b[0m")
    return "```ansi\n" + "\n".join(out) + "\n```"


def card(title: str | None, description: str = None, color: int = config.COLOR, footer: str = None,
         thumbnail: str = None, pose: str = None, over: str = None) -> discord.Embed:
    """Cadre classique. Le titre est écrit en grand dans le texte ; `over` est la petite ligne au-dessus, `pose`
    affiche MoonyBot à droite."""
    e = discord.Embed(color=color)
    title = LEADING.sub("", title) if title else None
    text = "\n".join(x for x in (f"-# {over}" if over else None, f"## {title}" if title else None, description) if x)
    if len(text) <= 4096:
        e.description = text or None
    else:                                   # texte très long : titre classique, qui a sa propre place
        e.title, e.description = title, description
    if footer:
        e.set_footer(text=footer)
    if thumbnail or pose:
        e.set_thumbnail(url=thumbnail or mascot(pose))
    return e


def plain(e: discord.Embed) -> tuple[str, str]:
    """Titre et texte d'un cadre, pour le tableau de bord et les copies de tickets."""
    lines = (e.description or "").split("\n")
    for i, x in enumerate(lines[:2]):
        if not e.title and x.startswith("## "):
            return x[3:], "\n".join(lines[:i] + lines[i + 1:]).removeprefix("-# ")
    return e.title or "", e.description or ""


def log_card(title: str, color: int, user: discord.abc.User | None = None, description: str = None,
             thumbnail: bool = False) -> discord.Embed:
    """Embed de journal : membre en en-tête, identifiant en pied, horodatage."""
    e = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    if user is not None:
        e.set_author(name=f"{user.display_name} · @{user.name}", icon_url=user.display_avatar.url)
        e.set_footer(text=f"ID membre : {user.id}")
        if thumbnail:
            e.set_thumbnail(url=user.display_avatar.url)
    return e


def quote(text: str, limit: int = 900) -> str:
    """Affiche un message dans un bloc lisible, sans casser la mise en forme."""
    text = (text or "*(vide)*").replace("```", "ˋˋˋ")
    if len(text) > limit:
        text = text[:limit] + "…"
    return f"```\n{text}\n```"
