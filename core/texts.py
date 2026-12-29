"""Messages de présentation de chaque salon.

intro(clé, m, r) renvoie (bannière ou None, [embeds]) ou None.
m("clé") donne la mention d'un salon, r("clé") celle d'un rôle.
"""
from . import config
from .visuals import LINE, ansi, card

C = config


def _mute_ladder():
    labels = ["5 min", "30 min", "2 h", "24 h"]
    return ansi(
        ("gris", "Infraction    Sanction automatique"),
        ("jaune", "1re           mute 5 min"),
        ("jaune", "2e            mute 30 min"),
        ("rouge", "3e            mute 2 h"),
        ("rouge", "4e et plus    mute 24 h"),
        ("cyan", f"Remise à zéro après {C.AUTO_RESET_DAYS} jours sans infraction"),
    ) if labels else ""


def intro(key, m, r):
    # ------------------------------------------------------------ ACCUEIL
    if key == "bienvenue":
        e = card("🌙 Bienvenue sur Moonasty !",
                 "Ici, c'est le serveur de la **guilde Moonasty**, mais aussi une **communauté ouverte** : "
                 "tu peux venir discuter, jouer et participer aux événements sans être dans la guilde.\n" + LINE,
                 C.COLOR)
        e.add_field(name="🧭 Par où commencer ?", inline=False, value=ansi(
            ("jaune", "ÉTAPE 1 › Lis le règlement et clique sur « J'accepte »"),
            ("bleu", "ÉTAPE 2 › Profite de la communauté : discussions, vocaux, events"),
            ("cyan", "ÉTAPE 3 › Tu veux rejoindre la guilde ? Postule !")))
        e.add_field(name="📜 Règlement", value=m("reglement"), inline=True)
        e.add_field(name="🎭 Tes rôles", value=m("roles"), inline=True)
        e.add_field(name="📝 Postuler", value=m("candidature"), inline=True)
        e.add_field(name="🌍 Visiteur", inline=True,
                    value="Accès à la **communauté**, aux **vocaux**, aux **événements** et au **support**.")
        e.add_field(name="👤 Membre de la guilde", inline=True,
                    value="Tout ça **+ l'espace ⚔️ LA GUILDE** réservé aux membres acceptés.")
        e.add_field(name="❓ Besoin d'aide ?", value=f"Ouvre un ticket dans {m('ticket_panel')}.", inline=False)
        return "bienvenue", [e]

    if key == "reglement":
        e = card("📜 Le règlement de Moonasty",
                 "En restant sur le serveur, tu acceptes ces règles. Elles s'appliquent partout : salons, vocaux, "
                 "messages privés entre membres.\n" + LINE, C.LAVENDER)
        rules = [
            ("🤝 1 · Respect", "Sois courtois avec tout le monde. Pas de moqueries, pas de provocations."),
            ("🚫 2 · Insultes et harcèlement", "Interdits, tout comme les propos haineux, racistes, sexistes ou "
                                              "homophobes, et les menaces."),
            ("💬 3 · Spam", "Pas de flood, de messages répétés, de majuscules abusives ni de pavés inutiles."),
            ("🔗 4 · Liens", "Pas de liens douteux, raccourcis ou piégés. Les liens dangereux sont supprimés "
                            "automatiquement."),
            ("📣 5 · Publicité", "Pas de pub ni d'invitation vers d'autres serveurs Discord sans accord du staff, "
                                "y compris en message privé."),
            ("🔔 6 · Mentions", "Pas de mentions en masse ni de pings inutiles du staff. Pour une demande, "
                               "ouvre un ticket."),
            ("🖼️ 7 · Contenus", "Rien de choquant, violent, NSFW ou illégal. Chaque chose dans son salon."),
            ("🎮 8 · En jeu", "Pas de triche ni d'exploitation de bugs. Le fair-play avant tout."),
        ]
        for name, value in rules:
            e.add_field(name=name, value=value, inline=False)
        s = card("⚖️ Les sanctions", "La **modération automatique** supprime les messages qui ne respectent pas "
                                    "le règlement et applique un mute progressif :", C.COLOR_BAD)
        s.add_field(name="🤖 Modération automatique", value=_mute_ladder(), inline=False)
        s.add_field(name="👮 Sanctions du staff", inline=False,
                    value="Avertissement → timeout → expulsion → bannissement temporaire ou définitif.\n"
                          "**3** avertissements = 1 h de mute · **5** = 24 h · **7** = expulsion.")
        s.add_field(name="🚨 Un problème ?", inline=False,
                    value=f"Fais un clic droit sur un message → **Applications → Signaler ce message**, "
                          f"ou ouvre un ticket dans {m('ticket_panel')}.")
        return "reglement", [e, s]

    if key == "annonces":
        e = card("📢 Annonces officielles",
                 f"Les nouvelles importantes du serveur arrivent ici.\n\n🔔 Pour être prévenu, prends le rôle "
                 f"**🔔 Annonces** dans {m('roles')}.", C.COLOR_INFO)
        return None, [e]

    if key == "informations":
        e = card("🌙 Qui sommes-nous ?",
                 "**Moonasty** est une guilde soudée qui accueille aussi une communauté ouverte à tous. "
                 "On aime jouer ensemble, s'entraider et organiser des événements.\n" + LINE, C.GLACIER)
        e.add_field(name="🗺️ Les espaces du serveur", inline=False, value=ansi(
            ("blanc", "📜 ACCUEIL       › tout le monde"),
            ("bleu", "💬 COMMUNAUTÉ    › visiteurs et membres"),
            ("bleu", "🎉 ÉVÉNEMENTS    › visiteurs et membres"),
            ("bleu", "🎫 SUPPORT       › visiteurs et membres"),
            ("bleu", "🎙️ VOCAL         › visiteurs et membres"),
            ("jaune", "⚔️ LA GUILDE     › membres de la guilde"),
            ("gris", "🛡️ STAFF         › équipe du serveur")))
        e.add_field(name="👥 Les rôles", inline=False, value=ansi(
            ("jaune", "👑 Fondateur        › dirige la guilde"),
            ("jaune", "⚙️ Administrateur   › gère le serveur"),
            ("cyan", "🔨 Modérateur       › fait respecter les règles"),
            ("cyan", "🎫 Support          › répond aux tickets"),
            ("bleu", "💎 VIP · ⭐ Booster  › nos soutiens"),
            ("bleu", "👤 Membre           › membre de la guilde"),
            ("blanc", "🌍 Visiteur         › membre de la communauté")))
        e.add_field(name="📈 Les rangs d'activité", inline=False,
                    value="Gagne de l'XP en discutant et en vocal, puis débloque des rangs :\n" +
                          " · ".join(f"**{n}** (niv. {lvl})" for lvl, n, _ in C.LEVEL_ROLES) +
                          f"\nTon niveau : `/niveau` dans {m('commandes')}")
        return "informations", [e]

    if key == "roles":
        e = card("🎭 Personnalise ton profil",
                 "Clique sur les boutons ci-dessous pour **ajouter** un rôle. Clique à nouveau pour le **retirer**.\n"
                 "Les rôles sont visibles sur ton profil et servent à recevoir les bons pings.", C.MINT)
        return "roles", [e]

    if key == "faq":
        e = card("❓ Questions fréquentes", None, C.MOON_GOLD)
        qa = [
            ("Je ne vois presque aucun salon, c'est normal ?",
             f"Oui ! Accepte d'abord le règlement dans {m('reglement')} pour débloquer la communauté."),
            ("Comment rejoindre la guilde ?",
             f"Clique sur **Postuler** dans {m('candidature')}. Le staff te répond en message privé."),
            ("Je ne suis pas dans la guilde, je peux rester ?",
             "Bien sûr ! En tant que **🌍 Visiteur**, tu as accès à toute la partie communautaire."),
            ("Mon message a été supprimé, pourquoi ?",
             "La modération automatique a détecté un spam, un lien interdit ou un mot interdit. "
             "Tu as reçu le détail en message privé."),
            ("Comment contacter le staff ?",
             f"Ouvre un ticket dans {m('ticket_panel')} : c'est privé et plus rapide qu'un message privé."),
            ("Comment monter de niveau ?",
             "Discute et passe du temps en vocal avec d'autres membres. Tape `/niveau` pour voir ta progression."),
        ]
        for q, a in qa:
            e.add_field(name=f"🔹 {q}", value=a, inline=False)
        return "faq", [e]

    if key == "candidature":
        e = card("📝 Rejoindre la guilde Moonasty",
                 "Tu veux faire partie de l'aventure ? Remplis le formulaire, le staff étudie chaque candidature "
                 "avec attention.\n" + LINE, C.LANTERN)
        e.add_field(name="🧭 Comment ça se passe", inline=False, value=ansi(
            ("jaune", "1 › Accepte le règlement (rôle 🌍 Visiteur)"),
            ("bleu", "2 › Clique sur « Postuler » et remplis le formulaire"),
            ("bleu", "3 › Le staff étudie ta candidature"),
            ("cyan", "4 › Réponse en message privé + rôle 👤 Membre")))
        e.add_field(name="✅ Ce qu'on attend", inline=False,
                    value="• De la **bonne humeur** et du **respect**\n• Un minimum d'**activité**\n"
                          "• L'envie de **jouer en équipe**")
        e.add_field(name="💡 Astuce", inline=False,
                    value="Autorise les messages privés du serveur pour recevoir la réponse.")
        return "candidature", [e]

    # ------------------------------------------------------------ COMMUNAUTÉ
    if key == "general":
        return None, [card("💬 Discussion générale",
                           "Le salon principal de la communauté. Parle de tout, dans la bonne humeur 😄\n"
                           f"Pour une question précise, utilise plutôt {m('aide')}.", C.COLOR)]
    if key == "presentations":
        e = card("🙋 Présente-toi !", "Dis-nous qui tu es ! Tu peux reprendre ce modèle :", C.LANTERN)
        e.add_field(name="📋 Modèle", inline=False, value="```\nPseudo :\nÂge (facultatif) :\n"
                                                         "Jeux préférés :\nComment tu nous as connus :\n"
                                                         "Un mot sur toi :\n```")
        return None, [e]
    if key == "memes":
        return None, [card("😂 Memes", "Memes, blagues et images drôles. Garde ça respectueux et sans NSFW.",
                           C.MOON_GOLD)]
    if key == "gaming":
        return None, [card("🎮 Gaming", "Parle des autres jeux auxquels tu joues, trouve des coéquipiers et "
                                       "partage tes meilleurs moments.", C.LAVENDER)]
    if key == "commandes":
        e = card("🤖 Commandes des bots", "Utilise les commandes ici pour ne pas encombrer les autres salons.",
                 C.COLOR_INFO)
        e.add_field(name="📈 Niveaux", value="`/niveau` · `/classement`", inline=True)
        e.add_field(name="📇 Profils", value="`/profil` · `/membre` · `/annuaire`", inline=True)
        e.add_field(name="ℹ️ Infos", value="`/infos-serveur` · `/infos-membre` · `/avatar`", inline=True)
        e.add_field(name="🚨 Signaler", value="`/signaler` ou clic droit → Applications", inline=True)
        e.add_field(name="📖 Tout voir", value="`/aide`", inline=True)
        return None, [e]

    # ------------------------------------------------------------ LA GUILDE
    if key == "annonces_guilde":
        e = card("⚔️ Bienvenue dans l'espace de la guilde",
                 "Ces salons sont **réservés aux membres de Moonasty**. Les annonces internes de la guilde "
                 "arrivent ici.\n" + LINE, C.MOON_GOLD)
        e.add_field(name="🗂️ Les salons de la guilde", inline=False, value=(
            f"{m('discussion_guilde')} · le QG des membres\n{m('strategie')} · objectifs et projets\n"
            f"{m('astuces')} · guides et conseils\n{m('ressources')} · farm et besoins\n"
            f"{m('commerce')} · échanges entre membres\n{m('vocal_guilde')} · vocal de la guilde"))
        e.add_field(name="🤫 Discrétion", inline=False,
                    value="Ce qui se dit dans la guilde reste dans la guilde.")
        return "guilde", [e]
    if key == "discussion_guilde":
        return None, [card("💬 Le QG de la guilde", "Discussions entre membres de Moonasty.", C.MOON_GOLD)]
    if key == "strategie":
        return None, [card("🧠 Stratégie", "Objectifs de la guilde, projets en cours, organisation des sessions.\n"
                                           "Astuce : crée un **fil** par projet pour garder le salon lisible.",
                           C.LAVENDER)]
    if key == "astuces":
        return None, [card("📚 Astuces", "Guides, conseils et bonnes idées. Les meilleurs messages peuvent être "
                                         "épinglés par le staff.", C.MOON_BLUE)]
    if key == "ressources":
        return None, [card("⛏️ Ressources", "Ce qu'on farme, ce qu'il nous manque, qui s'occupe de quoi.", C.MINT)]
    if key == "commerce":
        return None, [card("💰 Commerce", "Achats, ventes et échanges entre membres. Précise toujours le prix et "
                                         "la quantité.", C.LANTERN)]
    if key == "warp_cash":
        e = card("💸 Warp Cash",
                 "Espace **réservé aux fondateurs** pour gérer le Warp Cash : les fermes et les shops en "
                 "libre-service, les stocks, les prix et le site.", C.LANTERN)
        e.add_field(name="🌐 Le site", value="https://warpcashvk.github.io", inline=False)
        e.add_field(name="📌 À suivre ici", inline=False,
                    value="• Réassort des shops et stocks\n• Changements de prix\n• Mises à jour du site\n"
                          "• Idées de nouvelles zones")
        e.add_field(name="📉 Veille des prix", inline=False,
                    value=f"Toutes les {C.MARKET_CHECK_MINUTES} min, MoonyBot compare nos shops au reste du serveur "
                          "et à l'HDV. Dès qu'un joueur **vend moins cher** ou **rachète plus cher** que nous, "
                          "une alerte arrive ici. `/marche` affiche l'état complet à tout moment.")
        return None, [e]

    # ------------------------------------------------------------ ÉVÉNEMENTS
    if key == "evenements":
        e = card("🎉 Événements",
                 "Soirées, concours, sondages et animations : tout est annoncé ici.\n\n"
                 f"🔔 Prends le rôle **📅 Événements** dans {m('roles')} pour être prévenu.", C.LAVENDER)
        return "evenements", [e]
    if key == "giveaways":
        return None, [card("🎁 Giveaways",
                           "Clique sur **🎉 Participer** sous un giveaway pour tenter ta chance.\n"
                           f"🔔 Prends le rôle **🎁 Giveaways** dans {m('roles')} pour ne rien rater.", C.LAVENDER)]

    # ------------------------------------------------------------ SUPPORT
    if key == "aide":
        return None, [card("❓ Entraide", "Une question rapide ? Pose-la ici, la communauté et le staff t'aident.\n"
                                         f"Pour une demande **privée**, ouvre un ticket dans {m('ticket_panel')}.",
                           C.GLACIER)]
    if key == "contact_staff":
        return None, [card("📩 Contacter le staff", "Un message court et public pour le staff.\n"
                                                    f"Pour tout ce qui est **privé** (signalement, problème "
                                                    f"personnel), ouvre plutôt un ticket : {m('ticket_panel')}.",
                           C.GLACIER)]
    if key == "tickets_info":
        e = card("📌 Comment fonctionnent les tickets",
                 "Un ticket est un **salon privé** entre toi et le staff concerné.\n" + LINE, C.GLACIER)
        e.add_field(name="🔄 Le déroulement", inline=False, value=ansi(
            ("bleu", "1 › Choisis une catégorie dans le menu"),
            ("bleu", "2 › Un salon privé est créé pour toi"),
            ("cyan", "3 › Le staff concerné est prévenu"),
            ("cyan", "4 › Un membre du staff le prend en charge"),
            ("jaune", "5 › Fermeture : tu reçois la copie de la conversation")))
        for label, emoji, desc, roles, _c in C.TICKET_TYPES.values():
            who = ", ".join(C.ROLES[k] for k in roles)
            e.add_field(name=f"{emoji} {label}", value=f"{desc}\n*Traité par : {who}*", inline=True)
        return None, [e]

    # ------------------------------------------------------------ STAFF
    if key == "discussion_staff":
        e = card("🛡️ Bienvenue dans l'espace staff", "Les commandes utiles, selon ton rang :\n" + LINE, C.STEEL)
        e.add_field(name="🎫 Support", inline=False, value="`/avertir` `/avertissements` `/timeout` `/fin-timeout` "
                                                          "`/note` `/notes` `/ralenti` `/sondage`")
        e.add_field(name="🔨 Modérateur", inline=False, value="`/expulser` `/bannir` `/bannir-temp` `/debannir` "
                                                             "`/purge` `/verrouiller` `/deverrouiller` "
                                                             "`/giveaway` `/annonce` `/retirer-avertissement`")
        e.add_field(name="⚙️ Administrateur", inline=False, value="`/effacer-avertissements` `/xp` `/antiraid` "
                                                                 "`/sauvegarde` `/stats`")
        e.add_field(name="🎫 Dans un ticket", inline=False, value="`/ticket ajouter` `/ticket retirer` "
                                                                 "`/ticket fermer`")
        return "staff", [e]
    if key == "rapports":
        e = card("🛡️ Rapports de modération",
                 "Tout ce qui concerne la **sécurité** du serveur arrive ici. Le bot écrit, le staff lit.\n" + LINE,
                 C.COLOR_BAD)
        e.add_field(name="🎨 Code couleur", inline=False, value=ansi(
            ("rouge", "Rouge   › message supprimé automatiquement + mute"),
            ("jaune", "Jaune   › avertissement ou timeout du staff"),
            ("rose", "Violet  › expulsion, bannissement, actions du staff"),
            ("vert", "Vert    › sanction levée, alerte terminée")))
        e.add_field(name="🤖 Échelle des mutes automatiques", value=_mute_ladder(), inline=False)
        return None, [e]
    if key == "arrivees":
        e = card("👥 Arrivées et départs", "Le parcours des membres, du premier clic à la guilde :\n" + LINE,
                 C.COLOR_OK)
        e.add_field(name="Ce que tu verras ici", inline=False, value=ansi(
            ("vert", "📥 Arrivée          › quelqu'un rejoint le serveur"),
            ("cyan", "✅ Règlement accepté › il devient 🌍 Visiteur"),
            ("jaune", "📝 Candidature      › acceptée ou refusée"),
            ("bleu", "🎭 Rôles · 🏷️ Pseudo › changements de profil"),
            ("gris", "📤 Départ           › quelqu'un quitte le serveur")))
        return None, [e]
    if key == "historique":
        return None, [card("🕓 Historique des messages",
                           "Les messages **modifiés** (avant → après) et **supprimés** par leurs auteurs. "
                           "Utile pour vérifier un signalement.\nLes suppressions automatiques sont dans "
                           f"{m('rapports')}.", C.COLOR_GREY)]
    if key == "archives_tickets":
        return None, [card("🗂️ Archives des tickets",
                           "Chaque ticket ouvert et fermé, avec la **copie complète** de la conversation "
                           "(fichier à ouvrir dans le navigateur).", C.GLACIER)]
    if key == "candidatures_staff":
        return None, [card("📥 Candidatures", "Les nouvelles candidatures arrivent ici avec deux boutons :\n"
                                              "✅ **Accepter** donne le rôle 👤 Membre · ❌ **Refuser** demande une "
                                              "raison envoyée au candidat.", C.LANTERN)]
    if key == "signalements":
        return None, [card("🚨 Signalements", "Les signalements des membres. Clique sur **🙋 Prendre en charge** "
                                              "puis **✅ Classer** une fois traité.", C.COLOR_BAD)]
    if key == "statistiques":
        return None, [card("📊 Statistiques", "Un rapport d'activité est publié ici chaque jour à minuit. "
                                              "Tape `/stats` pour le voir à tout moment.", C.COLOR_INFO)]
    if key == "notes":
        return None, [card("📝 Notes sur les membres", "Notes internes ajoutées avec `/note`. "
                                                      "Consulte-les avec `/notes`.", C.COLOR_GREY)]
    if key == "reunions":
        return None, [card("🔒 Réunions du staff", "Ordres du jour et comptes rendus des réunions.", C.COLOR_GREY)]

    # ------------------------------------------------------------ FONDATEURS
    if key == "fondateurs":
        return None, [card("👑 Espace fondateurs", "Discussions privées entre fondateurs.", C.MOON_GOLD)]
    if key == "decisions":
        return None, [card("⚖️ Décisions", "Les décisions importantes, pour en garder une trace.", C.MOON_GOLD)]
    return None
