"""Arrivée des membres : validation du règlement, candidature à la guilde, accueil et départ."""
import datetime as dt
import json
import logging

import discord
from discord.ext import commands, tasks

from core import config
from core.utils import (Refus, channel, fmt_duration, grade_texte, now, propre, role, safe_dm, send_log, staff_level,
                        today)
from core.visuals import LINE, ansi, card, log_card

log = logging.getLogger("moonybot.onboarding")


class VerifyView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="J'accepte le règlement", emoji="✅", style=discord.ButtonStyle.success,
                       custom_id="verify:accept")
    async def accept(self, interaction: discord.Interaction, _b):
        await self.cog.verify(interaction)


def links(*items) -> discord.ui.View:
    """Boutons qui ouvrent un salon : (libellé, emoji, salon)."""
    v = discord.ui.View(timeout=None)
    for label, emoji, ch in items:
        if ch:
            v.add_item(discord.ui.Button(label=label, emoji=emoji, url=ch.jump_url))
    return v


def gate(guild: discord.Guild) -> bool:
    """Le filtrage de Discord est-il actif ? (Paramètres du serveur > Accès > règles du serveur)
    Il fait accepter le règlement à l'arrivée : member.pending passe à False une fois que c'est fait."""
    return "MEMBER_VERIFICATION_GATE_ENABLED" in guild.features


def arrival_key(user_id: int) -> str:
    return f"mp_arrivee:{user_id}"


def wait_key(user_id: int) -> str:
    return f"guilde_en_attente:{user_id}"


class ApplyView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Postuler", emoji="📝", style=discord.ButtonStyle.danger, custom_id="apply:open")
    async def apply(self, interaction: discord.Interaction, _b):
        await self.cog.open_application(interaction)


class ApplicationModal(discord.ui.Modal, title="Candidature · guilde Moonasty"):
    pseudo = discord.ui.TextInput(label="Ton pseudo exact sur VikingCraft", min_length=3, max_length=16,
                                  placeholder="Obligatoire : il sert à te donner ton grade")
    experience = discord.ui.TextInput(label="Ton expérience de jeu", max_length=200,
                                      placeholder="Depuis quand tu joues, ce que tu aimes faire…")
    dispos = discord.ui.TextInput(label="Tes disponibilités", max_length=200,
                                  placeholder="Ex. : le soir en semaine, tout le week-end")
    motivation = discord.ui.TextInput(label="Pourquoi rejoindre Moonasty ?", style=discord.TextStyle.paragraph,
                                      max_length=1000)
    autre = discord.ui.TextInput(label="Autre chose à ajouter ? (facultatif)", style=discord.TextStyle.paragraph,
                                 required=False, max_length=500)

    def __init__(self, cog, data: dict | None = None):
        super().__init__()
        self.cog = cog
        for cle, valeur in (data or {}).items():        # formulaire rouvert : réponses déjà écrites
            getattr(self, cle).default = valeur

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.submit_application(interaction, {
            "pseudo": self.pseudo.value, "experience": self.experience.value, "dispos": self.dispos.value,
            "motivation": self.motivation.value, "autre": self.autre.value or "",
        })


class RetryView(discord.ui.View):
    """Rouvre le formulaire avec les réponses déjà écrites."""

    def __init__(self, cog, data: dict):
        super().__init__(timeout=840)
        self.cog, self.data = cog, data

    @discord.ui.button(label="Corriger mon pseudo", emoji="✏️", style=discord.ButtonStyle.primary)
    async def retry(self, interaction: discord.Interaction, _b):
        await interaction.response.send_modal(ApplicationModal(self.cog, self.data))


class ReviewView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Accepter", emoji="✅", style=discord.ButtonStyle.success, custom_id="app:accept")
    async def accept(self, interaction: discord.Interaction, _b):
        await self.cog.review(interaction, accepted=True)

    @discord.ui.button(label="Refuser", emoji="❌", style=discord.ButtonStyle.danger, custom_id="app:refuse")
    async def refuse(self, interaction: discord.Interaction, _b):
        await self.cog.review(interaction, accepted=False)


class RefuseModal(discord.ui.Modal, title="Refuser la candidature"):
    reason = discord.ui.TextInput(label="Raison (envoyée au candidat)", style=discord.TextStyle.paragraph,
                                  max_length=500)

    def __init__(self, cog, app_id: int):
        super().__init__()
        self.cog, self.app_id = cog, app_id

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.finish_review(interaction, self.app_id, False, self.reason.value)


class Onboarding(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        bot.add_view(VerifyView(self))
        bot.add_view(ApplyView(self))
        bot.add_view(ReviewView(self))
        self.entering = set()
        self.gate_loop.start()

    def cog_unload(self):
        self.gate_loop.cancel()

    @property
    def grades(self):
        return self.bot.get_cog("Grades")

    async def ensure_panels(self, guild):
        from cogs.structure import post_block
        if gate(guild):
            await self.remove_button(guild)     # Discord fait déjà accepter le règlement : plus besoin de bouton
        else:
            e = card("✅ Accepter le règlement",
                     "J'ai lu le règlement et je m'engage à le respecter.\n\n"
                     "En cliquant, tu deviens **🌍 Visiteur** et tu débloques :\n"
                     "> 💬 la communauté · 🎙️ les vocaux · 🎫 le support\n\n"
                     "Tant que tu n'as pas accepté, les autres salons restent cachés.",
                     config.COLOR_OK)
            await post_block(self.bot, "panel:verify", channel(guild, "reglement"), [e], VerifyView(self))
        e = card("👇 Prêt ? Clique sur « Postuler »",
                 "Le formulaire prend **2 minutes**. Une seule candidature en attente à la fois.", config.LANTERN)
        await post_block(self.bot, "panel:apply", channel(guild, "candidature"), [e], ApplyView(self))

    async def remove_button(self, guild: discord.Guild):
        msg_id = await self.bot.db.get_setting("msg:panel:verify")
        ch = channel(guild, "reglement")
        if not msg_id or ch is None:
            return
        try:
            await ch.get_partial_message(int(msg_id)).delete()
        except discord.NotFound:
            pass                                # déjà supprimé à la main
        except discord.HTTPException as exc:
            return log.warning("Bouton du règlement impossible à supprimer : %s", exc)
        await self.bot.db.execute("DELETE FROM settings WHERE key='msg:panel:verify'")

    # -------------------------------------------------------------- vérification
    async def verify(self, interaction: discord.Interaction):
        """Bouton du salon règlement."""
        member, guild = interaction.user, interaction.guild
        if gate(guild) and member.pending:
            return await interaction.response.send_message(
                embed=card("📜 Encore une étape", "Accepte d'abord les règles que Discord t'affiche sur ce serveur. "
                                                  "Les salons s'ouvrent juste après.", config.COLOR_WARN), ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        problem = await self.let_in(member)
        if problem:
            return await interaction.followup.send(embed=problem, ephemeral=True)
        e = card("🎉 Bienvenue dans la communauté !",
                 f"Tu es maintenant **{config.ROLES['nouveau']}**. Les salons de la communauté sont débloqués.\n" + LINE,
                 config.COLOR_OK)
        e.add_field(name="🎭 Personnalise ton profil", value=channel(guild, "roles").mention, inline=True)
        e.add_field(name="💬 Viens discuter", value=channel(guild, "general").mention, inline=True)
        e.add_field(name="⚔️ Rejoindre la guilde", value=channel(guild, "candidature").mention, inline=True)
        await interaction.followup.send(embed=e, ephemeral=True)

    async def let_in(self, member: discord.Member, log_refusal: bool = True) -> discord.Embed | None:
        """Règlement accepté (bouton ou Discord) : donne 🌍 Visiteur. Renvoie le message à afficher si c'est refusé."""
        guild = member.guild
        visiteur, membre = role(guild, "nouveau"), role(guild, "membre")
        if member.id in self.entering or visiteur in member.roles or membre in member.roles:
            return card("👍 C'est déjà fait", "Tu as déjà accepté le règlement.", config.COLOR_OK)
        if await self.bot.db.get_setting("raid_mode") == "1":
            return card("🛡️ Vérifications en pause", "La protection anti-raid est active. Réessaie dans "
                                                    "quelques minutes.", config.COLOR_WARN)
        age_days = (discord.utils.utcnow() - member.created_at).days
        if age_days < config.ACCOUNT_MIN_AGE_DAYS:
            if log_refusal:
                await send_log(guild, "rapports", log_card(
                    "⛔ Validation refusée · compte trop récent", config.COLOR_BAD, member,
                    f"Compte créé {discord.utils.format_dt(member.created_at, 'R')}"))
            after = "Les salons s'ouvriront tout seuls à ce moment-là." if gate(guild) else "Réessaie plus tard !"
            problem = card("⛔ Compte trop récent", "Ton compte Discord doit avoir au moins "
                           f"{fmt_duration(config.ACCOUNT_MIN_AGE_DAYS * 86400)}. {after}", config.COLOR_BAD)
            if gate(guild) and log_refusal:     # pas de bouton pour le lui dire : message privé
                await safe_dm(member, embed=problem)
            return problem
        self.entering.add(member.id)
        try:
            await member.add_roles(visiteur, reason="Règlement accepté")
            suspect = age_days < config.ACCOUNT_SUSPECT_DAYS
            await send_log(guild, "rapports", log_card(
                "✅ Règlement accepté · devient 🌍 Visiteur" + (" · ⚠️ compte récent" if suspect else ""),
                config.COLOR_WARN if suspect else config.GLACIER, member,
                f"{member.mention}\nCompte créé {discord.utils.format_dt(member.created_at, 'R')}"))
            # Invité ou ajouté à la guilde avant d'avoir accepté le règlement : il y entre maintenant.
            attendu = await self.bot.db.change("DELETE FROM settings WHERE key=?", wait_key(member.id))
            if attendu and await self.grades.est_lie(member.id):
                await self.welcome(member, "Règlement accepté, entrée dans la guilde en attente")
                await send_log(guild, "rapports", log_card("⚔️ Règlement accepté · devient 👤 Membre", config.COLOR_OK,
                                                           member, f"{member.mention} était attendu dans la guilde"))
                await self.grades.rafraichir(guild)
            else:
                await self.dm_accepted(member)
        finally:
            self.entering.discard(member.id)
        return None

    # -------------------------------------------------------------- règlement accepté sur Discord
    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if after.guild.id == config.GUILD_ID and not after.bot and before.pending and not after.pending:
            await self.let_in(after)

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        if after.id == config.GUILD_ID and gate(before) != gate(after):
            await self.follow_gate(after)

    async def follow_gate(self, guild: discord.Guild) -> int | None:
        """Retient depuis quand le filtrage est actif et met ou retire le bouton du règlement quand il change."""
        since = await self.bot.db.get_setting("filtrage_depuis")
        if gate(guild) == (since is not None):
            return int(since) if since else None
        if since is None:
            since = now()
            await self.bot.db.set_setting("filtrage_depuis", since)
        else:
            since = None
            await self.bot.db.execute("DELETE FROM settings WHERE key='filtrage_depuis'")
        await self.ensure_panels(guild)
        return since

    @tasks.loop(minutes=5)
    async def gate_loop(self):
        """Rattrape ceux que le bot n'a pas vus accepter (bot éteint, raid, compte trop récent) et envoie le
        message d'arrivée à ceux qui ne l'ont pas eu. Ceux qui étaient là avant le filtrage, sans rôle, sont laissés au staff."""
        try:
            guild = self.bot.guild
            since = await self.follow_gate(guild) if guild else None
            if since is None or await self.bot.db.get_setting("raid_mode") == "1":
                return
            access = {role(guild, "nouveau"), role(guild, "membre")}
            late = discord.utils.utcnow() - dt.timedelta(minutes=10)
            for m in list(guild.members):
                if m.bot or access & set(m.roles) or not m.joined_at or m.joined_at.timestamp() < since:
                    continue
                if not m.pending:
                    try:
                        await self.let_in(m, log_refusal=False)
                    except discord.HTTPException as exc:
                        log.warning("Accès impossible à ouvrir pour %s : %s", m.id, exc)
                elif m.joined_at < late and not await self.bot.db.get_setting(arrival_key(m.id)):
                    await self.bot.db.set_setting(arrival_key(m.id), 1)
                    await self.dm_arrival(m)
        except Exception:                           # une erreur imprévue ne doit pas arrêter la boucle
            log.exception("Erreur pendant le suivi du règlement")

    @gate_loop.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()
        await self.bot.structure_ready.wait()

    async def dm_arrival(self, member: discord.Member):
        rules = channel(member.guild, "reglement")
        e = card(f"🌙 Bienvenue sur {member.guild.name} !",
                 "❌ **Tu n'as pas encore accepté le règlement.** Pour l'instant, les autres salons sont cachés.\n"
                 + LINE, config.COLOR)
        e.add_field(name="📜 1 · Accepte le règlement", inline=False, value=(
            "Ouvre le serveur et accepte les règles que Discord t'affiche." if gate(member.guild) else
            f"Va dans {rules.mention if rules else 'le salon du règlement'} et clique sur **J'accepte le règlement**.")
            + " Tu deviens **🌍 Visiteur**.")
        e.add_field(name="🎭 2 · Choisis tes rôles", inline=False,
                    value="Le salon des rôles s'ouvre juste après.")
        e.add_field(name="⚔️ 3 · Tu es dans la guilde, ou tu veux y entrer ?", inline=False,
                    value="Envoie ta candidature pour devenir **👤 Membre**.")
        await safe_dm(member, embed=e, view=links(("Lire le règlement", "📜", rules)))

    async def dm_accepted(self, member: discord.Member):
        roles, apply = channel(member.guild, "roles"), channel(member.guild, "candidature")
        e = card("✅ Règlement accepté !", "Tu es maintenant **🌍 Visiteur** : les salons de la communauté sont "
                                          "ouverts.\n" + LINE, config.COLOR_OK)
        if roles:
            e.add_field(name="🎭 Va chercher tes rôles", value=f"Choisis-les en un clic dans {roles.mention}.",
                        inline=False)
        if apply:
            e.add_field(name="⚔️ Tu es dans la guilde, ou tu veux y entrer ?", inline=False,
                        value=f"Clique sur **Postuler** dans {apply.mention} pour devenir **👤 Membre**.")
        await safe_dm(member, embed=e, view=links(("Mes rôles", "🎭", roles), ("Candidature", "📝", apply)))

    # -------------------------------------------------------------- candidature
    async def open_application(self, interaction: discord.Interaction):
        member, guild = interaction.user, interaction.guild
        if role(guild, "membre") in member.roles:
            return await interaction.response.send_message("Tu fais déjà partie de la guilde ⚔️", ephemeral=True)
        if role(guild, "nouveau") not in member.roles:
            return await interaction.response.send_message(
                embed=card("📜 Une étape avant", f"Accepte d'abord le règlement dans "
                                                f"{channel(guild, 'reglement').mention}.", config.COLOR_WARN),
                ephemeral=True)
        if await self.pending(member.id):
            return await interaction.response.send_message(embed=self.pending_card(), ephemeral=True)
        await interaction.response.send_modal(ApplicationModal(self))

    async def pending(self, user_id: int):
        return await self.bot.db.fetchone("SELECT id FROM applications WHERE user_id=? AND status='en attente'", user_id)

    @staticmethod
    def pending_card() -> discord.Embed:
        return card("⏳ Candidature en cours", "Ta candidature est déjà entre les mains du staff. "
                                              "Tu auras une réponse en message privé.", config.COLOR_WARN)

    async def submit_application(self, interaction: discord.Interaction, data: dict):
        member, guild = interaction.user, interaction.guild
        await interaction.response.defer(ephemeral=True)        # VikingCraft peut mettre quelques secondes à répondre
        try:
            pseudo, grade = await self.grades.verifier(member, data["pseudo"])
        except Refus as exc:
            return await interaction.followup.send(embed=card(
                "🎮 Pseudo à corriger", f"{exc}\n\nTa candidature n'est pas encore envoyée. Tes autres réponses sont "
                                       "gardées.", config.COLOR_WARN), view=RetryView(self, data), ephemeral=True)
        if await self.pending(member.id):
            return await interaction.followup.send(embed=self.pending_card(), ephemeral=True)
        data = {**data, "pseudo": pseudo, "grade": grade}
        app_id = await self.bot.db.execute("INSERT INTO applications(user_id, data, created_at) VALUES(?,?,?)",
                                           member.id, json.dumps(data, ensure_ascii=False), now())
        await self.bot.db.execute(
            "INSERT INTO profiles(user_id, pseudo, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET pseudo=excluded.pseudo, updated_at=excluded.updated_at",
            member.id, data["pseudo"], now())
        ch = channel(guild, "candidatures_staff")
        ping = " ".join(r.mention for r in (role(guild, "modo"), role(guild, "admin")) if r)
        msg = await ch.send(content=f"📥 **Nouvelle candidature** {ping}",
                            embed=self.application_embed(member, data, app_id), view=ReviewView(self),
                            allowed_mentions=discord.AllowedMentions(roles=True))
        await self.bot.db.execute("UPDATE applications SET message_id=? WHERE id=?", msg.id, app_id)
        await interaction.followup.send(embed=card(
            "📨 Candidature envoyée !", "Merci ! Le staff va l'étudier et te répondra **en message privé**.\n"
                                       "En attendant, profite de la communauté 😉", config.COLOR_OK), ephemeral=True)
        await send_log(guild, "rapports", log_card(f"📝 Candidature n°{app_id} envoyée", config.COLOR_WARN, member,
                                                   f"Pseudo en jeu : **{data['pseudo']}**"))

    @staticmethod
    def application_embed(member, data, app_id, status=None, color=config.COLOR_WARN):
        e = log_card(f"📝 Candidature n°{app_id}", color, member, thumbnail=True)
        e.add_field(name="🎮 Pseudo en jeu", value=f"**{data['pseudo']}**", inline=True)
        e.add_field(name="📅 Compte créé", value=discord.utils.format_dt(member.created_at, "R"), inline=True)
        e.add_field(name="👤 Discord", value=member.mention, inline=True)
        if "grade" in data:
            e.add_field(name="🎖️ Sur VikingCraft", inline=False, value=(
                f"Déjà dans la guilde, grade **{data['grade']}**. Accepte seulement si tu es sûr que c'est lui." if
                data["grade"] else "Pas vu dans la guilde en jeu. Son grade se mettra quand il y sera."))
        e.add_field(name="🧭 Expérience", value=data["experience"], inline=False)
        e.add_field(name="🕐 Disponibilités", value=data["dispos"], inline=False)
        e.add_field(name="💬 Motivation", value=data["motivation"][:1024], inline=False)
        if data.get("autre"):
            e.add_field(name="➕ Autre", value=data["autre"][:1024], inline=False)
        e.add_field(name="📌 Statut", value=status or ansi(("jaune", "⏳ EN ATTENTE DE DÉCISION")), inline=False)
        return e

    async def review(self, interaction: discord.Interaction, accepted: bool):
        if staff_level(interaction.user) < config.STAFF_LEVELS["modo"]:
            return await interaction.response.send_message("⛔ Réservé aux Modérateurs et au-dessus.", ephemeral=True)
        app = await self.bot.db.fetchone("SELECT * FROM applications WHERE message_id=?", interaction.message.id)
        if app is None or app["status"] != "en attente":
            return await interaction.response.send_message("Cette candidature a déjà été traitée.", ephemeral=True)
        if accepted:
            await self.finish_review(interaction, app["id"], True, None)
        else:
            await interaction.response.send_modal(RefuseModal(self, app["id"]))

    async def finish_review(self, interaction: discord.Interaction, app_id: int, accepted: bool, reason: str | None):
        await interaction.response.defer(ephemeral=True)
        ok, msg = await self.decide(interaction.guild, interaction.user, app_id, accepted, reason)
        await interaction.followup.send(msg, ephemeral=True)

    async def admit(self, member: discord.Member, why: str, intro: str = "") -> bool | None:
        """Comme welcome, mais il faut être Visiteur avant de devenir Membre. Sans règlement accepté, l'entrée est
        mise en attente (renvoie None) et se fait dès que la personne l'accepte. Le pseudo doit déjà être relié
        (Grades.relier) : il est obligatoire pour entrer."""
        if role(member.guild, "nouveau") not in member.roles:
            await self.bot.db.set_setting(wait_key(member.id), why)
            return None
        return await self.welcome(member, why, intro)

    async def welcome(self, member: discord.Member, why: str, intro: str = "") -> bool:
        """Fait entrer quelqu'un dans la guilde : rôle, message privé, annonce. Renvoie False si le MP a échoué."""
        guild = member.guild
        await member.add_roles(role(guild, "membre"), reason=why)
        e = card("🎉 Bienvenue dans la guilde Moonasty !",
                 intro + "Tu es maintenant **👤 Membre** de la guilde.\n" + LINE, config.COLOR_OK)
        e.add_field(name="⚔️ Ton nouvel espace", value="La catégorie **⚔️ LA GUILDE** est maintenant visible.",
                    inline=False)
        e.add_field(name="🎭 Pense à", value="choisir tes rôles.", inline=False)
        sent = await safe_dm(member, embed=e)
        gch = channel(guild, "discussion_guilde")
        if gch:
            w = card("⚔️ Nouveau membre dans la guilde !",
                     f"Souhaitez la bienvenue à {member.mention} 🎉", config.MOON_GOLD,
                     thumbnail=member.display_avatar.url)
            try:
                await gch.send(content=member.mention, embed=w)
            except discord.HTTPException:
                log.warning("Annonce d'arrivée impossible pour %s", member.id)
        return sent

    async def add_member(self, member: discord.Member, pseudo: str, par: discord.Member) -> tuple[bool, str]:
        """/guilde add et tableau de bord : relie le pseudo en jeu, puis fait entrer la personne."""
        guild, nom_discord = member.guild, propre(member.display_name)
        if member.bot:
            return False, "⚠️ Un bot ne peut pas rejoindre la guilde."
        deja = role(guild, "membre") in member.roles
        app = None if deja else await self.pending(member.id)
        if app:                                     # sa candidature est acceptée en même temps
            return await self.decide(guild, par, app["id"], True, None, pseudo)
        try:
            nom, grade = await self.grades.relier(member, pseudo, par.id)
            suite = f"**{propre(nom)}** · {grade_texte(grade)}"
            if deja:
                return True, f"✅ {nom_discord} était déjà dans la guilde. Son pseudo est relié : {suite}."
            sent = await self.admit(member, f"Ajouté à la guilde par {par}")
        except Refus as exc:
            return False, str(exc)
        except discord.HTTPException as exc:
            return False, f"Impossible de donner le rôle 👤 Membre : {exc}"
        await send_log(guild, "rapports", log_card("⚔️ Ajouté à la guilde" + (
            " · doit accepter le règlement" if sent is None else ""), config.COLOR_OK, member,
                                                   f"{member.mention} ajouté par {par.mention} · {suite}"))
        if sent is None:
            return True, f"⏳ {nom_discord} entrera dans la guilde dès que le règlement sera accepté : {suite}."
        return True, f"✅ {nom_discord} fait partie de la guilde : {suite}." + (
            "" if sent else " Son message privé de bienvenue n'a pas pu être envoyé (MP fermés).")

    async def decide(self, guild: discord.Guild, reviewer: discord.Member, app_id: int, accepted: bool,
                     reason: str | None, pseudo: str | None = None) -> tuple[bool, str]:
        """Accepte ou refuse une candidature (depuis Discord ou le tableau de bord). `pseudo` remplace celui de la
        candidature. Accepter relie le compte au pseudo en jeu : si le pseudo ne va pas, rien n'est accepté."""
        app = await self.bot.db.fetchone("SELECT * FROM applications WHERE id=?", app_id)
        if app is None:
            return False, "Candidature introuvable."
        # une seule personne peut trancher, même si deux cliquent en même temps
        if not await self.bot.db.change("UPDATE applications SET status=?, reviewer_id=? WHERE id=? "
                                        "AND status='en attente'", "acceptée" if accepted else "refusée",
                                        reviewer.id, app_id):
            return False, "Cette candidature a déjà été traitée."
        data = json.loads(app["data"])
        member = guild.get_member(app["user_id"])
        note = ""
        if member is None:
            note = "\n⚠️ Le candidat a quitté le serveur."
        elif accepted:
            try:
                data["pseudo"], data["grade"] = await self.grades.relier(member, pseudo or data["pseudo"], reviewer.id)
                note = f"\n🎮 **{propre(data['pseudo'])}** · {grade_texte(data['grade'])}"
                sent = await self.admit(member, f"Candidature acceptée par {reviewer}", "Candidature **acceptée** ! ")
                if sent is None:
                    note += "\n⏳ Il deviendra 👤 Membre dès qu'il aura accepté le règlement."
                elif not sent:
                    note += "\n⚠️ Impossible d'envoyer un message privé au candidat."
            except (Refus, discord.HTTPException) as exc:
                await self.bot.db.execute("UPDATE applications SET status='en attente', reviewer_id=NULL WHERE id=?",
                                          app_id)
                if isinstance(exc, Refus):
                    return False, (f"{exc}\nCandidature laissée en attente. Un Administrateur peut l'accepter avec le bon "
                                   "pseudo : `/guilde add`.")
                return False, f"Impossible de donner le rôle 👤 Membre : {exc}"
        elif not await safe_dm(member, embed=card(
                "📝 Réponse à ta candidature",
                f"Ta candidature à la guilde **Moonasty** n'a pas été retenue cette fois-ci.\n\n"
                f"**Raison :** {reason}\n\nTu restes le bienvenu dans la communauté 💙", config.COLOR_BAD)):
            note = "\n⚠️ Impossible d'envoyer un message privé au candidat."

        try:
            user = member or await self.bot.fetch_user(app["user_id"])
            status = ansi(("vert", "✅ ACCEPTÉE")) if accepted else ansi(("rouge", "❌ REFUSÉE"))
            status += f"Par {reviewer.mention}"
            if reason:
                status += f"\n**Raison :** {reason}"
            e = self.application_embed(user, data, app_id, (status + note)[:1024],
                                       config.COLOR_OK if accepted else config.COLOR_BAD)
            ch = channel(guild, "candidatures_staff")
            if ch and app["message_id"]:
                await (await ch.fetch_message(app["message_id"])).edit(content=None, embed=e, view=None)
            await send_log(guild, "rapports", log_card(
                f"📝 Candidature n°{app_id} {'acceptée · devient 👤 Membre' if accepted else 'refusée'}",
                config.COLOR_OK if accepted else config.COLOR_BAD, user, f"Décision de {reviewer.mention}"))
        except discord.HTTPException as exc:
            log.warning("Candidature %s : message non mis à jour (%s)", app_id, exc)
        return True, f"Candidature {'acceptée' if accepted else 'refusée'}.{note}"

    # -------------------------------------------------------------- arrivées / départs
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.guild.id != config.GUILD_ID:
            return
        await self.bot.db.bump_stat(today(), "joins")
        if member.bot:
            bots = role(member.guild, "bots")
            if bots:
                await member.add_roles(bots, reason="Bot ajouté")
            return
        # Pas de messages privés en série pendant un raid : Discord pourrait bloquer le bot.
        if gate(member.guild) and not member.pending:
            await self.let_in(member)
        elif await self.bot.db.get_setting("raid_mode") != "1":
            await self.bot.db.set_setting(arrival_key(member.id), 1)
            await self.dm_arrival(member)
        ch = channel(member.guild, "bienvenue")
        if ch:
            e = card(f"🌙 Bienvenue {member.display_name} !",
                     f"{member.mention} vient d'arriver sur **{member.guild.name}** !\n"
                     f"Passe par {channel(member.guild, 'roles').mention} pour choisir tes rôles 🎭",
                     config.COLOR, footer=f"Nous sommes maintenant {member.guild.member_count} membres",
                     thumbnail=member.display_avatar.url)
            await ch.send(embed=e, delete_after=86400)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.guild.id == config.GUILD_ID:
            await self.bot.db.bump_stat(today(), "leaves")
            await self.bot.db.execute("DELETE FROM settings WHERE key IN (?,?)",
                                      wait_key(member.id), arrival_key(member.id))


async def setup(bot):
    await bot.add_cog(Onboarding(bot))
