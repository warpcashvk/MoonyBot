"""Annuaire de la guilde : pseudo en jeu, rôle en jeu, disponibilités."""
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import embed, now, role

GAME_ROLES = [n for n, *_ in config.SELF_ROLES["jeu"]["roles"]]
DISPO_ROLES = [n for n, *_ in config.SELF_ROLES["dispos"]["roles"]]


class Annuaire(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="profil", description="Enregistrer ton pseudo en jeu dans l'annuaire")
    @app_commands.describe(pseudo="Ton pseudo en jeu", infos="Une courte présentation (facultatif)")
    async def profile(self, interaction: discord.Interaction, pseudo: app_commands.Range[str, 2, 32],
                      infos: app_commands.Range[str, 0, 300] = None):
        lien = await self.bot.db.fetchone("SELECT pseudo FROM grade_links WHERE user_id=?", interaction.user.id)
        if lien and lien["pseudo"].lower() != pseudo.strip().lower():
            return await interaction.response.send_message(
                f"🎮 Ton pseudo validé est **{lien['pseudo']}**. Pour le changer, demande au staff.", ephemeral=True)
        await self.bot.db.execute(
            "INSERT INTO profiles(user_id, pseudo, notes, updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET pseudo=excluded.pseudo, "
            "notes=COALESCE(excluded.notes, notes), updated_at=excluded.updated_at",
            interaction.user.id, pseudo, infos, now())
        await interaction.response.send_message(f"📇 Profil enregistré : **{pseudo}**.", ephemeral=True)

    @app_commands.command(name="membre", description="Voir la fiche d'un membre de la guilde")
    async def member_card(self, interaction: discord.Interaction, membre: discord.Member):
        p = await self.bot.db.fetchone("SELECT * FROM profiles WHERE user_id=?", membre.id)
        x = await self.bot.db.fetchone("SELECT level FROM xp WHERE user_id=?", membre.id)
        names = {r.name for r in membre.roles}
        e = embed(f"📇 {membre.display_name}", membre.mention, membre.colour.value or config.COLOR)
        e.set_thumbnail(url=membre.display_avatar.url)
        e.add_field(name="🎮 Pseudo en jeu", value=p["pseudo"] if p and p["pseudo"] else "non renseigné")
        e.add_field(name="Niveau Discord", value=str(x["level"]) if x else "0")
        e.add_field(name="Statut", value="⚔️ Membre de la guilde" if role(interaction.guild, "membre") in membre.roles
                    else "🌍 Visiteur")
        e.add_field(name="Rôle en jeu", value=", ".join(n for n in GAME_ROLES if n in names) or "non renseigné")
        e.add_field(name="Disponibilités", value=", ".join(n for n in DISPO_ROLES if n in names) or "non renseigné")
        if membre.joined_at:
            e.add_field(name="Sur le serveur depuis", value=discord.utils.format_dt(membre.joined_at, "D"))
        if p and p["notes"]:
            e.add_field(name="Présentation", value=p["notes"], inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(name="annuaire", description="Liste des membres de la guilde et de leurs pseudos")
    async def directory(self, interaction: discord.Interaction):
        membre = role(interaction.guild, "membre")
        members = sorted(membre.members, key=lambda m: m.display_name.lower()) if membre else []
        rows = {r["user_id"]: r["pseudo"] for r in await self.bot.db.fetchall("SELECT user_id, pseudo FROM profiles")}
        lines = [f"• {m.mention} → **{rows.get(m.id) or '?'}**" for m in members]
        pages = ["\n".join(lines[i:i + 25]) for i in range(0, len(lines), 25)] or ["Aucun membre pour l'instant."]
        e = embed(f"📖 Annuaire Moonasty ({len(members)} membres)", pages[0])
        if len(pages) > 1:
            e.set_footer(text=f"Page 1/{len(pages)} · les 25 premiers")
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Annuaire(bot))
