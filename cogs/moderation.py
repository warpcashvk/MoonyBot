"""Commandes de modération, notes et signalements."""
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.sanctions import add_warn, log_sanction, notify
from core.visuals import log_card
from core.utils import (can_sanction, channel, embed, fmt_duration, now, parse_duration, role, send_log,
                        staff_level, user_line)


def staff(min_key: str):
    """Réserve la commande au staff (et la masque aux simples membres)."""
    async def predicate(interaction: discord.Interaction) -> bool:
        return staff_level(interaction.user) >= config.STAFF_LEVELS[min_key]

    def deco(func):
        func = app_commands.check(predicate)(func)
        return app_commands.default_permissions(moderate_members=True)(func)
    return deco


# ------------------------------------------------------------------ signalements
class ReportModal(discord.ui.Modal, title="Signaler"):
    reason = discord.ui.TextInput(label="Que se passe-t-il ?", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, cog, target: discord.abc.User, link: str | None = None, quote: str | None = None):
        super().__init__()
        self.cog, self.target, self.link, self.quote = cog, target, link, quote

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.create_report(interaction, self.target, self.reason.value, self.link, self.quote)


class ReportView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Prendre en charge", emoji="🙋", style=discord.ButtonStyle.primary,
                       custom_id="report:claim")
    async def claim(self, interaction: discord.Interaction, _b):
        await self.cog.update_report(interaction, "pris en charge")

    @discord.ui.button(label="Classer", emoji="✅", style=discord.ButtonStyle.success, custom_id="report:close")
    async def close(self, interaction: discord.Interaction, _b):
        await self.cog.update_report(interaction, "classé")


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        bot.add_view(ReportView(self))
        self.ctx_report = app_commands.ContextMenu(name="Signaler ce message", callback=self.report_message)
        self.ctx_warns = app_commands.ContextMenu(name="Voir les avertissements", callback=self.ctx_warnings)
        self.ctx_warns.default_permissions = discord.Permissions(moderate_members=True)
        bot.tree.add_command(self.ctx_report)
        bot.tree.add_command(self.ctx_warns)
        self.tempban_loop.start()

    def cog_unload(self):
        self.tempban_loop.cancel()

    async def _check_target(self, interaction, target: discord.Member) -> bool:
        err = can_sanction(interaction.user, target)
        if err:
            await interaction.response.send_message(f"⛔ {err}", ephemeral=True)
            return False
        return True

    # -------------------------------------------------------------- avertissements
    @app_commands.command(name="avertir", description="Donner un avertissement à un membre")
    @staff("support")
    async def warn(self, interaction: discord.Interaction, membre: discord.Member, raison: str):
        if not await self._check_target(interaction, membre):
            return
        await interaction.response.defer(ephemeral=True)
        count, applied = await add_warn(self.bot, membre, interaction.user, raison)
        msg = f"⚠️ {membre.mention} a reçu un avertissement ({count} au total)."
        if applied:
            msg += f"\n➡️ Sanction automatique : **{applied}**."
        await interaction.followup.send(msg, ephemeral=True)

    @app_commands.command(name="avertissements", description="Voir les avertissements d'un membre")
    @staff("support")
    async def warnings(self, interaction: discord.Interaction, membre: discord.User):
        await interaction.response.send_message(embed=await self.warns_embed(membre), ephemeral=True)

    async def ctx_warnings(self, interaction: discord.Interaction, membre: discord.Member):
        if staff_level(interaction.user) < 1:
            return await interaction.response.send_message("⛔ Réservé au staff.", ephemeral=True)
        await interaction.response.send_message(embed=await self.warns_embed(membre), ephemeral=True)

    async def warns_embed(self, user):
        rows = await self.bot.db.fetchall("SELECT * FROM warns WHERE user_id=? ORDER BY id DESC", user.id)
        e = embed(f"Avertissements de {user}", f"Total : **{len(rows)}**", config.COLOR_WARN)
        for r in rows[:15]:
            who = "auto" if r["auto"] else f"<@{r['mod_id']}>"
            e.add_field(name=f"#{r['id']} · <t:{r['created_at']}:d>", value=f"{r['reason']}\nPar {who}", inline=False)
        return e

    @app_commands.command(name="retirer-avertissement", description="Supprimer un avertissement par son numéro")
    @staff("modo")
    async def unwarn(self, interaction: discord.Interaction, numero: int):
        row = await self.bot.db.fetchone("SELECT * FROM warns WHERE id=?", numero)
        if row is None:
            return await interaction.response.send_message("Numéro introuvable.", ephemeral=True)
        await self.bot.db.execute("DELETE FROM warns WHERE id=?", numero)
        await interaction.response.send_message(f"Avertissement #{numero} retiré.", ephemeral=True)
        e = log_card("🗑️ Avertissement retiré", config.COLOR_OK,
                     description=f"Avertissement **#{numero}** de <@{row['user_id']}>")
        e.add_field(name="📝 Raison d'origine", value=row["reason"] or "—", inline=False)
        e.add_field(name="🛡️ Retiré par", value=interaction.user.mention, inline=True)
        await send_log(interaction.guild, "rapports", e)

    @app_commands.command(name="effacer-avertissements", description="Effacer tous les avertissements d'un membre")
    @staff("admin")
    async def clearwarns(self, interaction: discord.Interaction, membre: discord.User):
        await self.bot.db.execute("DELETE FROM warns WHERE user_id=?", membre.id)
        await interaction.response.send_message(f"Avertissements de {membre.mention} effacés.", ephemeral=True)
        await send_log(interaction.guild, "rapports", log_card(
            "🧽 Casier effacé", config.COLOR_OK, membre,
            f"Tous les avertissements de {membre.mention} ont été effacés par {interaction.user.mention}."))

    # -------------------------------------------------------------- sanctions
    @app_commands.command(name="timeout", description="Rendre un membre muet temporairement (ex. 10m, 2h, 1j)")
    @staff("support")
    async def timeout(self, interaction: discord.Interaction, membre: discord.Member, duree: str, raison: str):
        if not await self._check_target(interaction, membre):
            return
        seconds = parse_duration(duree)
        if not seconds or seconds > 28 * 86400:
            return await interaction.response.send_message("Durée invalide (max 28 j). Ex. : 10m, 2h, 1j.",
                                                           ephemeral=True)
        await membre.timeout(timedelta(seconds=seconds), reason=f"{interaction.user} : {raison}")
        await notify(membre, "timeout", interaction.guild, raison, seconds)
        await log_sanction(interaction.guild, "timeout", membre, interaction.user, raison, seconds)
        await interaction.response.send_message(f"⏳ {membre.mention} est muet pour {fmt_duration(seconds)}.",
                                                ephemeral=True)

    @app_commands.command(name="fin-timeout", description="Retirer le timeout d'un membre")
    @staff("support")
    async def untimeout(self, interaction: discord.Interaction, membre: discord.Member):
        await membre.timeout(None, reason=f"Retiré par {interaction.user}")
        await log_sanction(interaction.guild, "fin de timeout", membre, interaction.user, "Retiré manuellement")
        await interaction.response.send_message(f"✅ Timeout de {membre.mention} retiré.", ephemeral=True)

    @app_commands.command(name="expulser", description="Expulser un membre du serveur")
    @staff("modo")
    async def kick(self, interaction: discord.Interaction, membre: discord.Member, raison: str):
        if not await self._check_target(interaction, membre):
            return
        await notify(membre, "expulsion", interaction.guild, raison)
        await membre.kick(reason=f"{interaction.user} : {raison}")
        await log_sanction(interaction.guild, "expulsion", membre, interaction.user, raison)
        await interaction.response.send_message(f"👢 {membre} a été expulsé.", ephemeral=True)

    async def _ban(self, interaction, user: discord.User, raison: str, seconds: int | None, purge_days: int):
        member = interaction.guild.get_member(user.id)
        if member and not await self._check_target(interaction, member):
            return
        action = "bannissement temporaire" if seconds else "bannissement"
        if member:
            await notify(member, action, interaction.guild, raison, seconds)
        await interaction.guild.ban(user, reason=f"{interaction.user} : {raison}",
                                    delete_message_seconds=min(purge_days, 7) * 86400)
        if seconds:
            await self.bot.db.execute(
                "INSERT INTO tempbans(user_id, until, reason) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET until=excluded.until, reason=excluded.reason",
                user.id, now() + seconds, raison)
        await log_sanction(interaction.guild, action, user, interaction.user, raison, seconds)
        txt = f"pour {fmt_duration(seconds)}" if seconds else "définitivement"
        await interaction.response.send_message(f"🔨 {user} a été banni {txt}.", ephemeral=True)

    @app_commands.command(name="bannir", description="Bannir définitivement un membre")
    @app_commands.describe(supprimer_jours="Supprimer ses messages des X derniers jours (0 à 7)")
    @staff("modo")
    async def ban(self, interaction: discord.Interaction, membre: discord.User, raison: str,
                  supprimer_jours: app_commands.Range[int, 0, 7] = 0):
        await self._ban(interaction, membre, raison, None, supprimer_jours)

    @app_commands.command(name="bannir-temp", description="Bannir un membre pour une durée (ex. 3j, 1sem)")
    @staff("modo")
    async def tempban(self, interaction: discord.Interaction, membre: discord.User, duree: str, raison: str):
        seconds = parse_duration(duree)
        if not seconds:
            return await interaction.response.send_message("Durée invalide. Ex. : 12h, 3j, 1sem.", ephemeral=True)
        await self._ban(interaction, membre, raison, seconds, 0)

    @app_commands.command(name="debannir", description="Lever le bannissement d'un utilisateur (identifiant)")
    @staff("modo")
    async def unban(self, interaction: discord.Interaction, identifiant: str, raison: str = "Levée du bannissement"):
        try:
            user = await self.bot.fetch_user(int(identifiant))
            await interaction.guild.unban(user, reason=f"{interaction.user} : {raison}")
        except (ValueError, discord.NotFound):
            return await interaction.response.send_message("Utilisateur ou bannissement introuvable.", ephemeral=True)
        await self.bot.db.execute("DELETE FROM tempbans WHERE user_id=?", user.id)
        await log_sanction(interaction.guild, "débannissement", user, interaction.user, raison)
        await interaction.response.send_message(f"🔓 {user} a été débanni.", ephemeral=True)

    @tasks.loop(minutes=1)
    async def tempban_loop(self):
        guild = self.bot.guild
        if guild is None:
            return
        for row in await self.bot.db.fetchall("SELECT * FROM tempbans WHERE until<=?", now()):
            try:
                await guild.unban(discord.Object(id=row["user_id"]), reason="Fin du bannissement temporaire")
                user = await self.bot.fetch_user(row["user_id"])
                await log_sanction(guild, "débannissement", user, None, "Fin du bannissement temporaire")
            except discord.HTTPException:
                pass
            await self.bot.db.execute("DELETE FROM tempbans WHERE user_id=?", row["user_id"])

    @tempban_loop.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    # -------------------------------------------------------------- salons
    @app_commands.command(name="purge", description="Supprimer des messages (option : seulement d'un membre)")
    @staff("modo")
    async def purge(self, interaction: discord.Interaction, nombre: app_commands.Range[int, 1, 200],
                    membre: discord.Member = None):
        await interaction.response.defer(ephemeral=True)
        deleted = await interaction.channel.purge(
            limit=nombre, check=lambda m: (membre is None or m.author == membre) and self._mark(m))
        await interaction.followup.send(f"🧹 {len(deleted)} message(s) supprimé(s).", ephemeral=True)
        e = log_card("🧹 Purge par le staff", config.COLOR_GREY,
                     description=f"**{len(deleted)}** message(s) supprimé(s) dans {interaction.channel.mention}")
        e.add_field(name="🛡️ Par", value=interaction.user.mention, inline=True)
        if membre:
            e.add_field(name="🎯 Seulement de", value=membre.mention, inline=True)
        await send_log(interaction.guild, "historique", e)

    def _mark(self, m) -> bool:
        if not hasattr(self.bot, "automod_deleted"):
            self.bot.automod_deleted = set()
        self.bot.automod_deleted.add(m.id)
        return True

    @app_commands.command(name="ralenti", description="Mode lent du salon en secondes (0 pour désactiver)")
    @staff("support")
    async def slowmode(self, interaction: discord.Interaction, secondes: app_commands.Range[int, 0, 21600]):
        await interaction.channel.edit(slowmode_delay=secondes)
        await interaction.response.send_message(f"🐢 Mode lent : {secondes} s.", ephemeral=True)

    @app_commands.command(name="verrouiller", description="Empêcher les membres d'écrire dans ce salon")
    @staff("modo")
    async def lock(self, interaction: discord.Interaction, raison: str = "Salon verrouillé par le staff"):
        await self._set_lock(interaction.channel, False)
        await interaction.response.send_message(f"🔒 Salon verrouillé : {raison}")

    @app_commands.command(name="deverrouiller", description="Rouvrir l'écriture dans ce salon")
    @staff("modo")
    async def unlock(self, interaction: discord.Interaction):
        await self._set_lock(interaction.channel, None)
        await interaction.response.send_message("🔓 Salon déverrouillé.")

    async def _set_lock(self, ch, value):
        g = ch.guild
        for target in [g.default_role] + [role(g, k) for k in ("membre", "nouveau", "vip", "booster")]:
            if target:
                ow = ch.overwrites_for(target)
                ow.send_messages = value
                await ch.set_permissions(target, overwrite=ow if not ow.is_empty() else None)

    # -------------------------------------------------------------- notes
    @app_commands.command(name="note", description="Ajouter une note privée sur un membre (staff)")
    @staff("support")
    async def note(self, interaction: discord.Interaction, membre: discord.User, texte: str):
        nid = await self.bot.db.execute("INSERT INTO notes(user_id, mod_id, text, created_at) VALUES(?,?,?,?)",
                                        membre.id, interaction.user.id, texte, now())
        await interaction.response.send_message(f"📝 Note #{nid} ajoutée.", ephemeral=True)
        await send_log(interaction.guild, "notes", embed(f"📝 Note #{nid}", f"{user_line(membre)}\n{texte}\n"
                                                                            f"Par {interaction.user.mention}"))

    @app_commands.command(name="notes", description="Voir les notes du staff sur un membre")
    @staff("support")
    async def notes(self, interaction: discord.Interaction, membre: discord.User):
        rows = await self.bot.db.fetchall("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC", membre.id)
        e = embed(f"Notes sur {membre}", f"{len(rows)} note(s)")
        for r in rows[:15]:
            e.add_field(name=f"#{r['id']} · <t:{r['created_at']}:d>", value=f"{r['text']}\nPar <@{r['mod_id']}>",
                        inline=False)
        await interaction.response.send_message(embed=e, ephemeral=True)

    # -------------------------------------------------------------- signalements
    @app_commands.command(name="signaler", description="Signaler un membre au staff")
    async def report(self, interaction: discord.Interaction, membre: discord.Member):
        await interaction.response.send_modal(ReportModal(self, membre))

    async def report_message(self, interaction: discord.Interaction, message: discord.Message):
        await interaction.response.send_modal(
            ReportModal(self, message.author, message.jump_url, message.content[:500]))

    async def create_report(self, interaction, target, reason, link, quote):
        rid = await self.bot.db.execute(
            "INSERT INTO reports(reporter_id, target_id, reason, link, created_at) VALUES(?,?,?,?,?)",
            interaction.user.id, target.id, reason, link, now())
        e = embed(f"🚨 Signalement n°{rid}", None, config.COLOR_BAD)
        e.add_field(name="Membre signalé", value=user_line(target), inline=False)
        e.add_field(name="Signalé par", value=user_line(interaction.user), inline=False)
        e.add_field(name="Raison", value=reason, inline=False)
        if quote:
            e.add_field(name="Message", value=f"> {quote}", inline=False)
        if link:
            e.add_field(name="Lien", value=link, inline=False)
        e.add_field(name="Statut", value="🟥 Ouvert", inline=False)
        ch = channel(interaction.guild, "signalements")
        modo = role(interaction.guild, "modo")
        msg = await ch.send(content=modo.mention if modo else None, embed=e, view=ReportView(self),
                            allowed_mentions=discord.AllowedMentions(roles=True))
        await self.bot.db.execute("UPDATE reports SET message_id=? WHERE id=?", msg.id, rid)
        await interaction.response.send_message("✅ Merci, ton signalement a été transmis au staff.", ephemeral=True)

    async def update_report(self, interaction: discord.Interaction, status: str):
        if staff_level(interaction.user) < 1:
            return await interaction.response.send_message("⛔ Réservé au staff.", ephemeral=True)
        rep = await self.bot.db.fetchone("SELECT * FROM reports WHERE message_id=?", interaction.message.id)
        if rep is None:
            return await interaction.response.send_message("Signalement introuvable.", ephemeral=True)
        e = await self.mark_report(rep, interaction.message.embeds[0], status, interaction.user)
        await interaction.response.edit_message(embed=e, view=None if status == "classé" else ReportView(self))

    async def mark_report(self, rep, e: discord.Embed, status: str, member) -> discord.Embed:
        await self.bot.db.execute("UPDATE reports SET status=?, handler_id=? WHERE id=?",
                                  status, member.id, rep["id"])
        icon = "🟨" if status == "pris en charge" else "🟩"
        e.set_field_at(len(e.fields) - 1, name="Statut", value=f"{icon} {status.capitalize()} par {member.mention}",
                       inline=False)
        e.colour = discord.Colour(config.COLOR_WARN if status == "pris en charge" else config.COLOR_OK)
        return e


async def setup(bot):
    await bot.add_cog(Moderation(bot))
