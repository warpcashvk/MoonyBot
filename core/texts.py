"""Messages permanents de chaque salon.

intro(clé, x) renvoie un Panel (core/panels.py) ou None. `x` (Contexte) donne les liens vers les salons et les boutons
fournis par les modules : x.m("clé") mentionne un salon, x.url("clé") l'ouvre, x.controls("clé") place ses boutons.
"""
import discord

from . import config as C
from .panels import Panel, controls, head, line, sep
from .utils import channel, fmt_duration

SITE = "https://warpcashvk.github.io"


class Contexte:
    def __init__(self, bot, guild: discord.Guild):
        self.bot, self.guild = bot, guild

    def m(self, key: str) -> str:
        c = channel(self.guild, key)
        return c.mention if c else f"#{C.CHANNELS.get(key, key)}"

    def url(self, key: str) -> str | None:
        c = channel(self.guild, key)
        return c.jump_url if c else None

    def controls(self, key: str) -> list:
        """Rangées de boutons d'un salon, données par le module concerné (bot.controls)."""
        make = self.bot.controls.get(key)
        return [controls(v) for v in make(self.guild)] if make else []


def _mute_ladder() -> str:
    steps = C.AUTO_MUTE_STEPS          # modifiables depuis le tableau de bord
    out = []
    for i, seconds in enumerate(steps, start=1):
        rank = ("1re" if i == 1 else f"{i}e") + " infraction" + (" et plus" if i == len(steps) else "")
        out.append(f"- {rank} : muet **{fmt_duration(seconds)}**")
    return "\n".join(out) + f"\n-# Le compteur repart à zéro après {C.AUTO_RESET_DAYS} jours sans infraction."


def intro(key: str, x: Contexte) -> Panel | None:
    m, url = x.m, x.url
    help_line = f"-# Une question ? Ouvre un ticket dans {m('ticket_panel')}."

    # ------------------------------------------------------------ ACCUEIL
    if key == "bienvenue":
        return Panel(
            C.MOON_GOLD,
            head("Bienvenue chez Moonasty",
                 "Une guilde VikingCraft, et une communauté ouverte à tous. Tu peux discuter et jouer avec nous "
                 "**sans être dans la guilde**."),
            sep(),
            "## Par où commencer",
            line("Choisis tes rôles", "Tes notifications, ton style de jeu, tes horaires.", "Mes rôles", url("roles")),
            line("Viens discuter", "Le salon général et les vocaux sont ouverts.", "Discussion", url("general")),
            line("Rejoins la guilde", "Un formulaire de 2 minutes, le staff te répond en privé.", "Postuler",
                 url("candidature")),
            sep(),
            "**🌍 Visiteur** : la communauté, les vocaux et le support.\n"
            "**👤 Membre** : tout ça, et l'espace **⚔️ LA GUILDE**.",
            f"-# Les règles sont dans {m('reglement')}. Une question ? Ouvre un ticket dans {m('ticket_panel')}.",
            banner="bienvenue")

    if key == "reglement":
        rules = [
            ("Respect", "Sois courtois avec tout le monde. Pas de moqueries, pas de provocations."),
            ("Insultes et harcèlement", "Interdits, tout comme les propos haineux, racistes, sexistes ou homophobes, "
                                        "et les menaces."),
            ("Spam", "Pas de flood, de messages répétés, de majuscules abusives ni de pavés inutiles."),
            ("Liens", "Pas de liens douteux, raccourcis ou piégés. Les liens dangereux sont supprimés "
                      "automatiquement."),
            ("Publicité", "Pas de pub ni d'invitation vers d'autres serveurs Discord sans accord du staff, y compris "
                          "en message privé."),
            ("Mentions", "Pas de mentions en masse ni de pings inutiles du staff. Pour une demande, ouvre un ticket."),
            ("Contenus", "Rien de choquant, violent, NSFW ou illégal. Chaque chose dans son salon."),
            ("En jeu", "Pas de triche ni d'exploitation de bugs. Le fair-play avant tout."),
        ]
        buttons = x.controls("reglement")
        return Panel(
            C.GLACIER,
            head("Le règlement", "En restant sur le serveur, tu acceptes ces règles. Elles valent partout : salons, "
                                 "vocaux et messages privés entre membres."),
            sep(),
            "\n".join(f"### {i}. {t}\n{d}" for i, (t, d) in enumerate(rules, start=1)),
            sep(True),
            "## Les sanctions",
            "### Modération automatique\nElle supprime les messages interdits et rend muet de plus en plus longtemps.\n"
            + _mute_ladder(),
            "### Sanctions du staff\nAvertissement, puis muet, puis expulsion ou bannissement.\n"
            "- **3** avertissements : muet 1 h\n- **5** avertissements : muet 24 h\n- **7** avertissements : expulsion",
            sep(),
            line("Un problème ?", "Clic droit sur un message, puis **Applications → Signaler ce message**. "
                                  "Ou ouvre un ticket.", "Ouvrir un ticket", url("ticket_panel")),
            *([sep(True), "## Accepter le règlement\nTu deviens **🌍 Visiteur** et les salons de la communauté s'ouvrent.",
               *buttons] if buttons else []),
            banner="reglement")

    if key == "annonces":
        return Panel(
            C.MOON_GOLD,
            head("Annonces", "Les nouvelles importantes du serveur arrivent ici.", "salut"),
            sep(),
            line("Ne rate rien", "Prends le rôle **🔔 Annonces** pour être prévenu.", "Mes rôles", url("roles")))

    if key == "informations":
        return Panel(
            C.MOON_BLUE,
            head("Qui sommes-nous ?", "**Moonasty** est une guilde soudée, avec une communauté ouverte à tous autour. "
                                      "On aime jouer ensemble et s'entraider."),
            sep(),
            "## Les espaces\n"
            "**📜 ACCUEIL**, **💬 COMMUNAUTÉ**, **🎫 SUPPORT** et **🎙️ VOCAL** sont ouverts à tous.\n"
            "**🎉 ÉVÉNEMENTS** s'affiche quand il y en a.\n"
            "**⚔️ LA GUILDE** est réservé aux membres de la guilde.",
            "## Les rôles\n"
            "### L'équipe\n"
            "**👑 Fondateur** dirige la guilde\n**⚙️ Administrateur** gère le serveur\n"
            "**🔨 Modérateur** fait respecter les règles\n**🎫 Support** répond aux tickets\n"
            "### La communauté\n"
            "**👤 Membre** fait partie de la guilde\n**🤝 Allié** vient d'une guilde amie\n"
            "**🌍 Visiteur** fait partie de la communauté\n**💎 VIP** et **⭐ Booster** nous soutiennent",
            sep(),
            "## Les grades de la guilde\n" + " · ".join(n for n, _c in C.GRADES.values())
            + "\n-# Ils suivent ton grade en jeu, grâce au pseudo de ta candidature.",
            line("Les niveaux", "Tu gagnes de l'XP en discutant et en vocal. Tape `/niveau` pour voir où tu en es.",
                 "Commandes", url("commandes")),
            banner="informations")

    if key == "roles":
        groups = list(C.SELF_ROLES.values())
        rows = x.controls("roles")
        body = []
        for spec, row in zip(groups, rows):
            body += [sep(), f"## {spec['title'].split(' ', 1)[1]}\n{spec['description']}\n" + "\n".join(
                f"**{name}** : {desc}" for name, _e, _c, _m, desc in spec["roles"]), row]
        return Panel(C.MINT, head("Personnalise ton profil", "Clique pour **ajouter** un rôle, clique encore pour le "
                                                            "**retirer**."), *body, banner="roles")

    if key == "faq":
        return Panel(
            C.GLACIER,
            head("Questions fréquentes", "Ta réponse est sûrement ici. Sinon, le staff te répond en ticket."),
            sep(),
            "## La guilde",
            line("Comment rejoindre la guilde ?", "Remplis le formulaire. Le staff te répond en message privé.",
                 "Postuler", url("candidature")),
            "### Je ne suis pas dans la guilde, je peux rester ?\n"
            "Bien sûr ! En tant que **🌍 Visiteur**, tu as accès à toute la partie communautaire.\n"
            "### Comment avoir mon grade de la guilde ?\n"
            "Il se met tout seul grâce au pseudo en jeu de ta candidature. Tu étais déjà membre ? Enregistre ton "
            "pseudo avec `/profil`, le staff le valide.",
            sep(),
            "## Le serveur\n"
            "### Où sont les événements et les giveaways ?\n"
            "Leurs salons s'affichent seulement quand il y en a.\n"
            "### Comment monter de niveau ?\n"
            "Discute et passe du temps en vocal. `/niveau` montre ta progression.\n"
            "### Être mentionné quand je passe un niveau\n"
            "C'est désactivé au départ. Tape `/option` pour l'activer ou le couper.",
            sep(),
            "## Un souci\n"
            "### Mon message a été supprimé, pourquoi ?\n"
            "La modération automatique a vu un spam, un lien interdit ou un mot interdit. Tu as reçu le détail en "
            "message privé.",
            line("Comment contacter le staff ?", "Ouvre un ticket : c'est privé, et plus rapide qu'un message privé.",
                 "Ouvrir un ticket", url("ticket_panel")),
            banner="faq")

    if key == "candidature":
        return Panel(
            C.MOON_GOLD,
            head("Rejoins la guilde", "Tu veux faire partie de l'aventure ? Le staff lit chaque candidature avec "
                                      "attention."),
            sep(),
            "## Comment ça se passe\n"
            "1. Clique sur **Postuler** et remplis le formulaire, en 2 minutes\n"
            "2. Le staff étudie ta candidature\n"
            "3. Tu reçois la réponse en message privé, et le rôle **👤 Membre** si c'est oui",
            "## Ce qu'on attend de toi\n"
            "De la **bonne humeur**, du **respect**, un peu d'**activité** et l'envie de **jouer en équipe**.",
            sep(),
            "### Ton pseudo en jeu est obligatoire\n"
            "Écris-le exactement comme sur VikingCraft : le bot le vérifie et te donne ton grade.",
            *x.controls("candidature"),
            "-# Autorise les messages privés du serveur pour recevoir la réponse. Une seule candidature à la fois.",
            banner="candidature")

    # ------------------------------------------------------------ COMMUNAUTÉ
    if key == "general":
        return Panel(C.MOON_BLUE, head("Discussion générale", "Parle de tout, dans la bonne humeur.\n" + help_line,
                                       "salut"))
    if key == "commandes":
        return Panel(
            C.LAVENDER,
            head("Commandes des bots", "Tape-les ici pour laisser les autres salons tranquilles.", "salut"),
            sep(),
            "### Niveaux\n`/niveau` `/classement` `/option`\n"
            "### Profils\n`/profil` `/membre` `/annuaire`\n"
            "### Infos\n`/infos-serveur` `/infos-membre` `/avatar`\n"
            "### Signaler un problème\n`/signaler`, ou clic droit sur un message puis **Applications**",
            "-# `/aide` montre toutes les commandes.")

    # ------------------------------------------------------------ LA GUILDE
    if key == "annonces_guilde":
        return Panel(
            C.MOON_GOLD,
            head("L'espace de la guilde", "Ces salons sont **réservés aux membres de Moonasty**. Les annonces internes "
                                          "arrivent ici."),
            sep(),
            line("Le QG des membres", "Pour s'organiser et discuter entre nous.", "Discussion", url("discussion_guilde")),
            line("Nos alliés", "Le salon commun avec les guildes amies.", "Alliance", url("discussion_alliance")),
            line("Le vocal de la guilde", "Pour jouer ensemble.", "Vocal", url("vocal_guilde")),
            sep(),
            "### Ton grade\nIl suit ton grade en jeu. S'il manque, enregistre ton pseudo avec `/profil` : le staff le "
            "valide.",
            "-# Ce qui se dit dans la guilde reste dans la guilde.",
            banner="guilde")
    if key == "discussion_guilde":
        return Panel(C.MOON_GOLD, head("Le QG de la guilde", "Les discussions entre membres de Moonasty.", "lanterne"))
    if key == "discussion_alliance":
        return Panel(C.MINT, head("L'alliance", "Le salon commun de Moonasty et de ses guildes alliées.", "salut"))
    if key == "warp_cash":
        return Panel(
            C.LANTERN,
            head("Warp Cash", "L'espace des fondateurs pour gérer les fermes, les shops, les stocks, les prix et le "
                              "site."),
            sep(),
            line("Le site", "Ce que voient les joueurs : prix, zones, guide.", "Ouvrir le site", SITE),
            "### La veille des prix\n"
            f"Toutes les {C.MARKET_CHECK_MINUTES} minutes, MoonyBot compare nos shops au reste du serveur et à l'HDV. "
            "Une alerte arrive ici dès qu'un joueur **vend moins cher** ou **rachète plus cher** que nous.",
            "-# `/market` affiche l'état complet à tout moment.",
            banner="warp_cash")

    # ------------------------------------------------------------ ÉVÉNEMENTS
    if key == "evenements":
        return Panel(
            C.PINK,
            head("Événements", "Soirées, concours, sondages et animations : tout est annoncé ici."),
            sep(),
            line("Sois prévenu", "Prends le rôle **📅 Événements**.", "Mes rôles", url("roles")),
            banner="evenements")
    if key == "giveaways":
        return Panel(
            C.PINK,
            head("Giveaways", "Clique sur **🎉 Participer** sous un giveaway pour tenter ta chance.", "fete"),
            sep(),
            line("Sois prévenu", "Prends le rôle **🎁 Giveaways**.", "Mes rôles", url("roles")))

    # ------------------------------------------------------------ SUPPORT
    if key == "ticket_panel":
        return Panel(
            C.MOON_BLUE,
            head("Besoin du staff ?", "Ouvre un ticket : un **salon privé** rien que pour toi et le staff concerné."),
            sep(),
            "## Choisis ta demande\n" + "\n".join(
                f"{emoji} **{label}** · {desc}" for label, emoji, desc, _r, _c in C.TICKET_TYPES.values()),
            *x.controls("ticket_panel"),
            f"-# {C.MAX_OPEN_TICKETS} tickets ouverts au maximum. Tu reçois la copie de la conversation à la fermeture.",
            banner="tickets")
    if key == "tickets_info":
        who = "\n".join(f"{emoji} **{label}** · {', '.join(C.ROLES[k] for k in roles)}"
                        for label, emoji, _d, roles, _c in C.TICKET_TYPES.values())
        return Panel(
            C.MOON_BLUE,
            head("Comment marche un ticket", "Un **salon privé** entre toi et le staff concerné.", "lanterne"),
            sep(),
            "## Le déroulement\n"
            "1. Tu choisis ta demande dans le menu\n"
            "2. Ton salon privé s'ouvre et le staff est prévenu\n"
            "3. Un membre du staff prend ta demande en charge\n"
            "4. À la fermeture, tu reçois la copie de la conversation",
            line("C'est parti", "Explique ta demande dès l'ouverture, tu iras plus vite.", "Ouvrir un ticket",
                 url("ticket_panel")),
            sep(),
            f"## Qui te répond\n{who}")

    # ------------------------------------------------------------ STAFF
    if key == "rapports":
        return Panel(
            C.STEEL,
            head("Rapports de modération", "La sécurité du serveur et la vie des membres. Le bot écrit, le staff lit."),
            sep(),
            "## Les couleurs\n"
            "- **Rouge** : message supprimé automatiquement, et membre rendu muet\n"
            "- **Jaune ou orange** : avertissement ou timeout du staff\n"
            "- **Violet** : expulsion, bannissement, rôles modifiés\n"
            "- **Vert** : arrivée, sanction levée, alerte terminée",
            "## Ce qui arrive ici\nArrivées, départs, règlement accepté, candidatures, rôles et pseudos.\n"
            "-# Les pseudos en jeu à valider aussi : `/grade voir`.",
            sep(),
            "## Mutes automatiques\n" + _mute_ladder(),
            banner="staff")
    if key == "historique":
        return Panel(C.STEEL, head("Historique des messages",
                                   "Les messages **modifiés** et **supprimés** par leurs auteurs, pour vérifier un "
                                   f"signalement.\n-# Les suppressions automatiques sont dans {m('rapports')}."))
    if key == "archives_tickets":
        return Panel(C.STEEL, head("Archives des tickets", "Chaque ticket ouvert et fermé, avec la **copie complète** de "
                                                          "la conversation.\n-# Le fichier s'ouvre dans le navigateur."))
    if key == "candidatures_staff":
        return Panel(C.MOON_GOLD, head("Candidatures", "Les nouvelles candidatures arrivent ici."), sep(),
                     "**✅ Accepter** donne le rôle 👤 Membre.\n"
                     "**❌ Refuser** demande une raison, envoyée au candidat.")
    if key == "signalements":
        return Panel(C.ROSE, head("Signalements", "Les signalements des membres.\nClique sur **🙋 Prendre en charge**, "
                                                  "puis **✅ Classer** une fois traité.", "alerte"))
    if key == "statistiques":
        return Panel(C.STEEL, head("Statistiques", "Tape `/stats` pour voir l'activité du serveur.\n"
                                                  "-# Elle est aussi sur le tableau de bord."))

    # ------------------------------------------------------------ FONDATEURS
    if key == "fondateurs":
        return Panel(C.MOON_GOLD, head("L'espace des fondateurs", "Les discussions privées, et le rapport de chaque mise "
                                                                 "à jour du bot.", "lanterne"), sep(),
                     "### Événements et giveaways\n`/events show` affiche leurs salons, `/events hide` les cache.")
    if key == "decisions":
        return Panel(C.MOON_GOLD, head("Décisions", "Les décisions importantes, pour en garder une trace."))
    return None
