"""Modération automatique et anti-raid.

Chaque message qui enfreint une règle est supprimé, compté comme une infraction
et sanctionné par un mute progressif. Un rapport détaillé part dans 🛡️・rapports-modération
et le membre reçoit l'explication en message privé.
"""
import asyncio
import logging
import re
import time
import unicodedata
from collections import defaultdict, deque
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.utils import fmt_duration, now, role, safe_dm, send_log, staff_level
from core.visuals import ansi, card, log_card, quote

log = logging.getLogger("moonybot.security")
LINK_RE = re.compile(r"(https?://|www\.)\S+", re.I)

# règle : (titre, explication, couleur)
RULES = {
    "flood": ("🌊 Flood", f"{config.SPAM_MAX_MESSAGES} messages ou plus en {config.SPAM_WINDOW} secondes", config.ROSE),
    "repetition": ("🔁 Message répété", f"Le même message envoyé {config.DUPLICATE_MAX} fois en "
                                       f"{config.DUPLICATE_WINDOW} secondes", config.LANTERN),
    "mentions": ("📢 Mentions abusives", f"Plus de {config.MAX_MENTIONS} mentions dans un seul message", config.LANTERN),
    "invitation": ("📣 Publicité", "Invitation vers un autre serveur Discord", config.LANTERN),
    "lien_dangereux": ("☠️ Lien dangereux", "Lien piégé, raccourci ou arnaque", 0x8E0000),
    "langage": ("🤬 Langage interdit", "Insulte ou mot interdit par le règlement", config.ROSE),
    "majuscules": ("🔠 Abus de majuscules", "Message presque entièrement en MAJUSCULES", config.LANTERN),
}

DEFAULT_BAD_WORDS = """# Un mot ou une expression par ligne. Les accents et majuscules sont ignorés.
# Les lignes qui commencent par # sont des commentaires.
# Après modification : /antiraid recharger-mots
connard
connasse
encule
fdp
fils de pute
ntm
nique ta mere
salope
pute
batard
ta gueule
""".strip()


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.translate(str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"}))


class Security(commands.Cog):
    antiraid = app_commands.Group(name="antiraid", description="Protection anti-raid et modération automatique",
                                  default_permissions=discord.Permissions(administrator=True))

    def __init__(self, bot):
        self.bot = bot
        self.msg_times = defaultdict(deque)
        self.last_msgs = defaultdict(deque)
        self.busy: set[int] = set()
        self.joins = deque()
        self.bad_re = self.load_bad_words()
        if not hasattr(bot, "automod_deleted"):
            bot.automod_deleted = set()  # pour que les logs ne doublent pas le rapport
        self.raid_check.start()

    def cog_unload(self):
        self.raid_check.cancel()

    @staticmethod
    def load_bad_words():
        if not config.BAD_WORDS_FILE.exists():
            config.BAD_WORDS_FILE.write_text(DEFAULT_BAD_WORDS + "\n", encoding="utf-8")
        words = [normalize(w.strip()) for w in config.BAD_WORDS_FILE.read_text(encoding="utf-8").splitlines()
                 if w.strip() and not w.startswith("#")]
        if not words:
            return None
        return re.compile(r"(?<![a-z])(" + "|".join(re.escape(w) for w in words) + r")(?![a-z])")

    # -------------------------------------------------------------- détection
    def detect(self, message: discord.Message) -> str | None:
        t = time.monotonic()
        uid = message.author.id
        times = self.msg_times[uid]
        times.append(t)
        while times and t - times[0] > config.SPAM_WINDOW:
            times.popleft()
        if len(times) >= config.SPAM_MAX_MESSAGES:
            times.clear()
            return "flood"
        content = normalize(message.content.strip())
        if content:
            last = self.last_msgs[uid]
            last.append((t, content))
            while last and t - last[0][0] > config.DUPLICATE_WINDOW:
                last.popleft()
            if sum(1 for _, c in last if c == content) >= config.DUPLICATE_MAX:
                last.clear()
                return "repetition"
        if len(set(message.raw_mentions)) + len(message.raw_role_mentions) > config.MAX_MENTIONS \
                or message.mention_everyone:
            return "mentions"
        low = message.content.lower()
        if any(p in low for p in config.INVITE_PATTERNS):
            return "invitation"
        if LINK_RE.search(low) and any(d in low for d in config.DANGEROUS_LINKS):
            return "lien_dangereux"
        if self.bad_re and content and self.bad_re.search(content):
            return "langage"
        letters = [c for c in message.content if c.isalpha()]
        if len(letters) >= config.CAPS_MIN_LETTERS and \
                sum(c.isupper() for c in letters) / len(letters) >= config.CAPS_RATIO:
            return "majuscules"
        return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or message.guild.id != config.GUILD_ID:
            return
        if not isinstance(message.author, discord.Member) or staff_level(message.author) >= 1:
            return
        rule = self.detect(message)
        if rule and message.author.id not in self.busy:
            self.busy.add(message.author.id)
            try:
                await self.punish(message, rule)
            finally:
                self.busy.discard(message.author.id)

    # -------------------------------------------------------------- sanction
    async def streak(self, user_id: int) -> int:
        rows = await self.bot.db.fetchall("SELECT created_at FROM infractions WHERE user_id=? "
                                          "ORDER BY created_at DESC LIMIT 50", user_id)
        count, prev, gap = 0, now(), config.AUTO_RESET_DAYS * 86400
        for r in rows:
            if prev - r["created_at"] > gap:
                break
            count += 1
            prev = r["created_at"]
        return count

    def mark(self, m: discord.Message) -> bool:
        self.bot.automod_deleted.add(m.id)
        if len(self.bot.automod_deleted) > 500:
            self.bot.automod_deleted.clear()
        return True

    async def punish(self, message: discord.Message, rule: str):
        member, ch = message.author, message.channel
        title, explanation, color = RULES[rule]

        deleted = 1
        try:
            if rule == "flood":
                gone = await ch.purge(limit=30, check=lambda m: m.author.id == member.id and self.mark(m),
                                      after=discord.utils.utcnow() - timedelta(seconds=config.SPAM_WINDOW + 5))
                deleted = max(1, len(gone))
            else:
                self.mark(message)
                await message.delete()
        except discord.HTTPException:
            pass

        await self.bot.db.execute(
            "INSERT INTO infractions(user_id, rule, content, channel_id, mute, created_at) VALUES(?,?,?,?,0,?)",
            member.id, rule, message.content[:1000], ch.id, now())
        n = await self.streak(member.id)
        steps = config.AUTO_MUTE_STEPS
        mute = steps[min(n, len(steps)) - 1]
        muted = True
        try:
            await member.timeout(timedelta(seconds=mute), reason=f"Modération automatique : {title}")
        except discord.HTTPException:
            muted = False
        await self.bot.db.execute("UPDATE infractions SET mute=? WHERE id=(SELECT MAX(id) FROM infractions "
                                  "WHERE user_id=?)", mute if muted else 0, member.id)
        mute_txt = fmt_duration(mute) if muted else "impossible (rang trop élevé)"
        next_txt = fmt_duration(steps[min(n + 1, len(steps)) - 1])

        # rapport pour le staff
        e = log_card(f"🛡️ Message supprimé · {title}", color, member, thumbnail=True)
        e.add_field(name="👤 Membre", value=member.mention, inline=True)
        e.add_field(name="📍 Salon", value=ch.mention, inline=True)
        e.add_field(name="🗑️ Supprimé(s)", value=f"{deleted} message(s)", inline=True)
        e.add_field(name="⚖️ Règle enfreinte", value=f"**{title}**\n{explanation}", inline=False)
        e.add_field(name="💬 Contenu", value=quote(message.content, 800), inline=False)
        e.add_field(name="🔇 Sanction", inline=False, value=ansi(
            ("rouge", f"Mute automatique : {mute_txt}"),
            ("jaune", f"Infraction n°{n} (sur {config.AUTO_RESET_DAYS} jours glissants)"),
            ("gris", f"Prochaine infraction : mute {next_txt}")))
        await send_log(message.guild, "rapports", e)

        # explication pour le membre
        dm = card(f"🛡️ Ton message a été supprimé · {message.guild.name}",
                  f"**Raison :** {title} · {explanation}", color)
        dm.add_field(name="💬 Ton message", value=quote(message.content, 500), inline=False)
        if muted:
            dm.add_field(name="🔇 Sanction", value=f"Tu es muet pendant **{mute_txt}**.", inline=False)
        dm.add_field(name="📈 Attention", value=f"C'est ton infraction n°{n}. La prochaine : mute **{next_txt}**.\n"
                                               f"Le compteur repart à zéro après {config.AUTO_RESET_DAYS} jours "
                                               "sans infraction.", inline=False)
        dm.add_field(name="❓ Une erreur ?", value="Ouvre un ticket sur le serveur.", inline=False)
        await safe_dm(member, embed=dm)

        notice = card(None, f"🛡️ {member.mention}, ton message a été supprimé : **{title}**. "
                            f"Mute **{mute_txt}**. Détails en message privé.", color)
        try:
            await ch.send(embed=notice, delete_after=10)
        except discord.HTTPException:
            pass

    # -------------------------------------------------------------- anti-raid
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.guild.id != config.GUILD_ID or member.bot:
            return
        t = time.monotonic()
        self.joins.append(t)
        while self.joins and t - self.joins[0] > config.RAID_WINDOW:
            self.joins.popleft()
        if (discord.utils.utcnow() - member.created_at).days < config.ACCOUNT_SUSPECT_DAYS:
            e = log_card("⚠️ Compte suspect", config.COLOR_WARN, member,
                         f"{member.mention} vient d'arriver avec un compte créé "
                         f"{discord.utils.format_dt(member.created_at, 'R')}.\nGarde un œil sur lui.")
            await send_log(member.guild, "rapports", e)
        if len(self.joins) >= config.RAID_JOINS and await self.bot.db.get_setting("raid_mode") != "1":
            await self.set_raid(member.guild, True, f"{len(self.joins)} arrivées en moins de {config.RAID_WINDOW} s")

    async def set_raid(self, guild: discord.Guild, on: bool, reason: str):
        if on:
            await self.bot.db.set_setting("raid_level", guild.verification_level.value)
            await self.bot.db.set_setting("raid_mode", "1")
            await self.bot.db.set_setting("raid_since", int(time.time()))
            await guild.edit(verification_level=discord.VerificationLevel.highest, reason=f"Anti-raid : {reason}")
            admin = role(guild, "admin")
            e = card("🚨 MODE ANTI-RAID ACTIVÉ", reason, config.COLOR_BAD)
            e.add_field(name="🔒 Mesures", value=ansi(
                ("rouge", "• Vérification du serveur au maximum"),
                ("rouge", "• Bouton du règlement suspendu"),
                ("jaune", f"• Fin automatique dans {config.RAID_AUTO_OFF // 60} min")), inline=False)
            e.add_field(name="🛠️ Couper maintenant", value="`/antiraid desactiver`", inline=False)
            await send_log(guild, "rapports", e, content=admin.mention if admin else None)
        else:
            level = int(await self.bot.db.get_setting("raid_level", 2))
            await self.bot.db.set_setting("raid_mode", "0")
            await guild.edit(verification_level=discord.VerificationLevel(level), reason=f"Anti-raid : {reason}")
            await send_log(guild, "rapports", card("✅ Mode anti-raid désactivé", reason, config.COLOR_OK))

    @tasks.loop(minutes=1)
    async def raid_check(self):
        if await self.bot.db.get_setting("raid_mode") != "1":
            return
        since = int(await self.bot.db.get_setting("raid_since", 0))
        if time.time() - since > config.RAID_AUTO_OFF and self.bot.guild:
            await self.set_raid(self.bot.guild, False, "Fin automatique")

    @raid_check.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @antiraid.command(name="activer", description="Activer le mode anti-raid")
    async def raid_on(self, interaction: discord.Interaction):
        await interaction.response.send_message("🚨 Mode anti-raid activé.", ephemeral=True)
        await self.set_raid(interaction.guild, True, f"Activé par {interaction.user.mention}")

    @antiraid.command(name="desactiver", description="Désactiver le mode anti-raid")
    async def raid_off(self, interaction: discord.Interaction):
        await interaction.response.send_message("✅ Mode anti-raid désactivé.", ephemeral=True)
        await self.set_raid(interaction.guild, False, f"Désactivé par {interaction.user.mention}")

    @antiraid.command(name="recharger-mots", description="Recharger la liste des mots interdits")
    async def reload_words(self, interaction: discord.Interaction):
        self.bad_re = self.load_bad_words()
        await interaction.response.send_message("🔄 Liste des mots interdits rechargée.", ephemeral=True)

    @antiraid.command(name="infractions", description="Voir les infractions automatiques d'un membre")
    async def infractions(self, interaction: discord.Interaction, membre: discord.User):
        rows = await self.bot.db.fetchall("SELECT * FROM infractions WHERE user_id=? ORDER BY id DESC LIMIT 10",
                                          membre.id)
        e = log_card("🛡️ Infractions automatiques", config.COLOR_BAD, membre,
                     f"Série en cours : **{await self.streak(membre.id)}**")
        for r in rows:
            e.add_field(name=f"{RULES.get(r['rule'], (r['rule'],))[0]} · <t:{r['created_at']}:R>",
                        value=f"Mute {fmt_duration(r['mute']) if r['mute'] else '—'}", inline=False)
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Security(bot))
