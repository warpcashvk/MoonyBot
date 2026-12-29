"""Journal du serveur, réparti en 3 salons clairs.

🕓・historique-messages   messages modifiés ou supprimés
👥・arrivées-départs      arrivées, départs, rôles et pseudos
🛡️・rapports-modération  bannissements, salons, rôles et actions des administrateurs
"""
import discord
from discord.ext import commands

from core import config
from core.utils import send_log
from core.visuals import ansi, log_card, quote

AUDIT_ACTIONS = {
    discord.AuditLogAction.guild_update: "⚙️ Paramètres du serveur modifiés",
    discord.AuditLogAction.bot_add: "🤖 Bot ajouté",
    discord.AuditLogAction.webhook_create: "🪝 Webhook créé",
    discord.AuditLogAction.webhook_delete: "🪝 Webhook supprimé",
    discord.AuditLogAction.integration_create: "🔌 Intégration ajoutée",
    discord.AuditLogAction.integration_delete: "🔌 Intégration supprimée",
    discord.AuditLogAction.member_prune: "🧹 Purge de membres inactifs",
    discord.AuditLogAction.emoji_create: "😀 Émoji ajouté",
    discord.AuditLogAction.emoji_delete: "😀 Émoji supprimé",
    discord.AuditLogAction.automod_rule_create: "🛡️ Règle AutoMod créée",
    discord.AuditLogAction.automod_rule_update: "🛡️ Règle AutoMod modifiée",
    discord.AuditLogAction.automod_rule_delete: "🛡️ Règle AutoMod supprimée",
    discord.AuditLogAction.overwrite_update: "🔐 Permissions d'un salon modifiées",
    discord.AuditLogAction.overwrite_create: "🔐 Permissions d'un salon ajoutées",
    discord.AuditLogAction.overwrite_delete: "🔐 Permissions d'un salon retirées",
}
QUIET_CATEGORIES = {config.CATEGORIES["tickets"], config.CATEGORIES["stats"]}


def ours(guild) -> bool:
    return guild is not None and guild.id == config.GUILD_ID


def quiet(ch) -> bool:
    """Salons gérés automatiquement (tickets, compteurs, vocaux temporaires) : on ne les journalise pas."""
    cat = getattr(ch, "category", None)
    return (cat is not None and cat.name in QUIET_CATEGORIES) or ch.name.startswith("🔊 Salon de ")


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        if not hasattr(bot, "automod_deleted"):
            bot.automod_deleted = set()

    # -------------------------------------------------------------- 🕓 historique
    @commands.Cog.listener()
    async def on_message_delete(self, m: discord.Message):
        if not ours(m.guild) or m.author.bot:
            return
        if m.id in self.bot.automod_deleted:
            self.bot.automod_deleted.discard(m.id)
            return
        e = log_card("🗑️ Message supprimé", config.COLOR_BAD, m.author)
        e.add_field(name="👤 Auteur", value=m.author.mention, inline=True)
        e.add_field(name="📍 Salon", value=m.channel.mention, inline=True)
        e.add_field(name="🕐 Envoyé", value=discord.utils.format_dt(m.created_at, "R"), inline=True)
        e.add_field(name="💬 Contenu", value=quote(m.content or "(message vide)", 900), inline=False)
        if m.attachments:
            e.add_field(name="📎 Fichiers", value="\n".join(a.filename for a in m.attachments)[:1000], inline=False)
        await send_log(m.guild, "historique", e)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages):
        if not messages or not ours(messages[0].guild):
            return
        humans = [m for m in messages if not m.author.bot and m.id not in self.bot.automod_deleted]
        self.bot.automod_deleted.difference_update(m.id for m in messages)
        if not humans:
            return
        authors = {}
        for m in humans:
            authors[m.author.mention] = authors.get(m.author.mention, 0) + 1
        e = log_card("🧹 Suppression groupée", config.COLOR_GREY,
                     description=f"**{len(messages)}** messages effacés d'un coup dans {messages[0].channel.mention}.")
        e.add_field(name="👥 Auteurs", value="\n".join(f"{a} · {n} message(s)" for a, n in authors.items())[:1000],
                    inline=False)
        await send_log(messages[0].guild, "historique", e)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not ours(before.guild) or before.author.bot or before.content == after.content:
            return
        e = log_card("✏️ Message modifié", config.COLOR_WARN, before.author,
                     f"{before.author.mention} dans {before.channel.mention} · [aller au message]({after.jump_url})")
        e.add_field(name="⬅️ Avant", value=quote(before.content or "(vide)", 900), inline=False)
        e.add_field(name="➡️ Après", value=quote(after.content or "(vide)", 900), inline=False)
        await send_log(before.guild, "historique", e)

    # -------------------------------------------------------------- 👥 arrivées et départs
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if not ours(member.guild):
            return
        e = log_card("📥 Nouvelle arrivée", config.COLOR_OK, member, thumbnail=True)
        e.add_field(name="👤 Membre", value=member.mention, inline=True)
        e.add_field(name="🎂 Compte créé", value=discord.utils.format_dt(member.created_at, "R"), inline=True)
        e.add_field(name="📊 Membres", value=str(member.guild.member_count), inline=True)
        await send_log(member.guild, "arrivees", e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if not ours(member.guild):
            return
        roles = ", ".join(r.name for r in reversed(member.roles[1:])) or "aucun"
        e = log_card("📤 Départ", config.COLOR_GREY, member, thumbnail=True)
        e.add_field(name="👤 Membre", value=f"{member.mention} · `{member}`", inline=True)
        if member.joined_at:
            e.add_field(name="📅 Arrivé", value=discord.utils.format_dt(member.joined_at, "R"), inline=True)
        e.add_field(name="📊 Membres", value=str(member.guild.member_count), inline=True)
        e.add_field(name="🎭 Rôles qu'il avait", value=roles[:1000], inline=False)
        await send_log(member.guild, "arrivees", e)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if not ours(after.guild):
            return
        added = [r for r in after.roles if r not in before.roles]
        removed = [r for r in before.roles if r not in after.roles]
        if added or removed:
            lines = [("vert", f"+ {r.name}") for r in added] + [("rouge", f"- {r.name}") for r in removed]
            e = log_card("🎭 Rôles modifiés", config.COLOR_PURPLE, after, f"{after.mention}\n" + ansi(*lines))
            await send_log(after.guild, "arrivees", e)
        if before.nick != after.nick:
            e = log_card("🏷️ Pseudo modifié", config.COLOR_INFO, after, ansi(
                ("gris", f"Avant : {before.nick or before.name}"), ("cyan", f"Après : {after.nick or after.name}")))
            await send_log(after.guild, "arrivees", e)

    # -------------------------------------------------------------- 🛡️ rapports
    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        if ours(guild):
            await send_log(guild, "rapports", log_card("🔨 Membre banni", config.ROSE, user,
                                                       f"{user.mention} a été banni du serveur.", thumbnail=True))

    @commands.Cog.listener()
    async def on_member_unban(self, guild, user):
        if ours(guild):
            await send_log(guild, "rapports", log_card("🔓 Bannissement levé", config.COLOR_OK, user,
                                                       f"{user.mention} peut de nouveau rejoindre le serveur."))

    @commands.Cog.listener()
    async def on_guild_channel_create(self, ch):
        if ours(ch.guild) and not quiet(ch):
            await send_log(ch.guild, "rapports", log_card("➕ Salon créé", config.COLOR_OK,
                                                          description=f"{ch.mention} · `{ch.name}`"))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, ch):
        if ours(ch.guild) and not quiet(ch):
            await send_log(ch.guild, "rapports", log_card("➖ Salon supprimé", config.COLOR_BAD,
                                                          description=f"`{ch.name}`"))

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        if ours(after.guild) and before.name != after.name and not quiet(after):
            await send_log(after.guild, "rapports", log_card("✏️ Salon renommé", config.COLOR_INFO, description=ansi(
                ("gris", f"Avant : {before.name}"), ("cyan", f"Après : {after.name}"))))

    @commands.Cog.listener()
    async def on_guild_role_create(self, r):
        if ours(r.guild):
            await send_log(r.guild, "rapports", log_card("➕ Rôle créé", config.COLOR_OK, description=r.mention))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, r):
        if ours(r.guild):
            await send_log(r.guild, "rapports", log_card("➖ Rôle supprimé", config.COLOR_BAD,
                                                         description=f"`{r.name}`"))

    @commands.Cog.listener()
    async def on_guild_role_update(self, before, after):
        if not ours(after.guild):
            return
        lines = []
        if before.name != after.name:
            lines += [("gris", f"Nom avant : {before.name}"), ("cyan", f"Nom après : {after.name}")]
        if before.permissions != after.permissions:
            lines += [("vert", f"+ {p}") for p, v in after.permissions if v and not getattr(before.permissions, p)]
            lines += [("rouge", f"- {p}") for p, v in before.permissions if v and not getattr(after.permissions, p)]
        if lines:
            await send_log(after.guild, "rapports", log_card("🛠️ Rôle modifié", config.COLOR_WARN,
                                                             description=f"{after.mention}\n" + ansi(*lines[:40])))

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry):
        if not ours(entry.guild) or entry.action not in AUDIT_ACTIONS or entry.user_id == self.bot.user.id:
            return
        target = getattr(entry.target, "mention", None) or getattr(entry.target, "name", None) or str(entry.target)
        e = log_card(AUDIT_ACTIONS[entry.action], config.COLOR_PURPLE)
        e.add_field(name="👤 Par", value=f"<@{entry.user_id}>" if entry.user_id else "inconnu", inline=True)
        e.add_field(name="🎯 Cible", value=str(target)[:1000], inline=True)
        if entry.reason:
            e.add_field(name="📝 Raison", value=entry.reason[:1000], inline=False)
        await send_log(entry.guild, "rapports", e)


async def setup(bot):
    await bot.add_cog(Logs(bot))
