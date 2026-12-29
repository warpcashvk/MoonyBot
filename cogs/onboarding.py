"""Arrivée des membres : validation du règlement, candidature à la guilde, accueil et départ."""
import json
import logging

import discord
from discord.ext import commands

from core import config
from core.utils import channel, now, role, safe_dm, send_log, staff_level, today, user_line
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


class ApplyView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Postuler", emoji="📝", style=discord.ButtonStyle.danger, custom_id="apply:open")
    async def apply(self, interaction: discord.Interaction, _b):
        await self.cog.open_application(interaction)


class ApplicationModal(discord.ui.Modal, title="Candidature · guilde Moonasty"):
    pseudo = discord.ui.TextInput(label="Ton pseudo en jeu", max_length=32)
    experience = discord.ui.TextInput(label="Ton expérience de jeu", max_length=200,
                                      placeholder="Depuis quand tu joues, ce que tu aimes faire…")
    dispos = discord.ui.TextInput(label="Tes disponibilités", max_length=200,
                                  placeholder="Ex. : le soir en semaine, tout le week-end")
    motivation = discord.ui.TextInput(label="Pourquoi rejoindre Moonasty ?", style=discord.TextStyle.paragraph,
                                      max_length=1000)
    autre = discord.ui.TextInput(label="Autre chose à ajouter ? (facultatif)", style=discord.TextStyle.paragraph,
                                 required=False, max_length=500)

    def __init__(self, cog):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.submit_application(interaction, {
            "pseudo": self.pseudo.value, "experience": self.experience.value, "dispos": self.dispos.value,
            "motivation": self.motivation.value, "autre": self.autre.value or "",
        })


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

    async def ensure_panels(self, guild):
        from cogs.structure import post_block
        e = card("✅ Accepter le règlement",
                 "J'ai lu le règlement et je m'engage à le respecter.\n\n"
                 "En cliquant, tu deviens **🌍 Visiteur** et tu débloques :\n"
                 "> 💬 la communauté · 🎙️ les vocaux · 🎉 les événements · 🎫 le support",
                 config.COLOR_OK)
        await post_block(self.bot, "panel:verify", channel(guild, "reglement"), [e], VerifyView(self))
        e = card("👇 Prêt ? Clique sur « Postuler »",
                 "Le formulaire prend **2 minutes**. Une seule candidature en attente à la fois.", config.LANTERN)
        await post_block(self.bot, "panel:apply", channel(guild, "candidature"), [e], ApplyView(self))

    # -------------------------------------------------------------- vérification
    async def verify(self, interaction: discord.Interaction):
        member, guild = interaction.user, interaction.guild
        visiteur, membre = role(guild, "nouveau"), role(guild, "membre")
        if visiteur in member.roles or membre in member.roles:
            return await interaction.response.send_message("Tu as déjà accepté le règlement 👍", ephemeral=True)
        if await self.bot.db.get_setting("raid_mode") == "1":
            return await interaction.response.send_message(
                embed=card("🛡️ Vérifications en pause", "La protection anti-raid est active. Réessaie dans "
                                                       "quelques minutes.", config.COLOR_WARN), ephemeral=True)
        age_days = (discord.utils.utcnow() - member.created_at).days
        if age_days < config.ACCOUNT_MIN_AGE_DAYS:
            e = log_card("⛔ Validation refusée · compte trop récent", config.COLOR_BAD, member,
                         f"Compte créé {discord.utils.format_dt(member.created_at, 'R')}")
            await send_log(guild, "arrivees", e)
            return await interaction.response.send_message(
                embed=card("⛔ Compte trop récent", "Ton compte Discord a moins de 24 h. Réessaie demain !",
                           config.COLOR_BAD), ephemeral=True)
        await member.add_roles(visiteur, reason="Règlement accepté")
        e = card("🎉 Bienvenue dans la communauté !",
                 f"Tu es maintenant **{visiteur.name}**. Les salons de la communauté sont débloqués.\n" + LINE,
                 config.COLOR_OK)
        e.add_field(name="🎭 Personnalise ton profil", value=channel(guild, "roles").mention, inline=True)
        e.add_field(name="💬 Viens discuter", value=channel(guild, "general").mention, inline=True)
        e.add_field(name="⚔️ Rejoindre la guilde", value=channel(guild, "candidature").mention, inline=True)
        await interaction.response.send_message(embed=e, ephemeral=True)
        suspect = age_days < config.ACCOUNT_SUSPECT_DAYS
        e = log_card("✅ Règlement accepté · devient 🌍 Visiteur" + (" · ⚠️ compte récent" if suspect else ""),
                     config.COLOR_WARN if suspect else config.GLACIER, member,
                     f"{member.mention}\nCompte créé {discord.utils.format_dt(member.created_at, 'R')}")
        await send_log(guild, "arrivees", e)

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
        pending = await self.bot.db.fetchone(
            "SELECT id FROM applications WHERE user_id=? AND status='en attente'", member.id)
        if pending:
            return await interaction.response.send_message(
                embed=card("⏳ Candidature en cours", "Ta candidature est déjà entre les mains du staff. "
                                                     "Tu auras une réponse en message privé.", config.COLOR_WARN),
                ephemeral=True)
        await interaction.response.send_modal(ApplicationModal(self))

    async def submit_application(self, interaction: discord.Interaction, data: dict):
        member, guild = interaction.user, interaction.guild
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
        await interaction.response.send_message(embed=card(
            "📨 Candidature envoyée !", "Merci ! Le staff va l'étudier et te répondra **en message privé**.\n"
                                       "En attendant, profite de la communauté 😉", config.COLOR_OK), ephemeral=True)
        await send_log(guild, "arrivees", log_card(f"📝 Candidature n°{app_id} envoyée", config.COLOR_WARN, member,
                                                   f"Pseudo en jeu : **{data['pseudo']}**"))

    @staticmethod
    def application_embed(member, data, app_id, status=None, color=config.COLOR_WARN):
        e = log_card(f"📝 Candidature n°{app_id}", color, member, thumbnail=True)
        e.add_field(name="🎮 Pseudo en jeu", value=f"**{data['pseudo']}**", inline=True)
        e.add_field(name="📅 Compte créé", value=discord.utils.format_dt(member.created_at, "R"), inline=True)
        e.add_field(name="👤 Discord", value=member.mention, inline=True)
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

    async def welcome(self, member: discord.Member, why: str, intro: str = "") -> bool:
        """Fait entrer quelqu'un dans la guilde : rôle, message privé, annonce. Renvoie False si le MP a échoué."""
        guild = member.guild
        await member.add_roles(role(guild, "membre"), reason=why)
        e = card("🎉 Bienvenue dans la guilde Moonasty !",
                 intro + "Tu es maintenant **👤 Membre** de la guilde.\n" + LINE, config.COLOR_OK)
        e.add_field(name="⚔️ Ton nouvel espace", value="La catégorie **⚔️ LA GUILDE** est maintenant visible.",
                    inline=False)
        e.add_field(name="🎭 Pense à", value="choisir tes rôles et enregistrer ton pseudo avec `/profil`.",
                    inline=False)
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

    async def decide(self, guild: discord.Guild, reviewer: discord.Member, app_id: int, accepted: bool,
                     reason: str | None) -> tuple[bool, str]:
        """Accepte ou refuse une candidature (depuis Discord ou le tableau de bord)."""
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
                if not await self.welcome(member, f"Candidature acceptée par {reviewer}", "Candidature **acceptée** ! "):
                    note = "\n⚠️ Impossible d'envoyer un message privé au candidat."
            except discord.HTTPException as exc:
                await self.bot.db.execute("UPDATE applications SET status='en attente', reviewer_id=NULL WHERE id=?",
                                          app_id)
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
            await send_log(guild, "arrivees", log_card(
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
        ch = channel(member.guild, "bienvenue")
        if ch:
            e = card(f"🌙 Bienvenue {member.display_name} !",
                     f"{member.mention} vient d'arriver sur **{member.guild.name}** !\n"
                     f"Commence par le {channel(member.guild, 'reglement').mention} 📜",
                     config.COLOR, footer=f"Nous sommes maintenant {member.guild.member_count} membres",
                     thumbnail=member.display_avatar.url)
            await ch.send(embed=e, delete_after=86400)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.guild.id == config.GUILD_ID:
            await self.bot.db.bump_stat(today(), "leaves")


async def setup(bot):
    await bot.add_cog(Onboarding(bot))
