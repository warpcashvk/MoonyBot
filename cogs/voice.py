"""Salons vocaux temporaires : rejoindre ➕・créer-un-vocal crée ton propre salon."""
import discord
from discord.ext import commands

from core import config
from core.utils import channel


class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        """Nettoie les salons temporaires restés vides pendant que le bot était éteint."""
        guild = self.bot.guild
        if guild is None:
            return
        for row in await self.bot.db.fetchall("SELECT channel_id FROM temp_voice"):
            ch = guild.get_channel(row["channel_id"])
            if ch is None or not ch.members:
                if ch:
                    await ch.delete(reason="Salon temporaire vide")
                await self.bot.db.execute("DELETE FROM temp_voice WHERE channel_id=?", row["channel_id"])

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before, after):
        if member.guild.id != config.GUILD_ID or member.bot:
            return
        creator = channel(member.guild, "create_voice")
        if after.channel and creator and after.channel.id == creator.id:
            ch = await member.guild.create_voice_channel(
                f"🔊 Salon de {member.display_name}"[:100], category=creator.category,
                overwrites={**creator.category.overwrites,
                            member: discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True,
                                                                move_members=True, mute_members=True)},
                reason="Salon vocal temporaire")
            await self.bot.db.execute("INSERT OR REPLACE INTO temp_voice VALUES(?,?)", ch.id, member.id)
            try:
                await member.move_to(ch)
            except discord.HTTPException:
                await ch.delete()
                await self.bot.db.execute("DELETE FROM temp_voice WHERE channel_id=?", ch.id)
        if before.channel and before.channel != after.channel and not before.channel.members:
            row = await self.bot.db.fetchone("SELECT 1 FROM temp_voice WHERE channel_id=?", before.channel.id)
            if row:
                await before.channel.delete(reason="Salon temporaire vide")
                await self.bot.db.execute("DELETE FROM temp_voice WHERE channel_id=?", before.channel.id)


async def setup(bot):
    await bot.add_cog(Voice(bot))
