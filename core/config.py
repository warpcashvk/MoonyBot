"""Configuration de MoonyBot : rôles, salons, accès et réglages.

Les rôles et salons sont retrouvés par leur nom exact sur le serveur.
Si tu renommes un rôle ou un salon dans Discord, mets à jour ce fichier.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
BACKUP_DIR = DATA_DIR / "sauvegardes"
BANNER_DIR = DATA_DIR / "bannieres"
ARCHIVE_DIR = DATA_DIR / "transcripts"
for _d in (DATA_DIR, LOG_DIR, BACKUP_DIR, BANNER_DIR, ARCHIVE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")
TOKEN = os.getenv("DISCORD_TOKEN", "")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))

# ---------------------------------------------------------------- tableau de bord (voir TABLEAU-DE-BORD.txt)
DASH_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
DASH_URL = os.getenv("DASH_URL", "").rstrip("/")                         # ex. http://1.2.3.4:25565
DASH_PORT = int(os.getenv("DASH_PORT") or os.getenv("SERVER_PORT") or 0)  # Pterodactyl fournit SERVER_PORT
DASH_CERT, DASH_KEY = os.getenv("DASH_CERT", ""), os.getenv("DASH_KEY", "")   # facultatif : active HTTPS
DASH_IDLE_MINUTES = 30
DASH_SESSION_HOURS = 8
TIMEZONE = "Europe/Paris"
SERVER_NAME = "Moonasty"

# Changer ce numéro efface les anciens messages du bot (présentations, panneaux)
# dans les salons publics et les republie au prochain démarrage.
LAYOUT_VERSION = 3

# ---------------------------------------------------------------- couleurs
# Palette tirée des logos de Moonasty et de MoonyBot : ciel de nuit, lueur bleu glacier,
# lune dorée et lanternes orange.
NIGHT = 0x0A1337       # ciel de nuit
INDIGO = 0x2A3A87      # nuages
MOON_BLUE = 0x6A82E0   # bleu MoonyBot (couleur principale)
GLACIER = 0xAAC3F5     # lueur des lettres
MOON_GOLD = 0xF2D49B   # pleine lune
LANTERN = 0xF2A33A     # lanternes des maisons
MINT = 0x7FD1AE        # herbe au clair de lune
ROSE = 0xE8606A        # alerte
LAVENDER = 0x8F86E8    # violet nuit
STEEL = 0x6B7594       # bleu-gris

COLOR = MOON_BLUE
COLOR_OK = MINT
COLOR_WARN = MOON_GOLD
COLOR_BAD = ROSE
COLOR_INFO = GLACIER
COLOR_PURPLE = LAVENDER
COLOR_GREY = STEEL

# ---------------------------------------------------------------- rôles
ROLES = {
    "fondateur": "👑 Fondateur",
    "etoile": "⭐",
    "admin": "⚙️ Administrateur",
    "modo": "🔨 Modérateur",
    "support": "🎫 Support",
    "bots": "🤖 Bots",
    "vip": "💎 VIP",
    "booster": "⭐ Booster",
    "membre": "👤 Membre",
    "allie": "🤝 Allié",      # donné à la main : ne voit que discussion-alliance dans LA GUILDE
    "nouveau": "🌍 Visiteur",
}
# anciens noms -> renommés automatiquement
ROLE_RENAMES = {"🆕 Nouveau membre": "🌍 Visiteur"}
# rôles supprimés automatiquement
ROLES_REMOVED = ["⚔️ Alertes guerre", "⚔️ Guerrier"]
STAFF_LEVELS = {"fondateur": 4, "etoile": 4, "admin": 3, "modo": 2, "support": 1}

SELF_ROLES = {
    "notifications": {
        "title": "🔔 Notifications",
        "description": "Choisis les pings que tu veux recevoir. Pas de ping inutile : tu ne reçois que ce que tu coches.",
        "color": MOON_GOLD,
        "roles": [
            ("🔔 Annonces", "🔔", 0x95A5A6, True, "les annonces importantes du serveur"),
            ("🎁 Giveaways", "🎁", 0x95A5A6, True, "chaque nouveau giveaway"),
            ("📅 Événements", "📅", 0x95A5A6, True, "les événements et soirées"),
        ],
    },
    "jeu": {
        "title": "🎮 Ton style de jeu",
        "description": "Montre aux autres ce que tu préfères faire en jeu.",
        "color": MINT,
        "roles": [
            ("⛏️ Farmeur", "⛏️", 0x27AE60, False, "farm, ressources, récoltes"),
            ("💰 Marchand", "💰", 0xF39C12, False, "commerce, shops, échanges"),
            ("🏗️ Bâtisseur", "🏗️", 0x8E44AD, False, "constructions et décoration"),
            ("🧭 Explorateur", "🧭", 0x16A085, False, "exploration et découvertes"),
        ],
    },
    "dispos": {
        "title": "🕐 Tes disponibilités",
        "description": "Quand es-tu connecté en général ? Plusieurs choix possibles.",
        "color": GLACIER,
        "roles": [
            ("🌅 Matin", "🌅", 0x95A5A6, False, "avant midi"),
            ("☀️ Après-midi", "☀️", 0x95A5A6, False, "de midi à 18 h"),
            ("🌙 Soir", "🌙", 0x95A5A6, False, "de 18 h à minuit"),
            ("🦉 Nuit", "🦉", 0x95A5A6, False, "après minuit"),
        ],
    },
}

LEVEL_ROLES = [
    (5, "🪓 Thrall", 0x8D6E63),
    (10, "🛡️ Drengr", 0x607D8B),
    (20, "⚔️ Huscarl", 0x3498DB),
    (35, "🐉 Berserker", 0xE67E22),
    (50, "🏆 Jarl", 0xF1C40F),
]

# ---------------------------------------------------------------- structure
# Accès d'une catégorie :
#   accueil   : comme community, avec en plus les alliés
#   community : visiteurs + membres de la guilde + staff
#   guild     : membres de la guilde + staff
#   staff     : Support, Modérateurs, Administrateurs
#   founders  : Fondateurs uniquement
# Mode d'un salon :
#   rw     : écriture libre        ro      : lecture seule (le staff peut écrire)
#   log    : lecture seule, même pour le staff (le bot écrit)
#   founders : Fondateurs uniquement           staff_high : sans le rôle Support
#   reglement : lecture seule, visible par tous, même sans avoir accepté le règlement (le seul dans ce cas)
#   alliance : comme la catégorie, avec en plus le rôle Allié
# (clé, nom, type, anciens noms, sujet, mode)
LAYOUT = [
    ("accueil", "📜 ACCUEIL", [], "accueil", [
        ("bienvenue", "👋・bienvenue", "text", [], "Commence ici : les 3 étapes pour rejoindre Moonasty", "ro"),
        ("reglement", "📜・règlement", "text", [], "Les règles du serveur. Accepte-les pour accéder à la communauté", "reglement"),
        ("annonces", "📢・annonces", "text", [], "Les annonces officielles du serveur", "ro"),
        ("informations", "📋・informations", "text", [], "Qui sommes-nous, comment fonctionne le serveur", "ro"),
        ("roles", "🎭・rôles", "text", [], "Choisis tes rôles en un clic", "ro"),
        ("faq", "❓・faq", "text", [], "Les réponses aux questions qu'on nous pose souvent", "ro"),
        ("candidature", "📝・candidature", "text", [], "Rejoindre la guilde Moonasty : clique sur Postuler", "ro"),
    ]),
    ("communaute", "💬 COMMUNAUTÉ", [], "community", [
        ("general", "💬・discussion-générale", "text", [], "On parle de tout ici, dans la bonne humeur", "rw"),
        ("presentations", "🙋・présentations", "text", [], "Présente-toi à la communauté", "rw"),
        ("memes", "😂・memes", "text", [], "Memes, blagues et bêtises", "rw"),
        ("gaming", "🎮・gaming", "text", [], "Les autres jeux auxquels tu joues", "rw"),
        ("commandes", "🤖・commandes-bots", "text", [], "Utilise les commandes des bots ici : /niveau, /classement…", "rw"),
    ]),
    ("guilde", "⚔️ LA GUILDE", ["⚔️ VIKINGCRAFT"], "guild", [
        ("annonces_guilde", "📢・annonces-guilde", "text", [], "Les annonces réservées aux membres de la guilde", "ro"),
        ("discussion_guilde", "💬・discussion-guilde", "text", [], "Le QG des membres de Moonasty", "rw"),
        ("discussion_alliance", "🤝・discussion-alliance", "text", [], "Discussion entre la guilde et ses alliés", "alliance"),
        ("strategie", "🧠・stratégie", "text", [], "Objectifs, projets et organisation de la guilde", "rw"),
        ("astuces", "📚・astuces", "text", [], "Guides, conseils et bonnes idées", "rw"),
        ("ressources", "⛏️・ressources", "text", [], "Farm, stocks et besoins en ressources", "rw"),
        ("commerce", "💰・commerce", "text", [], "Achats, ventes et échanges entre membres", "rw"),
        ("warp_cash", "💸・warp-cash", "text", [], "Gestion du Warp Cash : shops, stocks, prix et site. Fondateurs uniquement", "founders"),
        ("vocal_guilde", "⚔️・vocal-guilde", "voice", [], None, "rw"),
    ]),
    ("evenements", "🎉 ÉVÉNEMENTS", [], "community", [
        ("evenements", "📅・événements", "text", [], "Événements, soirées, concours et sondages", "ro"),
        ("giveaways", "🎁・giveaways", "text", [], "Les giveaways en cours : clique sur 🎉 pour participer", "ro"),
    ]),
    ("support", "🎫 SUPPORT", [], "community", [
        ("ticket_panel", "🎫・ouvrir-un-ticket", "text", [], "Ouvre un ticket privé avec le staff", "ro"),
        ("aide", "❓・aide", "text", [], "Une question rapide ? Pose-la ici, la communauté t'aide", "rw"),
        ("contact_staff", "📩・contact-staff", "text", [], "Un message pour le staff (pour une demande privée, ouvre un ticket)", "rw"),
        ("tickets_info", "📌・tickets-informations", "text", [], "Comment fonctionnent les tickets", "ro"),
    ]),
    ("vocal", "🎙️ VOCAL", [], "community", [
        ("vocal_general", "🔊・vocal-général", "voice", [], None, "rw"),
        ("vocal_gaming", "🎮・vocal-gaming", "voice", [], None, "rw"),
        ("detente", "☕・détente", "voice", [], None, "rw"),
        ("afk", "💤・afk", "voice", [], None, "rw"),
        ("create_voice", "➕・créer-un-vocal", "voice", [], None, "rw"),
    ]),
    ("staff", "🛡️ STAFF", [], "staff", [
        ("discussion_staff", "💬・discussion-staff", "text", [], "Discussion entre membres du staff", "rw"),
        ("rapports", "🛡️・rapports-modération", "text", ["⚖️・logs-sanctions"],
         "Suppressions automatiques, mutes, sanctions, alertes et actions du staff", "log"),
        ("arrivees", "👥・arrivées-départs", "text", ["👥・logs-membres"],
         "Arrivées, départs, validations, candidatures, rôles et pseudos", "log"),
        ("historique", "🕓・historique-messages", "text", ["📜・logs-messages"],
         "Messages modifiés et supprimés par les membres", "log"),
        ("archives_tickets", "🗂️・archives-tickets", "text", ["🗂️・logs-tickets"],
         "Tickets ouverts et fermés, avec la copie de chaque conversation", "log"),
        ("candidatures_staff", "📥・candidatures", "text", [], "Candidatures à valider (Modérateurs et plus)", "staff_high"),
        ("signalements", "🚨・signalements", "text", [], "Signalements envoyés par les membres", "rw"),
        ("statistiques", "📊・statistiques", "text", [], "Rapport d'activité chaque jour à minuit", "log"),
        ("notes", "📝・notes-membres", "text", [], "Notes du staff sur les membres (/note)", "staff_high"),
        ("reunions", "🔒・réunions-staff", "text", [], "Comptes rendus des réunions", "staff_high"),
    ]),
    ("fondateurs", "🔒 FONDATEURS", [], "founders", [
        ("fondateurs", "🔒・fondateurs", "text", [], "Réservé aux fondateurs", "rw"),
        ("decisions", "⚖️・décisions", "text", [], "Décisions importantes des fondateurs", "rw"),
        ("vocal_fondateurs", "🔒・vocal-fondateurs", "voice", [], None, "rw"),
    ]),
]
# salons supprimés automatiquement (doublons ou trop génériques)
CHANNELS_REMOVED = [
    "📸・médias", "🎵・musique", "💡・suggestions", "🏆・concours", "📊・sondages",
    "⚔️・guerre", "⚔️・vocal-guerre", "🎵・vocal-musique", "📋・logs-staff",
]
CATEGORIES = {k: name for k, name, *_ in LAYOUT}
CATEGORIES.update({"tickets": "🎟️ TICKETS", "stats": "📊 STATISTIQUES"})
CHANNELS = {key: name for _c, _n, _o, _a, chans in LAYOUT for key, name, *_ in chans}

# ---------------------------------------------------------------- tickets
# clé: (libellé, emoji, description, rôles de staff, couleur)
TICKET_TYPES = {
    "assistance": ("Assistance générale", "🆘", "Besoin d'aide sur le serveur", ["support", "modo", "admin"], MOON_BLUE),
    "signalement": ("Signaler un membre", "🚨", "Un comportement qui pose problème", ["modo", "admin"], ROSE),
    "technique": ("Problème technique", "🛠️", "Bug, bot, salon ou rôle qui ne marche pas", ["support", "modo", "admin"], LANTERN),
    "partenariat": ("Partenariat", "🤝", "Proposer un partenariat", ["admin"], LAVENDER),
    "staff": ("Candidature staff", "📋", "Rejoindre l'équipe du serveur", ["admin"], MOON_GOLD),
    "question": ("Question sur le serveur", "❓", "Tout le reste", ["support", "modo", "admin"], GLACIER),
}
MAX_OPEN_TICKETS = 2

# ---------------------------------------------------------------- sanctions manuelles
WARN_ESCALATION = {3: ("timeout", 3600), 5: ("timeout", 86400), 7: ("kick", None)}

# ---------------------------------------------------------------- modération automatique
# Chaque message supprimé automatiquement = 1 infraction + mute progressif.
AUTO_MUTE_STEPS = [300, 1800, 7200, 86400]   # 5 min, 30 min, 2 h, 24 h
AUTO_RESET_DAYS = 7                           # compteur remis à zéro après 7 jours sans infraction
SPAM_MAX_MESSAGES, SPAM_WINDOW = 6, 8
DUPLICATE_MAX, DUPLICATE_WINDOW = 3, 30
MAX_MENTIONS = 5
CAPS_MIN_LETTERS, CAPS_RATIO = 20, 0.75
INVITE_PATTERNS = ["discord.gg/", "discord.com/invite/", "discordapp.com/invite/", "dsc.gg/"]
DANGEROUS_LINKS = [
    "grabify", "iplogger", "free-nitro", "discord-gift", "discordgift", "dlscord", "discordnitro",
    "steamcommunlty", "steamcommunitty", "bit.ly", "tinyurl.com", "nitro-gift", "2no.co", "blasze",
]
BAD_WORDS_FILE = DATA_DIR / "mots_interdits.txt"
RAID_JOINS, RAID_WINDOW, RAID_AUTO_OFF = 8, 60, 15 * 60
ACCOUNT_MIN_AGE_DAYS = 1
ACCOUNT_SUSPECT_DAYS = 7

# ---------------------------------------------------------------- niveaux
XP_MIN, XP_MAX = 15, 25
XP_COOLDOWN = 60
XP_VOICE_PER_MIN = 10


def xp_for_next(level: int) -> int:
    return 5 * level * level + 50 * level + 100


# ---------------------------------------------------------------- veille des prix (Warp Cash)
MARKET_API = "https://api.vikingcraft.fr/api/v1"
# propriétaires des shops Warp Cash, dans le .env : pseudos exacts séparés par des virgules
MARKET_OWNERS = [p.strip() for p in os.getenv("MARKET_OWNERS", "").split(",") if p.strip()]
MARKET_CHECK_MINUTES = 15
# relevé de l'HDV pour la page « Meilleures ventes » du site (cogs/ventes.py)
VENTES_TOKEN = os.getenv("VENTES_TOKEN", "").strip()
VENTES_DEPOT = "warpcashvk/warpcashvk.github.io"
VENTES_MINUTES = 10                              # l'API oublie une vente après 30 minutes
MARKET_CHANNEL = "warp_cash"
# Items dont plusieurs versions partagent le même matériau (enchantements, effets, têtes…) :
# impossible de savoir si deux shops vendent la même chose, on ne les compare pas.
MARKET_VARIANTS = {"ENCHANTED_BOOK", "POTION", "SPLASH_POTION", "LINGERING_POTION", "TIPPED_ARROW", "PLAYER_HEAD",
                   "FIREWORK_ROCKET", "SUSPICIOUS_STEW", "WRITTEN_BOOK", "MAP", "FILLED_MAP", "SPAWNER",
                   "GOAT_HORN", "OMINOUS_BOTTLE", "TRIAL_KEY"}
