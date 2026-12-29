"""Réglages modifiables depuis le tableau de bord. Ils remplacent les valeurs de core/config.py et survivent au
redémarrage (table settings, clés « conf:… »)."""
import logging
import re

from core import config
from core.utils import fmt_duration, parse_duration

log = logging.getLogger("moonybot.dash")
# clé : (groupe, libellé, aide, minimum, maximum, type)
DEFS = {
    "SPAM_MAX_MESSAGES": ("Flood", "Messages avant sanction", "Nombre de messages d'affilée", 3, 30, "int"),
    "SPAM_WINDOW": ("Flood", "Durée observée (secondes)", "Ces messages doivent tenir dans ce délai", 3, 60, "int"),
    "DUPLICATE_MAX": ("Flood", "Répétitions avant sanction", "Même message envoyé plusieurs fois", 2, 10, "int"),
    "DUPLICATE_WINDOW": ("Flood", "Durée des répétitions (secondes)", "", 5, 300, "int"),
    "MAX_MENTIONS": ("Contenu", "Mentions par message", "Au-delà, le message est supprimé", 1, 30, "int"),
    "CAPS_MIN_LETTERS": ("Contenu", "Majuscules : lettres minimum", "Les messages plus courts sont ignorés", 5, 200, "int"),
    "CAPS_RATIO": ("Contenu", "Majuscules : part maximum", "0,75 = 75 % du message", 0.3, 1, "float"),
    "AUTO_MUTE_STEPS": ("Sanctions automatiques", "Durées des mutes", "De la 1re à la dernière infraction, "
                        "séparées par des virgules (28 j maximum)", 60, 28 * 86400, "durees"),
    "AUTO_RESET_DAYS": ("Sanctions automatiques", "Remise à zéro (jours)", "Après ce délai sans infraction", 1, 90, "int"),
    "RAID_JOINS": ("Anti-raid", "Arrivées avant déclenchement", "", 3, 50, "int"),
    "RAID_WINDOW": ("Anti-raid", "Durée observée (secondes)", "", 10, 600, "int"),
    "RAID_AUTO_OFF": ("Anti-raid", "Fin automatique (secondes)", "900 = 15 minutes", 60, 86400, "int"),
    "ACCOUNT_MIN_AGE_DAYS": ("Anti-raid", "Âge minimum du compte (jours)", "Pour accepter le règlement", 0, 60, "int"),
    "ACCOUNT_SUSPECT_DAYS": ("Anti-raid", "Compte suspect sous (jours)", "Alerte au staff", 0, 90, "int"),
    "MAX_OPEN_TICKETS": ("Tickets", "Tickets ouverts par personne", "", 1, 10, "int"),
    "XP_MIN": ("Niveaux", "XP minimum par message", "", 0, 500, "int"),
    "XP_MAX": ("Niveaux", "XP maximum par message", "", 0, 500, "int"),
    "XP_COOLDOWN": ("Niveaux", "Délai entre deux gains (secondes)", "", 0, 3600, "int"),
    "XP_VOICE_PER_MIN": ("Niveaux", "XP par minute en vocal", "", 0, 500, "int"),
}
DEFAULTS = {k: getattr(config, k) for k in DEFS}


def show(key):
    v = getattr(config, key)
    if DEFS[key][5] == "durees":
        return ", ".join(fmt_duration(x).replace(" ", "") for x in v)
    return v


def parse(key, raw):
    _g, label, _h, lo, hi, kind = DEFS[key]
    if kind == "durees":
        parts = [p for p in re.split(r"[,;]", str(raw)) if p.strip()]
        values = [parse_duration(p) for p in parts]
        if not 1 <= len(values) <= 8 or any(v is None or not lo <= v <= hi for v in values):
            raise ValueError(f"{label} : écris par exemple 5min, 30min, 2h, 24h.")
        return values
    try:
        v = float(str(raw).replace(",", "."))
        v = int(v) if kind == "int" and v == int(v) else v
    except (ValueError, OverflowError):
        raise ValueError(f"{label} : nombre attendu.")
    if kind == "int" and not isinstance(v, int):
        raise ValueError(f"{label} : nombre entier attendu.")
    if not lo <= v <= hi:                              # refuse aussi « nan »
        raise ValueError(f"{label} : entre {lo} et {hi}.")
    return v


def refresh_rules():
    """Les explications envoyées aux membres citent les réglages : on les met à jour aussi."""
    from cogs import security
    r = security.RULES
    for key, text in {
        "flood": f"{config.SPAM_MAX_MESSAGES} messages ou plus en {config.SPAM_WINDOW} secondes",
        "repetition": f"Le même message envoyé {config.DUPLICATE_MAX} fois en {config.DUPLICATE_WINDOW} secondes",
        "mentions": f"Plus de {config.MAX_MENTIONS} mentions dans un seul message",
    }.items():
        r[key] = (r[key][0], text, r[key][2])


async def load(db):
    for key in DEFS:
        raw = await db.get_setting(f"conf:{key}")
        if raw is not None:
            try:
                setattr(config, key, parse(key, raw))
            except ValueError as exc:
                log.warning("Réglage ignoré : %s", exc)
    refresh_rules()


async def save(db, changes: dict) -> list[str]:
    """Vérifie tout avant d'enregistrer quoi que ce soit. Renvoie la liste des changements."""
    new = {}
    for key, raw in changes.items():
        if key not in DEFS:
            raise ValueError("Réglage inconnu.")
        new[key] = parse(key, raw)
    if new.get("XP_MIN", config.XP_MIN) > new.get("XP_MAX", config.XP_MAX):
        raise ValueError("L'XP minimum doit être inférieure ou égale à l'XP maximum.")
    lines = []
    for key, v in new.items():
        if v == getattr(config, key):
            continue
        before = show(key)
        setattr(config, key, v)
        await db.set_setting(f"conf:{key}", show(key))
        lines.append(f"{DEFS[key][1]} : {before} → {show(key)}")
    refresh_rules()
    return lines
