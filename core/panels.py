"""Messages permanents des salons : bannière, grand titre, sections et boutons, dans un seul cadre.

Ils utilisent les composants « v2 » de Discord (discord.py 2.6 ou plus) : de vrais titres de tailles différentes et un
bouton en face de chaque ligne, ce que les cadres classiques (core.visuals.card) ne savent pas faire.
"""
import discord
from discord import ui

from .visuals import banner_path, mascot


class Panel(ui.LayoutView):
    """Un cadre de couleur. `items` : textes, ou éléments de discord.ui. None est ignoré."""

    def __init__(self, color: int, *items, banner: str | None = None):
        super().__init__(timeout=None)
        box = ui.Container(accent_colour=color)
        path = banner_path(banner) if banner else None
        self.banner = path
        if path:
            box.add_item(ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{path.name}")))
        for it in items:
            if it is not None:
                box.add_item(ui.TextDisplay(it) if isinstance(it, str) else it)
        self.add_item(box)

    def file(self) -> discord.File | None:
        return discord.File(self.banner, filename=self.banner.name) if self.banner else None


def sep(large: bool = False) -> ui.Separator:
    return ui.Separator(spacing=discord.SeparatorSpacing.large if large else discord.SeparatorSpacing.small)


def line(title: str, detail: str, label: str | None = None, url: str | None = None):
    """Un titre moyen et son explication, avec un bouton en face s'il y a un lien."""
    text = f"### {title}\n{detail}"
    if not (label and url):
        return ui.TextDisplay(text)
    return ui.Section(text, accessory=ui.Button(label=label, url=url))


def head(title: str, text: str, pose: str | None = None):
    """En-tête : grand titre et phrase d'accroche, avec MoonyBot à droite quand il n'y a pas de bannière."""
    text = f"# {title}\n{text}"
    return ui.Section(text, accessory=ui.Thumbnail(mascot(pose))) if pose else ui.TextDisplay(text)


def controls(view: ui.View) -> ui.ActionRow:
    """Les boutons ou le menu d'une vue classique, à placer dans un Panel (5 boutons au plus)."""
    items = list(view.children)
    view.clear_items()
    return ui.ActionRow(*items)
