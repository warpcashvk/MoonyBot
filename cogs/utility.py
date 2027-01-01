"""Utilitaires : infos, annonces, sondages, giveaways, statistiques et sauvegardes."""
import datetime as dt
import io
import json
import logging
import random
import shutil
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.db import DB_PATH
from core.utils import category, channel, embed, fmt_duration, now, parse_duration, role, send_log, staff_level
from core.visuals import card

log = logging.getLogger("moonybot.utility")
PARIS = ZoneInfo(config.TIMEZONE)
GW_COLOR = config.PINK


def staff_only(min_key="support"):
    async def predicate(interaction):
        return staff_level(interaction.user) >= config.STAFF_LEVELS[min_key]

    def deco(func):
        func = app_commands.check(predicate)(func)
        return app_commands.default_permissions(moderate_members=True)(func)
    return deco


# ------------------------------------------------------------------ giveaways
class GiveawayView(discord.ui.View):
    def __init__(self, cog, count: int = 0):
        super().__init__(timeout=None)
        self.cog = cog
        self.join.label = f"Participer · {count}"

    @discord.ui.button(emoji="🎉", label="Participer", style=discord.ButtonStyle.success, custom_id="gw:join")
    async def join(self, interaction, _b):
        await self.cog.toggle_entry(interaction)


class Utility(commands.Cog):
    giveaway = app_commands.Group(name="giveaway", description="Gérer les giveaways",
                                  default_permissions=discord.Permissions(moderate_members=True))

    events = app_commands.Group(name="events", description="Afficher ou cacher les salons événements et giveaways",
                                default_permissions=discord.Permissions(administrator=True))
    EVENT_CHOICES = [app_commands.Choice(name="📅 Événements", value="evenements"),
                     app_commands.Choice(name="🎁 Giveaways", value="giveaways")]

    def __init__(self, bot):
        self.bot = bot
        bot.add_view(GiveawayView(self))
        self.giveaway_loop.start()
        self.stats_loop.start()
        self.daily_backup.start()

    def cog_unload(self):
        for loop in (self.giveaway_loop, self.stats_loop, self.daily_backup):
            loop.cancel()

    # -------------------------------------------------------------- infos
    @app_commands.command(name="ping", description="Vérifier que le bot répond")
    async def ping(self, interaction: discord.Interaction):
        ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(embed=card("Pong !", f"Je réponds en **{ms} ms**.", config.COLOR_OK,
                                                           pose="salut"), ephemeral=True)

    @app_commands.command(name="aide", description="Liste des commandes de MoonyBot")
    async def help(self, interaction: discord.Interaction):
        e = card("📖 Les commandes de MoonyBot", "Tape `/` dans un salon pour voir les commandes et leurs options.",
                 config.COLOR, pose="salut")
        e.add_field(name="🌙 Pour tout le monde", inline=False, value=(
            "`/niveau` `/classement` · ton niveau et le classement\n"
            "`/option` · être mentionné ou non à chaque niveau\n"
            "`/profil` `/membre` `/annuaire` · l'annuaire de la guilde\n"
            "`/signaler` · prévenir le staff d'un problème\n"
            "`/infos-serveur` `/infos-membre` `/avatar` `/ping`\n"
            "Clic droit sur un message → **Applications → Signaler ce message**"))
        if staff_level(interaction.user) >= 1:
            e.add_field(name="🛡️ Support", inline=False, value=(
                "`/warn` `/warnings` `/timeout` `/untimeout` `/note` `/notes` `/slowmode` `/poll`"))
            e.add_field(name="⚔️ Modérateurs", inline=False, value=(
                "`/unwarn` `/kick` `/ban` `/tempban` `/unban` `/purge` "
                "`/lock` `/unlock` `/announce` `/giveaway`\n"
                "`/grade voir` `/grade lier` `/grade delier` · grades de la guilde en jeu"))
            e.add_field(name="👑 Administrateurs", inline=False, value=(
                "`/guilde add` · ajouter quelqu'un à la guilde avec son pseudo en jeu\n"
                "`/clear-warnings` `/xp` `/antiraid` `/backup` `/stats`"))
            e.add_field(name="🎟️ Tickets", inline=False, value="`/ticket add` `/ticket remove` `/ticket close`")
        if staff_level(interaction.user) >= config.STAFF_LEVELS["fondateur"]:
            e.add_field(name="🔒 Fondateurs", inline=False, value=(
                "`/restart` · redémarrer et mettre à jour le bot\n"
                "`/events show` `/events hide` · afficher ou cacher événements et giveaways\n"
                "`/market` · veille des prix\n`/access` · accès au tableau de bord"))
        await interaction.response.send_message(embed=e, ephemeral=True)

    @app_commands.command(name="infos-serveur", description="Informations sur le serveur")
    async def server_info(self, interaction: discord.Interaction):
        g = interaction.guild
        membre = role(g, "membre")
        e = card(f"🌙 {g.name}", None, config.COLOR, thumbnail=g.icon.url if g.icon else None)
        e.add_field(name="👥 Membres", value=str(sum(1 for m in g.members if not m.bot)))
        e.add_field(name="⚔️ Guilde", value=str(len(membre.members)) if membre else "?")
        e.add_field(name="🚀 Boosts", value=str(g.premium_subscription_count))
        e.add_field(name="💬 Salons", value=f"{len(g.text_channels)} écrits · {len(g.voice_channels)} vocaux")
        e.add_field(name="🎭 Rôles", value=str(len(g.roles)))
        e.add_field(name="📅 Créé", value=discord.utils.format_dt(g.created_at, "D"))
        await interaction.response.send_message(embed=e)

    @app_commands.command(name="infos-membre", description="Informations sur un membre")
    async def member_info(self, interaction: discord.Interaction, membre: discord.Member = None):
        m = membre or interaction.user
        e = card(f"👤 {m.display_name}", f"{m.mention} · `@{m.name}`", m.colour.value or config.COLOR,
                 thumbnail=m.display_avatar.url)
        e.add_field(name="🎂 Compte créé", value=discord.utils.format_dt(m.created_at, "D"))
        e.add_field(name="📥 Arrivé", value=discord.utils.format_dt(m.joined_at, "D") if m.joined_at else "?")
        roles = [r.mention for r in reversed(m.roles[1:])]
        e.add_field(name=f"🎭 Rôles ({len(roles)})", value=" ".join(roles)[:1024] or "aucun", inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(name="avatar", description="Afficher l'avatar d'un membre")
    async def avatar(self, interaction: discord.Interaction, membre: discord.Member = None):
        m = membre or interaction.user
        e = card(f"🖼️ Avatar de {m.display_name}", f"[Ouvrir en grand]({m.display_avatar.url})",
                 m.colour.value or config.COLOR)
        e.set_image(url=m.display_avatar.url)
        await interaction.response.send_message(embed=e)

    # -------------------------------------------------------------- annonces et sondages
    PINGS = [app_commands.Choice(name=n, value=v) for n, v in (
        ("Aucun", "none"), ("🔔 Annonces", "🔔 Annonces"), ("📅 Événements", "📅 Événements"),
        ("🎁 Giveaways", "🎁 Giveaways"), ("👤 Membre", "👤 Membre"), ("@everyone", "everyone"))]

    def _ping(self, guild, value):
        if value == "everyone":
            return "@everyone", discord.AllowedMentions(everyone=True)
        r = discord.utils.get(guild.roles, name=value)
        return (r.mention, discord.AllowedMentions(roles=[r])) if r else (None, discord.AllowedMentions.none())

    @app_commands.command(name="announce", description="Publier une annonce mise en forme")
    @app_commands.describe(message="Texte de l'annonce (\\n pour aller à la ligne)",
                           couleur="Couleur de l'annonce")
    @app_commands.choices(ping=PINGS, couleur=[app_commands.Choice(name=n, value=v) for n, v in (
        ("🔵 Bleu Moonasty", config.COLOR), ("🟢 Vert", config.COLOR_OK), ("🟡 Jaune", config.COLOR_WARN),
        ("🔴 Rouge", config.COLOR_BAD), ("🟣 Violet", config.COLOR_PURPLE), ("🩷 Rose", GW_COLOR))])
    @staff_only("modo")
    async def announce(self, interaction: discord.Interaction, titre: str, message: str,
                       salon: discord.TextChannel = None, ping: app_commands.Choice[str] = None,
                       image: discord.Attachment = None, couleur: app_commands.Choice[int] = None):
        salon = salon or channel(interaction.guild, "annonces")
        e = card(f"📢 {titre}", message.replace("\\n", "\n"), couleur.value if couleur else config.COLOR,
                 footer=f"Annonce de {interaction.user.display_name} • Moonasty")
        e.timestamp = discord.utils.utcnow()
        if image:
            e.set_image(url=image.url)
        content, allowed = self._ping(interaction.guild, ping.value) if ping else (None, None)
        await salon.send(content=content, embed=e, allowed_mentions=allowed)
        await interaction.response.send_message(f"📢 Annonce publiée dans {salon.mention}.", ephemeral=True)

    @app_commands.command(name="poll", description="Créer un sondage (réponses séparées par ;)")
    @app_commands.describe(reponses="Ex. : Oui;Non;Peut-être (2 à 10)", duree_heures="Durée en heures (1 à 768)",
                           salon="Salon du sondage (par défaut : événements)")
    @app_commands.choices(ping=PINGS)
    @staff_only("support")
    async def poll(self, interaction: discord.Interaction, question: str, reponses: str,
                   duree_heures: app_commands.Range[int, 1, 768] = 24, choix_multiple: bool = False,
                   salon: discord.TextChannel = None, ping: app_commands.Choice[str] = None):
        answers = [a.strip() for a in reponses.split(";") if a.strip()]
        if not 2 <= len(answers) <= 10:
            return await interaction.response.send_message("Il faut entre 2 et 10 réponses.", ephemeral=True)
        p = discord.Poll(question=question[:300], duration=dt.timedelta(hours=duree_heures), multiple=choix_multiple)
        for a in answers:
            p.add_answer(text=a[:55])
        ch = salon or channel(interaction.guild, "evenements")
        if await self.hidden(interaction, ch):
            return
        content, allowed = self._ping(interaction.guild, ping.value) if ping else (None, None)
        await ch.send(content=content, poll=p, allowed_mentions=allowed)
        await interaction.response.send_message(f"📊 Sondage publié dans {ch.mention}.", ephemeral=True)

    # -------------------------------------------------------------- salons événements et giveaways
    async def hidden(self, interaction: discord.Interaction, ch) -> bool:
        """Prévient et renvoie True si `ch` est caché : personne n'y verrait le message."""
        for key in config.CHANNELS_TOGGLE:
            if ch == channel(interaction.guild, key) and not await self.bot.get_cog("Structure").shown(key):
                await interaction.response.send_message(
                    f"🙈 {ch.mention} est caché en ce moment. Un Fondateur doit d'abord taper `/events show`.",
                    ephemeral=True)
                return True
        return False

    async def switch(self, interaction: discord.Interaction, salon, on: bool):
        if staff_level(interaction.user) < config.STAFF_LEVELS["fondateur"]:
            return await interaction.response.send_message("⛔ Réservé aux Fondateurs.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        keys = [salon.value] if salon else config.CHANNELS_TOGGLE
        done = await self.bot.get_cog("Structure").toggle(interaction.guild, keys, on)
        names = " et ".join(ch.mention for ch in done) or "Aucun salon trouvé"
        await interaction.followup.send(f"👁️ Affiché : {names}" if on else f"🙈 Caché : {names}", ephemeral=True)

    @events.command(name="show", description="Afficher les salons événements et giveaways")
    @app_commands.describe(salon="Un seul des deux (par défaut : les deux)")
    @app_commands.choices(salon=EVENT_CHOICES)
    async def events_show(self, interaction: discord.Interaction, salon: app_commands.Choice[str] = None):
        await self.switch(interaction, salon, True)

    @events.command(name="hide", description="Cacher les salons événements et giveaways")
    @app_commands.describe(salon="Un seul des deux (par défaut : les deux)")
    @app_commands.choices(salon=EVENT_CHOICES)
    async def events_hide(self, interaction: discord.Interaction, salon: app_commands.Choice[str] = None):
        await self.switch(interaction, salon, False)

    # -------------------------------------------------------------- giveaways
    @giveaway.command(name="start", description="Lancer un giveaway")
    @app_commands.describe(duree="Ex. : 30m, 2h, 3j", gagnants="Nombre de gagnants",
                           guilde_seulement="Réserver aux membres de la guilde")
    async def gw_start(self, interaction: discord.Interaction, prix: str, duree: str,
                       gagnants: app_commands.Range[int, 1, 20] = 1, salon: discord.TextChannel = None,
                       guilde_seulement: bool = False):
        if staff_level(interaction.user) < config.STAFF_LEVELS["modo"]:
            return await interaction.response.send_message("⛔ Réservé aux Modérateurs.", ephemeral=True)
        seconds = parse_duration(duree)
        if not seconds:
            return await interaction.response.send_message("Durée invalide. Ex. : 30m, 2h, 3j.", ephemeral=True)
        salon = salon or channel(interaction.guild, "giveaways")
        if await self.hidden(interaction, salon):
            return
        ends = now() + seconds
        e = self.gw_embed(prix, gagnants, ends, interaction.user, guild_only=guilde_seulement)
        r = discord.utils.get(interaction.guild.roles, name="🎁 Giveaways")
        msg = await salon.send(content=r.mention if r else None, embed=e, view=GiveawayView(self),
                               allowed_mentions=discord.AllowedMentions(roles=True))
        await self.bot.db.execute("INSERT INTO giveaways(message_id, channel_id, prize, winners, ends_at, host_id) "
                                  "VALUES(?,?,?,?,?,?)", msg.id, salon.id, prix, gagnants, ends, interaction.user.id)
        if guilde_seulement:
            await self.bot.db.set_setting(f"gw_guild:{msg.id}", "1")
        await interaction.response.send_message(f"🎁 Giveaway lancé dans {salon.mention} pour "
                                                f"{fmt_duration(seconds)}.", ephemeral=True)

    @staticmethod
    def gw_embed(prize, winners, ends, host, result=None, guild_only=False):
        host_txt = host.mention if hasattr(host, "mention") else f"<@{host}>"
        if result is None:
            e = card(prize, f"Fin {f'<t:{ends}:R>'}, le <t:{ends}:f>.\n"
                            f"**{winners}** gagnant{'s' if winners > 1 else ''} · organisé par {host_txt}"
                            + ("\n**Réservé aux membres de la guilde**" if guild_only else "")
                            + "\n### Clique sur 🎉 pour participer\n-# Clique encore pour te retirer.",
                     GW_COLOR, pose="fete", over="Giveaway en cours")
        else:
            e = card(prize, f"{result}\n-# Organisé par {host_txt}", config.COLOR_GREY, over="Giveaway terminé",
                     pose="dodo")
        return e

    async def toggle_entry(self, interaction: discord.Interaction):
        mid = interaction.message.id
        gw = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE message_id=?", mid)
        if gw is None or gw["ended"]:
            return await interaction.response.send_message("Ce giveaway est terminé.", ephemeral=True)
        user, guild = interaction.user, interaction.guild
        if await self.bot.db.get_setting(f"gw_guild:{mid}") == "1":
            if role(guild, "membre") not in user.roles:
                return await interaction.response.send_message("🔒 Réservé aux membres de la guilde.", ephemeral=True)
        elif role(guild, "membre") not in user.roles and role(guild, "nouveau") not in user.roles:
            return await interaction.response.send_message("📜 Accepte d'abord le règlement.", ephemeral=True)
        exists = await self.bot.db.fetchone("SELECT 1 FROM giveaway_entries WHERE message_id=? AND user_id=?",
                                            mid, user.id)
        if exists:
            await self.bot.db.execute("DELETE FROM giveaway_entries WHERE message_id=? AND user_id=?", mid, user.id)
            e = card("➖ Participation retirée", "Tu ne participes plus à ce giveaway.", config.COLOR_GREY)
        else:
            await self.bot.db.execute("INSERT INTO giveaway_entries VALUES(?,?)", mid, user.id)
            e = card("🎉 C'est noté !", f"Tu participes au giveaway **{gw['prize']}**. Bonne chance !", GW_COLOR, pose="fete")
        n = (await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM giveaway_entries WHERE message_id=?", mid))["n"]
        await interaction.response.edit_message(view=GiveawayView(self, n))
        await interaction.followup.send(embed=e, ephemeral=True)

    async def end_giveaway(self, gw, reroll=False):
        guild = self.bot.guild
        ch = guild.get_channel(gw["channel_id"])
        rows = await self.bot.db.fetchall("SELECT user_id FROM giveaway_entries WHERE message_id=?", gw["message_id"])
        ids = [r["user_id"] for r in rows if guild.get_member(r["user_id"])]
        winners = random.sample(ids, min(gw["winners"], len(ids)))
        await self.bot.db.execute("UPDATE giveaways SET ended=1 WHERE message_id=?", gw["message_id"])
        mentions = ", ".join(f"<@{w}>" for w in winners)
        if ch is None:
            return winners
        try:
            msg = await ch.fetch_message(gw["message_id"])
            result = (f"🏆 **Gagnant(s) :** {mentions}\n👥 {len(ids)} participant(s)" if winners
                      else "😢 Aucun participant, pas de gagnant cette fois.")
            await msg.edit(embed=self.gw_embed(gw["prize"], gw["winners"], gw["ends_at"], gw["host_id"], result),
                           view=None)
        except discord.NotFound:
            msg = None
        if winners:
            word = "🔄 Nouveau tirage !" if reroll else "🎉 Félicitations !"
            e = card(word, f"{mentions} remporte **{gw['prize']}** !\nContacte <@{gw['host_id']}> pour récupérer ton "
                           "lot.", GW_COLOR, pose="fete", over="Giveaway")
            await ch.send(content=mentions, embed=e, reference=msg if msg else None)
        return winners

    @tasks.loop(seconds=30)
    async def giveaway_loop(self):
        if self.bot.guild is None:
            return
        for gw in await self.bot.db.fetchall("SELECT * FROM giveaways WHERE ended=0 AND ends_at<=?", now()):
            await self.end_giveaway(gw)

    @giveaway.command(name="end", description="Terminer un giveaway maintenant")
    async def gw_end(self, interaction: discord.Interaction, message_id: str):
        gw = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE message_id=? AND ended=0", int(message_id))
        if gw is None:
            return await interaction.response.send_message("Giveaway en cours introuvable.", ephemeral=True)
        await interaction.response.send_message("Giveaway terminé.", ephemeral=True)
        await self.end_giveaway(gw)

    @giveaway.command(name="reroll", description="Tirer de nouveaux gagnants")
    async def gw_reroll(self, interaction: discord.Interaction, message_id: str):
        gw = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE message_id=? AND ended=1", int(message_id))
        if gw is None:
            return await interaction.response.send_message("Giveaway terminé introuvable.", ephemeral=True)
        await interaction.response.send_message("Nouveau tirage effectué.", ephemeral=True)
        await self.end_giveaway(gw, reroll=True)

    # -------------------------------------------------------------- statistiques
    @tasks.loop(minutes=10)
    async def stats_loop(self):
        await self.bot.structure_ready.wait()
        guild = self.bot.guild
        cat = category(guild, "stats")
        if guild is None or cat is None:
            return
        membre = role(guild, "membre")
        wanted = {
            "stat:members": f"👥 Membres : {sum(1 for m in guild.members if not m.bot)}",
            "stat:guild": f"⚔️ Guilde : {len(membre.members) if membre else 0}",
        }
        for key, name in wanted.items():
            cid = await self.bot.db.get_setting(key)
            ch = guild.get_channel(int(cid)) if cid else None
            if ch is None:
                ch = await guild.create_voice_channel(name, category=cat, reason="Statistiques")
                await self.bot.db.set_setting(key, ch.id)
            elif ch.name != name:
                await ch.edit(name=name)

    @stats_loop.before_loop
    async def _wait_stats(self):
        await self.bot.wait_until_ready()

    async def stats_embed(self, days=7):
        guild = self.bot.guild
        rows = await self.bot.db.fetchall("SELECT * FROM daily_stats ORDER BY day DESC LIMIT ?", days)
        e = embed(f"📊 Statistiques ({days} derniers jours)")
        e.add_field(name="Membres", value=str(sum(1 for m in guild.members if not m.bot)))
        membre = role(guild, "membre")
        e.add_field(name="Guilde", value=str(len(membre.members) if membre else 0))
        e.add_field(name="Tickets ouverts", value=str((await self.bot.db.fetchone(
            "SELECT COUNT(*) AS n FROM tickets WHERE status!='fermé'"))["n"]))
        lines = [f"`{r['day']}` · 📥 {r['joins']} · 📤 {r['leaves']} · 💬 {r['messages']}" for r in rows]
        e.add_field(name="Jour · arrivées · départs · messages", value="\n".join(lines) or "Pas encore de données",
                    inline=False)
        return e

    @app_commands.command(name="stats", description="Statistiques du serveur")
    @staff_only("admin")
    async def stats(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=await self.stats_embed(), ephemeral=True)

    # -------------------------------------------------------------- sauvegardes
    def snapshot(self, guild: discord.Guild) -> dict:
        def ow(ch):
            return [{"cible": t.name, "autorise": p.pair()[0].value, "refuse": p.pair()[1].value}
                    for t, p in ch.overwrites.items()]
        return {
            "serveur": guild.name, "date": dt.datetime.now(PARIS).isoformat(),
            "roles": [{"nom": r.name, "couleur": r.colour.value, "permissions": r.permissions.value,
                       "position": r.position, "affiche": r.hoist, "mentionnable": r.mentionable}
                      for r in guild.roles if not r.managed],
            "categories": [{"nom": c.name, "position": c.position, "permissions": ow(c),
                            "salons": [{"nom": s.name, "type": str(s.type), "sujet": getattr(s, "topic", None),
                                        "permissions": ow(s)} for s in c.channels]}
                           for c in guild.categories],
        }

    def backup(self, guild) -> tuple[str, bytes]:
        stamp = dt.datetime.now(PARIS).strftime("%Y-%m-%d_%H-%M")
        data = json.dumps(self.snapshot(guild), ensure_ascii=False, indent=2).encode()
        (config.BACKUP_DIR / f"structure_{stamp}.json").write_bytes(data)
        shutil.copy2(DB_PATH, config.BACKUP_DIR / f"moonybot_{stamp}.db")
        files = sorted(config.BACKUP_DIR.glob("*"), key=lambda p: p.stat().st_mtime)
        for old in files[:-28]:  # garde environ 14 sauvegardes de chaque type
            old.unlink(missing_ok=True)
        return f"structure_{stamp}.json", data

    @app_commands.command(name="backup", description="Sauvegarder la configuration du serveur et la base du bot")
    @staff_only("admin")
    async def save(self, interaction: discord.Interaction):
        name, data = self.backup(interaction.guild)
        await interaction.response.send_message("💾 Sauvegarde effectuée (copie aussi gardée sur le PC).",
                                                file=discord.File(io.BytesIO(data), filename=name), ephemeral=True)

    # -------------------------------------------------------------- redémarrage
    @app_commands.command(name="restart", description="Redémarrer le bot et récupérer la dernière version du code")
    @staff_only("fondateur")
    async def restart(self, interaction: discord.Interaction):
        if self.bot.restart:
            return await interaction.response.send_message("⏳ Le redémarrage est déjà en cours.", ephemeral=True)
        self.bot.restart = True
        try:
            await interaction.response.send_message("🔄 Je redémarre, de retour dans moins d'une minute.", ephemeral=True)
            await send_log(interaction.guild, "rapports", card(
                "🔄 Redémarrage du bot", f"Demandé par {interaction.user.mention}.", config.COLOR_INFO))
        except discord.HTTPException:
            pass
        log.info("Redémarrage demandé par %s", interaction.user)
        await self.bot.close()

    @tasks.loop(time=dt.time(hour=4, minute=0, tzinfo=PARIS))
    async def daily_backup(self):
        if self.bot.guild:
            self.backup(self.bot.guild)
            log.info("Sauvegarde quotidienne effectuée")

    @daily_backup.before_loop
    async def _wait_backup(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Utility(bot))
