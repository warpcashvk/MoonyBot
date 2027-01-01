"""Tableau de bord web : lancement du site, commandes /access et /2fa, messages programmés, invitations de guilde.

Le site tourne dans le même programme que le bot. Sans configuration (voir TABLEAU-DE-BORD.txt), le bot fonctionne
normalement et le site reste éteint.
"""
import asyncio
import io
import json
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.utils import Refus, grade_texte, now, role, send_log
from core.visuals import card, log_card
from dash import messages, settings
from dash.api import run_due
from dash.auth import dash_level, new_secret, otpauth
from dash.server import Dash

log = logging.getLogger("moonybot.dash")
RESET_FILE = config.DATA_DIR / "reset-2fa.txt"


def founder(interaction: discord.Interaction) -> bool:
    return dash_level(interaction.user) >= 4


class Dashboard(commands.Cog):
    acces = app_commands.Group(name="access", description="Accès au tableau de bord (Fondateurs)", guild_only=True,
                               default_permissions=discord.Permissions(administrator=True))

    def __init__(self, bot):
        self.bot = bot
        self.dash = Dash(bot)
        self.join_lock = asyncio.Lock()

    async def cog_load(self):
        await settings.load(self.bot.db)
        await self.reset_from_file()
        self.schedule_loop.start()
        self.cleanup_loop.start()
        missing = self.dash.missing()
        if missing:
            log.warning("Tableau de bord éteint, il manque dans le .env : %s", ", ".join(missing))
            return
        try:
            await self.dash.start()
        except Exception as exc:                        # le site ne doit jamais empêcher le bot de démarrer
            log.error("Tableau de bord impossible à ouvrir sur le port %s : %s", config.DASH_PORT, exc)

    async def cog_unload(self):
        self.schedule_loop.cancel()
        self.cleanup_loop.cancel()
        await self.dash.stop()

    async def reset_from_file(self):
        """Secours si un fondateur perd son téléphone : son identifiant Discord dans data/reset-2fa.txt."""
        if not RESET_FILE.exists():
            return
        for word in RESET_FILE.read_text(encoding="utf-8").split():
            if word.isdigit():
                await self.bot.db.execute("UPDATE dash_access SET totp=NULL, totp_ok=0, totp_last=0 WHERE user_id=?",
                                          int(word))
                log.warning("2FA remise à zéro par fichier pour %s", word)
        RESET_FILE.unlink()

    # -------------------------------------------------------------- boucles
    @tasks.loop(seconds=20)
    async def schedule_loop(self):
        try:
            await run_due(self.dash)
        except Exception:
            log.exception("Messages programmés : erreur")

    @tasks.loop(hours=24)
    async def cleanup_loop(self):
        try:
            await self.bot.db.execute("DELETE FROM dash_audit WHERE created_at<?", now() - 180 * 86400)
            await self.bot.db.execute("DELETE FROM dash_schedule WHERE status!='prévu' AND next_at<?",
                                      now() - 60 * 86400)
            keep = set()
            for table in ("dash_templates", "dash_schedule"):
                for r in await self.bot.db.fetchall(f"SELECT payload FROM {table}"):
                    keep |= set(json.loads(r["payload"]).get("files", []))
            await asyncio.to_thread(messages.clean_images, keep)
        except Exception:
            log.exception("Tableau de bord : nettoyage impossible")

    @schedule_loop.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()
        await self.bot.structure_ready.wait()

    # -------------------------------------------------------------- invitations personnelles
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.guild.id != config.GUILD_ID or member.bot:
            return
        async with self.join_lock:
            rows = {r["code"]: r for r in await self.bot.db.fetchall(
                "SELECT * FROM dash_invites WHERE status='en attente' AND expires_at>?", now())}
            if not rows:
                return
            try:
                used = [i for i in await member.guild.invites() if i.code in rows and (i.uses or 0) >= 1]
            except discord.HTTPException as exc:
                return log.warning("Invitations illisibles : %s", exc)
            if not used:
                return
            # plusieurs invitations utilisées en même temps, ou une seule par deux personnes : on ne devine pas
            sure = len(used) == 1 and used[0].uses == 1
            for inv in used:
                await self.bot.db.execute("UPDATE dash_invites SET status=?, used_by=? WHERE code=?",
                                          "utilisée" if sure else "à vérifier", member.id if sure else None, inv.code)
                try:
                    await inv.delete(reason="Invitation personnelle utilisée")
                except discord.HTTPException:
                    pass
            row = rows[used[0].code]
            if not sure:
                return await self.doubt(member, "Plusieurs arrivées en même temps sur des invitations personnelles.")
            if row["discord_name"] and row["discord_name"] != member.name.lower():
                await self.bot.db.execute("UPDATE dash_invites SET status='à vérifier' WHERE code=?", row["code"])
                return await self.doubt(member, f"L'invitation était réservée à `{row['discord_name']}`, "
                                                f"mais c'est `{member.name}` qui l'a utilisée.")
            if not row["pseudo"]:
                return await self.doubt(member, "L'invitation n'a pas de pseudo en jeu, et il est obligatoire.")
            try:
                nom, grade = await self.bot.get_cog("Grades").relier(member, row["pseudo"], row["created_by"])
                sent = await self.bot.get_cog("Onboarding").admit(member, "Invitation personnelle de la guilde")
            except Refus as exc:
                return await self.doubt(member, str(exc))
            except discord.HTTPException as exc:
                return await self.doubt(member, f"Impossible de donner le rôle : {exc}")
            await send_log(member.guild, "rapports", log_card(
                "⚔️ Arrivé par invitation personnelle · " + (
                    "devient 👤 Membre" if sent is not None else "doit accepter le règlement"), config.COLOR_OK, member,
                f"{member.mention} · invité par <@{row['created_by']}> · **{nom}** · {grade_texte(grade)}"))

    async def doubt(self, member, why: str):
        modo = role(member.guild, "modo")
        await send_log(member.guild, "rapports", log_card(
            "⚠️ Invitation personnelle à vérifier", config.COLOR_WARN, member,
            f"{member.mention} n'a **pas** été ajouté à la guilde automatiquement.\n{why}\n"
            "Si tout est normal, ajoute-le avec `/guilde add` ou depuis le tableau de bord."),
            content=modo.mention if modo else None)

    # -------------------------------------------------------------- /access
    @acces.command(name="add", description="Autoriser un membre du staff à utiliser le tableau de bord")
    async def add(self, interaction: discord.Interaction, membre: discord.Member):
        if not founder(interaction):
            return await interaction.response.send_message("⛔ Réservé aux Fondateurs.", ephemeral=True)
        if not dash_level(membre):
            return await interaction.response.send_message(
                "⛔ Cette personne n'a pas de grade de staff. Donne-lui d'abord un grade : ses droits sur le tableau de "
                "bord en dépendent.", ephemeral=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO dash_access(user_id, added_by, created_at) VALUES(?,?,?)",
                                  membre.id, interaction.user.id, now())
        await self.dash.audit(interaction.user.id, "accès donné", f"{membre}")
        e = card("🖥️ Accès donné", f"{membre.mention} peut utiliser le tableau de bord.\n\n"
                                   "Étape suivante pour cette personne : taper `/2fa` ici, puis ouvrir "
                                   f"{config.DASH_URL or 'le site'}.", config.COLOR_OK)
        await interaction.response.send_message(embed=e, ephemeral=True)
        await send_log(interaction.guild, "rapports", log_card(
            "🖥️ Accès au tableau de bord donné", config.COLOR_INFO, membre,
            f"{membre.mention} · par {interaction.user.mention}"))

    @acces.command(name="remove", description="Retirer l'accès au tableau de bord (coupe tout de suite)")
    async def remove(self, interaction: discord.Interaction, membre: discord.User):
        if not founder(interaction):
            return await interaction.response.send_message("⛔ Réservé aux Fondateurs.", ephemeral=True)
        if membre.id == interaction.user.id:
            return await interaction.response.send_message("⛔ Demande à un autre Fondateur de retirer ton accès.",
                                                           ephemeral=True)
        n = await self.bot.db.change("DELETE FROM dash_access WHERE user_id=?", membre.id)
        self.dash.sessions.drop_user(membre.id)
        if not n:
            return await interaction.response.send_message("Cette personne n'avait pas d'accès.", ephemeral=True)
        await self.dash.audit(interaction.user.id, "accès retiré", f"{membre}")
        await interaction.response.send_message(f"🔒 Accès retiré à {membre.mention}, ses sessions sont coupées.",
                                                ephemeral=True)
        await send_log(interaction.guild, "rapports", log_card(
            "🔒 Accès au tableau de bord retiré", config.COLOR_WARN, membre,
            f"{membre.mention} · par {interaction.user.mention}"))

    @acces.command(name="list", description="Voir qui peut utiliser le tableau de bord")
    async def list_(self, interaction: discord.Interaction):
        if not founder(interaction):
            return await interaction.response.send_message("⛔ Réservé aux Fondateurs.", ephemeral=True)
        lines = []
        for r in await self.bot.db.fetchall("SELECT * FROM dash_access ORDER BY created_at"):
            m = interaction.guild.get_member(r["user_id"])
            state = "✅ 2FA active" if r["totp_ok"] else "⏳ 2FA à faire (`/2fa`)"
            if not m or not dash_level(m):
                state = "⛔ accès suspendu (plus de grade)"
            lines.append(f"<@{r['user_id']}> · {state}")
        await interaction.response.send_message(
            embed=card("🖥️ Accès au tableau de bord", "\n".join(lines) or "Personne pour l'instant."), ephemeral=True)

    @acces.command(name="reset-2fa", description="Effacer le code 2FA de quelqu'un (téléphone perdu)")
    async def reset(self, interaction: discord.Interaction, membre: discord.Member):
        if not founder(interaction):
            return await interaction.response.send_message("⛔ Réservé aux Fondateurs.", ephemeral=True)
        if membre.id == interaction.user.id:             # sinon un compte Discord volé suffirait à contourner la 2FA
            return await interaction.response.send_message(
                "⛔ Pour ta propre 2FA, demande à un autre Fondateur, ou mets ton identifiant Discord dans "
                "`data/reset-2fa.txt` sur le VPS et redémarre le bot.", ephemeral=True)
        n = await self.bot.db.change("UPDATE dash_access SET totp=NULL, totp_ok=0, totp_last=0 WHERE user_id=?",
                                     membre.id)
        self.dash.sessions.drop_user(membre.id)
        await self.dash.audit(interaction.user.id, "2FA réinitialisée", f"{membre}")
        await interaction.response.send_message(
            f"🔄 2FA effacée : {membre.mention} doit refaire `/2fa`." if n else "Cette personne n'a pas d'accès.",
            ephemeral=True)

    # -------------------------------------------------------------- /2fa
    @app_commands.command(name="2fa", description="Configurer ton code de connexion au tableau de bord")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def twofa(self, interaction: discord.Interaction):
        row = await self.bot.db.fetchone("SELECT * FROM dash_access WHERE user_id=?", interaction.user.id)
        if row is None or not dash_level(interaction.user):
            return await interaction.response.send_message(
                "⛔ Tu n'as pas accès au tableau de bord. Un Fondateur peut te l'ouvrir avec `/access add`.",
                ephemeral=True)
        if row["totp_ok"]:
            return await interaction.response.send_message(
                "✅ Ta 2FA est déjà active. Téléphone perdu ? Demande à un Fondateur : `/access reset-2fa`.",
                ephemeral=True)
        secret = new_secret()
        if not await self.bot.db.change("UPDATE dash_access SET totp=?, totp_last=0 WHERE user_id=? AND totp_ok=0",
                                        secret, interaction.user.id):
            return await interaction.response.send_message("✅ Ta 2FA est déjà active.", ephemeral=True)
        key = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
        e = card("🔐 Ton code de connexion",
                 "1. Ouvre **Google Authenticator** (ou Authy, Aegis, 2FAS…) sur ton téléphone.\n"
                 "2. Scanne le QR code ci-dessous, ou entre cette clé à la main :\n"
                 f"||`{key}`||\n"
                 f"3. Va sur {config.DASH_URL or 'le tableau de bord'}, connecte-toi avec Discord et entre le code "
                 "à 6 chiffres.\n\n"
                 "⚠️ Ne montre ce message à personne et ne fais pas de capture.", config.COLOR_WARN)
        kw = {}
        try:
            import segno
            buf = io.BytesIO()
            segno.make(otpauth(secret, interaction.user.name), error="m").save(buf, kind="png", scale=8, border=4)
            kw["file"] = discord.File(io.BytesIO(buf.getvalue()), filename="2fa.png")
        except ImportError:
            pass                                         # bibliothèque absente : la clé écrite suffit
        await interaction.response.send_message(embed=e, ephemeral=True, **kw)


async def setup(bot):
    await bot.add_cog(Dashboard(bot))
