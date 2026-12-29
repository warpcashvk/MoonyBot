"""Messages créés depuis le tableau de bord : vérification, fabrication, relecture."""
import hashlib
import io
import re
import time
from urllib.parse import urlsplit

import discord
from PIL import Image

from core import config

FILES_DIR = config.DATA_DIR / "dash_fichiers"
BANNERS_DIR = config.BASE_DIR / "assets" / "bannieres"
FILE_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")
BANNER_RE = re.compile(r"^banniere:([a-z_]{1,40})$")
MAX_FILE, MAX_PIXELS, MAX_TOTAL = 8 * 1024 * 1024, 40_000_000, 300 * 1024 * 1024
PING_ROLES = ["🔔 Annonces", "📅 Événements", "🎁 Giveaways", "👤 Membre", "🌍 Visiteur"]
MIME = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


class Invalid(ValueError):
    """Erreur à montrer telle quelle à l'utilisateur."""


def _text(v, limit, label) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        raise Invalid(f"{label} : texte attendu.")
    v = v.replace("\r\n", "\n").strip()
    if len(v) > limit:
        raise Invalid(f"{label} : {len(v)} caractères, maximum {limit}.")
    return v


def _url(v, label) -> str:
    v = _text(v, 1000, label)
    if not v:
        return ""
    try:
        p = urlsplit(v)
        ok = p.scheme in ("http", "https") and bool(p.hostname) and not re.search(r"\s", v)
    except ValueError:
        ok = False
    if not ok:
        raise Invalid(f"{label} : le lien doit commencer par https:// (ou http://).")
    return v


def _list(v, limit, label) -> list:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > limit:
        raise Invalid(f"{label} : {limit} maximum.")
    return v


def _dict(v, label) -> dict:
    if not isinstance(v, dict):
        raise Invalid(f"{label} : format invalide.")
    return v


# ---------------------------------------------------------------- images
def banner_keys() -> list[str]:
    suffix = f"-v{config.LAYOUT_VERSION}.png"
    return sorted(p.name[:-len(suffix)] for p in BANNERS_DIR.glob(f"*{suffix}"))


def banner_path(key: str):
    return BANNERS_DIR / f"{key}-v{config.LAYOUT_VERSION}.png" if key in banner_keys() else None


def save_image(raw: bytes) -> str:
    """Vérifie que c'est une vraie image et la range sous un nom choisi par le bot."""
    if len(raw) > MAX_FILE:
        raise Invalid("Image trop lourde (8 Mo maximum).")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt, size = img.format, img.width * img.height
            if size > MAX_PIXELS:
                raise Invalid("Image trop grande.")
            img.verify()
    except Invalid:
        raise
    except Exception:
        raise Invalid("Ce fichier n'est pas une image lisible.")
    ext = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "WEBP": "webp"}.get(fmt)
    if ext is None:
        raise Invalid("Formats acceptés : PNG, JPG, GIF, WebP.")
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    used = sum(p.stat().st_size for p in FILES_DIR.iterdir() if p.is_file())
    if used + len(raw) > MAX_TOTAL:
        raise Invalid("L'espace réservé aux images est plein.")
    name = f"{hashlib.sha256(raw).hexdigest()[:32]}.{ext}"
    (FILES_DIR / name).write_bytes(raw)
    return name


def clean_images(keep: set[str]):
    """Supprime les images de plus de 30 jours qui ne servent à aucun modèle ni message programmé."""
    if FILES_DIR.exists():
        for p in FILES_DIR.iterdir():
            if p.name not in keep and time.time() - p.stat().st_mtime > 30 * 86400:
                p.unlink(missing_ok=True)


def file_path(ref: str):
    m = BANNER_RE.match(ref)
    if m:
        return banner_path(m.group(1))
    if FILE_RE.match(ref):
        p = FILES_DIR / ref
        return p if p.is_file() else None
    return None


# ---------------------------------------------------------------- vérification
def clean(payload) -> dict:
    """Vérifie un message reçu du site (limites de Discord) et n'en garde que les champs connus."""
    p = _dict(payload, "Message")
    out = {"content": _text(p.get("content"), 2000, "Texte"), "embeds": [], "buttons": [], "files": [],
           "ping": _text(p.get("ping"), 60, "Ping")}
    if out["ping"] and out["ping"] != "everyone" and out["ping"] not in PING_ROLES:
        raise Invalid("Ce rôle ne peut pas être mentionné.")
    total = 0
    for n, e in enumerate(_list(p.get("embeds"), 10, "Cadres"), 1):
        e = _dict(e, f"Cadre {n}")
        c = {"title": _text(e.get("title"), 256, f"Cadre {n}, titre"),
             "url": _url(e.get("url"), f"Cadre {n}, lien du titre"),
             "description": _text(e.get("description"), 4096, f"Cadre {n}, texte"),
             "author": _text(e.get("author"), 256, f"Cadre {n}, auteur"),
             "author_icon": _url(e.get("author_icon"), f"Cadre {n}, icône de l'auteur"),
             "footer": _text(e.get("footer"), 2048, f"Cadre {n}, pied"),
             "image": _url(e.get("image"), f"Cadre {n}, grande image"),
             "thumbnail": _url(e.get("thumbnail"), f"Cadre {n}, vignette"),
             "timestamp": bool(e.get("timestamp")), "fields": []}
        color = e.get("color", config.COLOR)
        if isinstance(color, bool) or not isinstance(color, int) or not 0 <= color <= 0xFFFFFF:
            raise Invalid(f"Cadre {n} : couleur invalide.")
        c["color"] = color
        for k, f in enumerate(_list(e.get("fields"), 25, f"Cadre {n}, champs"), 1):
            f = _dict(f, f"Cadre {n}, champ {k}")
            name = _text(f.get("name"), 256, f"Cadre {n}, champ {k}, titre")
            value = _text(f.get("value"), 1024, f"Cadre {n}, champ {k}, texte")
            if not name or not value:
                raise Invalid(f"Cadre {n}, champ {k} : il faut un titre et un texte.")
            c["fields"].append({"name": name, "value": value, "inline": bool(f.get("inline"))})
        if not any((c["title"], c["description"], c["author"], c["fields"], c["image"], c["thumbnail"], c["footer"])):
            raise Invalid(f"Le cadre {n} est vide.")
        total += sum(len(c[x]) for x in ("title", "description", "author", "footer"))
        total += sum(len(f["name"]) + len(f["value"]) for f in c["fields"])
        out["embeds"].append(c)
    if total > 6000:
        raise Invalid(f"Les cadres contiennent {total} caractères au total, maximum 6000.")
    for n, b in enumerate(_list(p.get("buttons"), 5, "Boutons"), 1):
        b = _dict(b, f"Bouton {n}")
        label, url = _text(b.get("label"), 80, f"Bouton {n}, texte"), _url(b.get("url"), f"Bouton {n}, lien")
        if not label or not url:
            raise Invalid(f"Bouton {n} : il faut un texte et un lien.")
        if len(url) > 512:
            raise Invalid(f"Bouton {n} : lien trop long.")
        out["buttons"].append({"label": label, "url": url})
    for ref in _list(p.get("files"), 4, "Images jointes"):
        if not isinstance(ref, str) or file_path(ref) is None:
            raise Invalid("Une image jointe est introuvable, ajoute-la de nouveau.")
        out["files"].append(ref)
    return out


def is_empty(p: dict) -> bool:
    return not (p["content"] or p["embeds"] or p["files"])


# ---------------------------------------------------------------- fabrication
def build(p: dict, guild: discord.Guild, ping: bool = True, files: bool = True) -> dict:
    """Arguments pour channel.send(). Seul le ping choisi peut notifier : le texte seul ne mentionne personne."""
    content, allowed = p["content"], discord.AllowedMentions.none()
    if ping and p["ping"]:
        if p["ping"] == "everyone":
            mention, allowed = "@everyone", discord.AllowedMentions(everyone=True, users=False, roles=False)
        else:
            r = discord.utils.get(guild.roles, name=p["ping"])
            if r is None:
                raise Invalid("Le rôle à mentionner n'existe plus.")
            mention, allowed = r.mention, discord.AllowedMentions(everyone=False, users=False, roles=[r])
        content = f"{mention}\n{content}".strip()
        if len(content) > 2000:
            raise Invalid("Texte trop long avec la mention (2000 caractères maximum).")
    embeds = []
    for c in p["embeds"]:
        e = discord.Embed(title=c["title"] or None, description=c["description"] or None, url=c["url"] or None,
                          color=c["color"])
        if c["author"]:
            e.set_author(name=c["author"], icon_url=c["author_icon"] or None)
        for f in c["fields"]:
            e.add_field(name=f["name"], value=f["value"], inline=f["inline"])
        if c["image"]:
            e.set_image(url=c["image"])
        if c["thumbnail"]:
            e.set_thumbnail(url=c["thumbnail"])
        if c["footer"]:
            e.set_footer(text=c["footer"])
        if c["timestamp"]:
            e.timestamp = discord.utils.utcnow()
        embeds.append(e)
    kw = {"content": content or None, "embeds": embeds, "allowed_mentions": allowed}
    if p["buttons"]:
        view = discord.ui.View(timeout=None)
        for b in p["buttons"]:
            view.add_item(discord.ui.Button(label=b["label"], url=b["url"], style=discord.ButtonStyle.link))
        kw["view"] = view
    if files and p["files"]:
        paths = [file_path(r) for r in p["files"]]
        if any(x is None for x in paths):
            raise Invalid("Une image jointe n'existe plus.")
        kw["files"] = [discord.File(x, filename=f"image-{n}{x.suffix}") for n, x in enumerate(paths, 1)]
    return kw


# ---------------------------------------------------------------- relecture d'un message déjà publié
def link_only(m: discord.Message) -> bool:
    for row in m.components:
        for item in getattr(row, "children", [row]):
            if not (isinstance(item, discord.Button) and item.style == discord.ButtonStyle.link and item.url):
                return False
    return True


def to_payload(m: discord.Message) -> dict:
    out = {"content": m.content or "", "embeds": [], "buttons": [], "files": [], "ping": ""}
    for e in m.embeds:
        if e.type != "rich":
            continue
        out["embeds"].append({
            "title": e.title or "", "url": e.url or "", "description": e.description or "",
            "color": e.colour.value if e.colour else 0, "author": e.author.name or "",
            "author_icon": e.author.icon_url or "", "footer": e.footer.text or "", "image": e.image.url or "",
            "thumbnail": e.thumbnail.url or "", "timestamp": e.timestamp is not None,
            "fields": [{"name": f.name, "value": f.value, "inline": bool(f.inline)} for f in e.fields]})
    for row in m.components:
        for item in getattr(row, "children", [row]):
            out["buttons"].append({"label": item.label or "Lien", "url": item.url})
    return out
