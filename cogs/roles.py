"""Rôles à choisir soi-même par bouton (salon 🎭・rôles)."""
import discord
from discord.ext import commands

from core import config
from core.utils import channel, role
from core.visuals import card

STYLES = {"notifications": discord.ButtonStyle.primary, "jeu": discord.ButtonStyle.success,
          "dispos": discord.ButtonStyle.secondary}


class RoleButton(discord.ui.Button):
    def __init__(self, group: str, index: int, name: str, emoji: str):
        label = name.split(" ", 1)[1] if " " in name else name
        super().__init__(label=label, emoji=emoji, style=STYLES[group], custom_id=f"selfrole:{group}:{index}")
        self.role_name = name

    async def callback(self, interaction: discord.Interaction):
        member, guild = interaction.user, interaction.guild
        if role(guild, "membre") not in member.roles and role(guild, "nouveau") not in member.roles:
            return await interaction.response.send_message(
                embed=card("📜 Une étape avant", f"Accepte d'abord le règlement dans "
                                                f"{channel(guild, 'reglement').mention}.", config.COLOR_WARN),
                ephemeral=True)
        r = discord.utils.get(guild.roles, name=self.role_name)
        if r is None:
            return await interaction.response.send_message("Ce rôle n'existe plus, préviens le staff.", ephemeral=True)
        if r in member.roles:
            await member.remove_roles(r, reason="Rôle retiré par le membre")
            e = card("➖ Rôle retiré", f"Tu n'as plus le rôle **{r.name}**.", config.COLOR_GREY)
        else:
            await member.add_roles(r, reason="Rôle choisi par le membre")
            e = card("➕ Rôle ajouté", f"Tu as maintenant le rôle **{r.name}** !", config.COLOR_OK)
        mine = [x.name for x in member.roles if any(x.name == n for g in config.SELF_ROLES.values()
                                                    for n, *_ in g["roles"])]
        e.set_footer(text="Tes rôles : " + (", ".join(mine) if mine else "aucun"))
        await interaction.response.send_message(embed=e, ephemeral=True)


class RoleGroupView(discord.ui.View):
    def __init__(self, group: str):
        super().__init__(timeout=None)
        for i, (name, emoji, *_r) in enumerate(config.SELF_ROLES[group]["roles"]):
            self.add_item(RoleButton(group, i, name, emoji))


class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        for group in config.SELF_ROLES:
            bot.add_view(RoleGroupView(group))

    async def ensure_panels(self, guild):
        from cogs.structure import post_block
        ch = channel(guild, "roles")
        for group, spec in config.SELF_ROLES.items():
            lines = "\n".join(f"{emoji} **{name.split(' ', 1)[1]}** · {desc}"
                              for name, emoji, _c, _m, desc in spec["roles"])
            e = card(spec["title"], f"{spec['description']}\n\n{lines}", spec["color"])
            await post_block(self.bot, f"panel:roles:{group}", ch, [e], RoleGroupView(group))


async def setup(bot):
    await bot.add_cog(Roles(bot))
