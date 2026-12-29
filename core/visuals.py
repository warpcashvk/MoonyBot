"""Bannières images et helpers de mise en forme des messages.

Les bannières reprennent l'univers des logos de Moonasty et de MoonyBot : ciel de nuit en pixels,
voie lactée, pleine lune dorée, nuages en blocs, mer et falaise aux fenêtres éclairées,
titre en lettres pixel 3D bleu glacier.
"""
import math
import random
from pathlib import Path

import discord
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from . import config

FONTS = Path("C:/Windows/Fonts")
W, H = 1200, 300       # taille finale
P = 5                  # taille d'un « bloc » du décor
PT = 3                 # taille d'un « bloc » des lettres du titre

# clé : (titre, sous-titre, couleur de lueur, couleur du ciel en bas)
BANNERS = {
    "bienvenue": ("BIENVENUE", "Le serveur de la guilde Moonasty", "#aac3f5", "#1d2a6b"),
    "reglement": ("RÈGLEMENT", "Les règles pour que tout le monde passe un bon moment", "#aac3f5", "#202a66"),
    "informations": ("INFORMATIONS", "Tout savoir sur Moonasty", "#aac3f5", "#16305e"),
    "roles": ("TES RÔLES", "Personnalise ton profil en un clic", "#9fe0c4", "#163a5a"),
    "faq": ("FAQ", "Les questions qu'on nous pose souvent", "#f2d49b", "#1f2c5e"),
    "candidature": ("REJOINDRE LA GUILDE", "Postule pour devenir membre de Moonasty", "#f2d49b", "#22305f"),
    "tickets": ("SUPPORT", "Un problème, une question ? Ouvre un ticket", "#aac3f5", "#18325c"),
    "guilde": ("LA GUILDE", "L'espace réservé aux membres de Moonasty", "#f2a33a", "#2a2f5c"),
    "evenements": ("ÉVÉNEMENTS", "Soirées, giveaways et sondages", "#b8b0ff", "#2a2668"),
    "staff": ("ESPACE STAFF", "Modération, rapports et organisation", "#8fa2d8", "#151d40"),
}


def _font(name: str, size: int):
    for candidate in (name, "seguibl.ttf", "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(str(FONTS / candidate), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _rgb(hexa: str):
    hexa = hexa.lstrip("#")
    return tuple(int(hexa[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _scene(key: str, sky_bottom) -> tuple[Image.Image, tuple[int, int, int]]:
    """Décor en basse résolution (1 pixel = 1 bloc). Renvoie l'image et la position de la lune."""
    gw, gh = W // P, H // P
    rnd = random.Random(f"moonasty-{key}")
    img = Image.new("RGB", (gw, gh))
    px = img.load()
    top = (2, 9, 31)
    sea_y = int(gh * 0.80)

    # ciel : dégradé vertical + voie lactée en diagonale
    mx, my, mr = int(gw * 0.74), int(gh * 0.36), 10
    for y in range(gh):
        base = _mix(top, sky_bottom, (y / sea_y) ** 1.4) if y < sea_y else (6, 18, 46)
        for x in range(gw):
            c = base
            if y < sea_y:
                d = abs((y - (gh * 0.95 - x * 0.42))) / 9.0       # distance à la bande
                glow = max(0.0, 1 - d) * (0.55 + 0.45 * rnd.random())
                if glow > 0:
                    c = _mix(c, (120, 112, 190) if rnd.random() < 0.6 else (170, 150, 200), glow * 0.35)
            px[x, y] = c

    # étoiles
    for _ in range(int(gw * gh / 55)):
        x, y = rnd.randrange(gw), rnd.randrange(sea_y - 2)
        b = rnd.random()
        if x < gw * 0.62 and rnd.random() < 0.7:
            continue   # ciel plus calme derrière le texte
        if math.hypot(x - mx, y - my) < mr + 3:
            continue
        col = rnd.choice([(255, 255, 255), (202, 226, 249), (170, 195, 245), (255, 236, 200)])
        px[x, y] = _mix(px[x, y], col, 0.35 + 0.65 * b)
        if b > 0.93 and 1 < x < gw - 2 and 1 < y < sea_y - 2:   # étoile en croix
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                px[x + dx, y + dy] = _mix(px[x + dx, y + dy], col, 0.45)

    # pleine lune en pixels avec cratères
    for y in range(my - mr, my + mr + 1):
        for x in range(mx - mr, mx + mr + 1):
            d = math.hypot(x - mx, y - my)
            if d <= mr + 0.3:
                shade = 1 - 0.25 * (d / mr) ** 2
                c = _mix((236, 210, 168), (255, 250, 230), shade)
                px[x, y] = c
    for _ in range(9):
        cx, cy = mx + rnd.randint(-mr + 3, mr - 3), my + rnd.randint(-mr + 3, mr - 3)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            if math.hypot(cx + dx - mx, cy + dy - my) < mr - 1 and rnd.random() < 0.8:
                px[cx + dx, cy + dy] = _mix(px[cx + dx, cy + dy], (214, 186, 146), 0.6)

    # mer : vaguelettes horizontales + traînée dorée de la lune
    for y in range(sea_y, gh):
        depth = (y - sea_y) / (gh - sea_y)
        for x in range(gw):
            px[x, y] = _mix((16, 38, 82), (5, 14, 36), depth)
        for _ in range(int(gw / 14)):
            x0, ln = rnd.randrange(gw), rnd.randint(2, 4)
            for x in range(x0, min(gw, x0 + ln)):
                px[x, y] = _mix(px[x, y], (70, 100, 160), 0.55)
        spread = 2 + depth * 9
        for _ in range(3):
            x0, ln = int(mx + rnd.uniform(-spread, spread)), rnd.randint(2, 5)
            for x in range(x0 - ln // 2, min(gw, x0 + ln // 2 + 1)):
                px[x, y] = _mix(px[x, y], (255, 222, 165), 0.9 - depth * 0.45)

    # nuages en blocs
    d = ImageDraw.Draw(img)
    for _ in range(3):
        cx, cy = rnd.randint(int(gw * 0.66), gw - 10), rnd.randint(4, int(gh * 0.60))
        if abs(cx - mx) < mr + 8 and abs(cy - my) < mr + 4:
            cx = (cx + mr * 3) % gw
        w0 = rnd.randint(12, 22)
        layers = [(0, w0), (-3, w0 - 6), (-5, w0 - 12)]
        for dy, w in layers:
            if w <= 2:
                continue
            x0 = cx - w // 2 + rnd.randint(-2, 2)
            d.rectangle((x0, cy + dy, x0 + w, cy + dy + 2), fill=(34, 44, 104))
            d.line((x0, cy + dy, x0 + w, cy + dy), fill=(58, 74, 150))

    # falaise et maisonnette aux fenêtres éclairées, en bas à droite
    cliff = [(gw - 32, sea_y - 1), (gw - 26, sea_y - 4), (gw - 20, sea_y - 7), (gw - 13, sea_y - 10)]
    for x0, y0 in cliff:
        d.rectangle((x0, y0, gw, gh), fill=(58, 62, 86))
        d.rectangle((x0, y0, gw, y0 + 1), fill=(70, 128, 62))
        for _ in range(6):
            sx, sy = rnd.randint(x0, gw - 1), rnd.randint(y0 + 1, gh - 1)
            px[sx, sy] = (76, 80, 106)
    hx, hy = gw - 11, sea_y - 16
    d.rectangle((hx, hy + 2, hx + 9, hy + 6), fill=(96, 62, 42))
    d.polygon([(hx - 1, hy + 2), (hx + 4, hy - 2), (hx + 10, hy + 2)], fill=(122, 58, 44))
    for wx in (hx + 2, hx + 6):
        px[wx, hy + 4] = (255, 190, 90)
    return img, (mx, my, mr)


def _pixel_title(title: str, accent) -> Image.Image:
    """Titre en lettres pixel 3D (face bleu glacier, tranche indigo, contour nuit), à la taille finale."""
    gw, gh = W // PT, H // PT
    size = 34
    font = _font("seguibl.ttf", size)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    while probe.textlength(title, font=font) > gw * 0.58 and size > 16:
        size -= 1
        font = _font("seguibl.ttf", size)
    box = probe.textbbox((0, 0), title, font=font)
    tw, th = box[2] - box[0] + 10, box[3] - box[1] + 12
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).text((2 - box[0], 2 - box[1]), title, font=font, fill=255)
    mask = mask.point(lambda v: 255 if v > 120 else 0)

    depth = 4
    side = Image.new("L", (tw, th), 0)
    for i in range(1, depth + 1):
        side = ImageChops.lighter(side, ImageChops.offset(mask, i // 2, i))
    full = ImageChops.lighter(side, mask)
    outline = full.filter(ImageFilter.MaxFilter(3))

    out = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    out.paste((10, 19, 55, 255), (0, 0), outline)
    out.paste((42, 58, 135, 255), (0, 0), side)
    face = Image.new("RGBA", (tw, th))
    fp = face.load()
    rnd = random.Random(title)
    for y in range(th):
        base = _mix((246, 250, 255), (160, 188, 242), y / th)
        for x in range(tw):
            k = rnd.uniform(-0.10, 0.06)
            fp[x, y] = tuple(max(0, min(255, int(v * (1 + k)))) for v in base) + (255,)
    out.paste(face, (0, 0), mask)
    out = out.resize((tw * PT, th * PT), Image.NEAREST)

    pad = 40
    big = Image.new("L", (out.width + 2 * pad, out.height + 2 * pad), 0)
    big.paste(mask.resize(out.size, Image.NEAREST), (pad, pad))
    glow = Image.new("RGBA", big.size, accent + (0,))
    glow.putalpha(big.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.7)))
    layer = glow
    layer.alpha_composite(out, (pad, pad))
    return layer


def make_banner(key: str) -> Path:
    # Bannières déjà dessinées, livrées avec le bot : utilisées en priorité, car les polices Segoe
    # n'existent que sous Windows (sur un VPS Linux, le dessin sortirait avec une police minuscule).
    ready = config.BASE_DIR / "assets" / "bannieres" / f"{key}-v{config.LAYOUT_VERSION}.png"
    if ready.exists():
        return ready
    path = config.BANNER_DIR / f"{key}-v{config.LAYOUT_VERSION}.png"
    if path.exists():
        return path
    title, subtitle, accent, sky = BANNERS[key]
    acc = _rgb(accent)
    scene, (mx, my, mr) = _scene(key, _rgb(sky))
    img = scene.resize((W, H), Image.NEAREST).convert("RGBA")

    # halo doré de la lune
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cx, cy, r = mx * P + P // 2, my * P + P // 2, mr * P
    ImageDraw.Draw(halo).ellipse((cx - r * 1.9, cy - r * 1.9, cx + r * 1.9, cy + r * 1.9), fill=(255, 224, 170, 130))
    hx, hy = (W // P - 11) * P, (int(H // P * 0.80) - 12) * P
    ImageDraw.Draw(halo).ellipse((hx - 10, hy - 40, hx + 60, hy + 30), fill=(242, 163, 58, 70))
    img = Image.alpha_composite(img, halo.filter(ImageFilter.GaussianBlur(30)))
    # voile sombre à gauche pour la lisibilité du texte
    veil = Image.linear_gradient("L").rotate(90, expand=True).resize((W, H)).point(lambda v: int(v * 0.55))
    img = Image.composite(Image.new("RGBA", (W, H), (2, 9, 31, 255)), img, veil)

    d = ImageDraw.Draw(img)
    left = 52
    tag_font = _font("seguisb.ttf", 22)
    d.text((left + 2, 34), "M O O N A S T Y", font=tag_font, fill=acc + (255,))
    tag_w = d.textlength("M O O N A S T Y", font=tag_font)
    d.rectangle((left + 2, 64, left + 2 + int(tag_w * 0.3), 67), fill=acc + (255,))

    t = _pixel_title(title, acc)
    img.alpha_composite(t, (left - 40 - 6, 76 - 40))

    sub_font = _font("seguisb.ttf", 26)
    sy = 76 + t.height - 80 + 12
    d = ImageDraw.Draw(img)
    d.text((left + 2, sy + 2), subtitle, font=sub_font, fill=(2, 9, 31, 200))
    d.text((left, sy), subtitle, font=sub_font, fill=(214, 228, 255, 255))

    img.convert("RGB").save(path, optimize=True)
    return path


def banner_file(key: str) -> tuple[discord.File, discord.Embed]:
    """Renvoie le fichier et un embed qui n'affiche que la bannière."""
    path = make_banner(key)
    name = f"{key}-v{config.LAYOUT_VERSION}.png"
    e = discord.Embed(color=config.COLOR)
    e.set_image(url=f"attachment://{name}")
    return discord.File(path, filename=name), e


# ---------------------------------------------------------------- texte
LINE = "▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬"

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


def card(title: str, description: str = None, color: int = config.COLOR, footer: str = None,
         thumbnail: str = None) -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=color)
    e.set_footer(text=footer or f"{config.SERVER_NAME} • MoonyBot")
    if thumbnail:
        e.set_thumbnail(url=thumbnail)
    return e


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
