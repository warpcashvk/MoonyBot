"""Niveaux et expérience : XP par message et en vocal, rôles de palier, classement."""
import asyncio
import random

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.utils import channel, embed, now, today
from core.visuals import ansi, card


def progress_bar(value: int, total: int, size: int = 10) -> str:
    """Barre en emojis : les caractères █ et ░ n'ont pas la même hauteur dans les blocs de code de Discord."""
    filled = int(size * value / total) if total else 0
    return "🟦" * filled + "⬛" * (size - filled)


def ping_key(user_id: int) -> str:
    return f"option:mention_niveau:{user_id}"


class OptionView(discord.ui.View):
    """Réglages personnels de /option (message visible seulement par la personne)."""

    def __init__(self, cog, on: bool):
        super().__init__(timeout=600)
        self.cog, self.on = cog, on
        self.toggle.label = "Ne plus me mentionner" if on else "Me mentionner"
        self.toggle.emoji = "🔕" if on else "🔔"
        self.toggle.style = discord.ButtonStyle.secondary if on else discord.ButtonStyle.success

    @discord.ui.button(label="Me mentionner")
    async def toggle(self, interaction: discord.Interaction, _b):
        on = not self.on
        await self.cog.bot.db.set_setting(ping_key(interaction.user.id), int(on))
        await interaction.response.edit_message(embed=self.cog.option_card(interaction.guild, on),
                                                view=OptionView(self.cog, on))


class Levels(commands.Cog):
    xp_group = app_commands.Group(name="xp", description="Gérer l'expérience",
                                  default_permissions=discord.Permissions(administrator=True))

    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()
        self.voice_xp.start()

    def cog_unload(self):
        self.voice_xp.cancel()

    async def give_xp(self, member: discord.Member, amount: int, message_count: int = 0):
        # Un seul calcul d'XP à la fois : sinon un message et le gain vocal lus en même temps
        # s'écrasent et le niveau peut reculer.
        async with self.lock:
            await self._give_xp(member, amount, message_count)

    async def _give_xp(self, member: discord.Member, amount: int, message_count: int = 0):
        row = await self.bot.db.fetchone("SELECT * FROM xp WHERE user_id=?", member.id)
        if message_count and row and now() - row["last_msg"] < config.XP_COOLDOWN:
            await self.bot.db.execute("UPDATE xp SET messages=messages+1 WHERE user_id=?", member.id)
            return
        xp, level = (row["xp"], row["level"]) if row else (0, 0)
        xp = max(0, xp + amount)
        new_level = level
        while xp >= config.xp_for_next(new_level):
            xp -= config.xp_for_next(new_level)
            new_level += 1
        await self.bot.db.execute(
            "INSERT INTO xp(user_id, xp, level, messages, last_msg) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET xp=excluded.xp, level=excluded.level, "
            "messages=messages+?, last_msg=CASE WHEN ?>0 THEN excluded.last_msg ELSE last_msg END",
            member.id, xp, new_level, message_count, now(), message_count, message_count)
        if new_level > level:
            await self.level_up(member, new_level)

    async def level_up(self, member: discord.Member, level: int):
        new_role = await self.sync_level_role(member, level)
        ch = channel(member.guild, "commandes")
        if ch:
            e = card("🎉 Niveau supérieur !", f"{member.mention} passe au **niveau {level}** !",
                     new_role.colour.value if new_role and new_role.colour.value else config.COLOR_PURPLE,
                     thumbnail=member.display_avatar.url)
            if new_role:
                e.add_field(name="🏅 Nouveau rang", value=ansi(("jaune", new_role.name)), inline=False)
            nxt = next(((lv, n) for lv, n, _ in config.LEVEL_ROLES if lv > level), None)
            if nxt:
                e.set_footer(text=f"Prochain rang : {nxt[1]} au niveau {nxt[0]} • Moonasty")
            # Pas de mention, sauf pour ceux qui l'ont demandée avec /option.
            if await self.wants_ping(member.id):
                await ch.send(content=member.mention, embed=e,
                              allowed_mentions=discord.AllowedMentions(users=[member]))
            else:
                await ch.send(embed=e, silent=True)

    async def wants_ping(self, user_id: int) -> bool:
        return await self.bot.db.get_setting(ping_key(user_id)) == "1"

    @staticmethod
    def option_card(guild: discord.Guild, on: bool) -> discord.Embed:
        e = card("⚙️ Tes options", None, config.COLOR)
        e.add_field(name="📈 Montées de niveau", inline=False,
                    value="🔔 **Activé** : tu es mentionné quand tu passes un niveau." if on else
                          "🔕 **Désactivé** : tu montes de niveau sans être mentionné.")
        roles = channel(guild, "roles")
        if roles:
            e.add_field(name="📢 Annonces, giveaways et événements", inline=False,
                        value=f"Ces notifications se choisissent dans {roles.mention}.")
        return e

    async def sync_level_role(self, member: discord.Member, level: int):
        """Donne le rôle de palier le plus haut atteint et retire les autres."""
        reached = [name for lvl, name, _ in config.LEVEL_ROLES if level >= lvl]
        target = discord.utils.get(member.guild.roles, name=reached[-1]) if reached else None
        all_level = {name for _, name, _ in config.LEVEL_ROLES}
        to_remove = [r for r in member.roles if r.name in all_level and r != target]
        if to_remove:
            await member.remove_roles(*to_remove, reason="Changement de rang")
        if target and target not in member.roles:
            await member.add_roles(target, reason=f"Niveau {level}")
            return target
        return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or message.guild.id != config.GUILD_ID:
            return
        await self.bot.db.bump_stat(today(), "messages")
        await self.give_xp(message.author, random.randint(config.XP_MIN, config.XP_MAX), message_count=1)

    @tasks.loop(minutes=1)
    async def voice_xp(self):
        guild = self.bot.guild
        if guild is None:
            return
        for vc in guild.voice_channels:
            if guild.afk_channel and vc.id == guild.afk_channel.id:
                continue
            humans = [m for m in vc.members if not m.bot]
            if len(humans) < 2:
                continue
            for m in humans:
                v = m.voice
                if v and not (v.self_mute or v.self_deaf or v.mute or v.deaf):
                    await self.give_xp(m, config.XP_VOICE_PER_MIN)

    @voice_xp.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    # -------------------------------------------------------------- commandes
    @app_commands.command(name="niveau", description="Voir ton niveau ou celui d'un membre")
    async def level(self, interaction: discord.Interaction, membre: discord.Member = None):
        membre = membre or interaction.user
        row = await self.bot.db.fetchone("SELECT * FROM xp WHERE user_id=?", membre.id)
        xp, lvl, msgs = (row["xp"], row["level"], row["messages"]) if row else (0, 0, 0)
        rank_row = await self.bot.db.fetchone(
            "SELECT COUNT(*)+1 AS r FROM xp WHERE level>? OR (level=? AND xp>?)", lvl, lvl, xp)
        need = config.xp_for_next(lvl)
        e = card(f"📈 Niveau de {membre.display_name}", None, membre.colour.value or config.COLOR_PURPLE,
                 thumbnail=membre.display_avatar.url)
        e.add_field(name="⭐ Niveau", value=f"**{lvl}**")
        e.add_field(name="🏆 Classement", value=f"#{rank_row['r']}")
        e.add_field(name="💬 Messages", value=str(msgs))
        e.add_field(name=f"Progression : {xp} / {need} XP", inline=False,
                    value=f"{progress_bar(xp, need)} **{int(100 * xp / need) if need else 0} %**")
        nxt = next(((l, n) for l, n, _ in config.LEVEL_ROLES if l > lvl), None)
        if nxt:
            e.set_footer(text=f"Prochain rang : {nxt[1]} au niveau {nxt[0]}")
        await interaction.response.send_message(embed=e)

    @app_commands.command(name="option", description="Choisir si tu veux être mentionné à chaque niveau")
    async def option(self, interaction: discord.Interaction):
        on = await self.wants_ping(interaction.user.id)
        await interaction.response.send_message(embed=self.option_card(interaction.guild, on),
                                                view=OptionView(self, on), ephemeral=True)

    @app_commands.command(name="classement", description="Top 10 des membres les plus actifs")
    async def leaderboard(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall("SELECT * FROM xp ORDER BY level DESC, xp DESC LIMIT 10")
        medals = ["🥇", "🥈", "🥉"] + [f"`{i}.`" for i in range(4, 11)]
        lines = [f"{medals[i]} <@{r['user_id']}> · niveau **{r['level']}** ({r['messages']} messages)"
                 for i, r in enumerate(rows)]
        await interaction.response.send_message(embed=embed("🏆 Classement Moonasty",
                                                            "\n".join(lines) or "Personne pour l'instant."))

    @xp_group.command(name="add", description="Ajouter de l'XP à un membre")
    async def xp_add(self, interaction: discord.Interaction, membre: discord.Member, montant: int):
        await self.give_xp(membre, montant)
        await interaction.response.send_message(f"➕ {montant} XP pour {membre.mention}.", ephemeral=True)

    @xp_group.command(name="reset", description="Remettre à zéro le niveau d'un membre")
    async def xp_reset(self, interaction: discord.Interaction, membre: discord.Member):
        await self.bot.db.execute("DELETE FROM xp WHERE user_id=?", membre.id)
        await self.sync_level_role(membre, 0)
        await interaction.response.send_message(f"🔄 Niveau de {membre.mention} remis à zéro.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Levels(bot))
