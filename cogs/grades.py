"""Grades de la guilde en jeu, recopiés en rôles Discord.

L'API VikingCraft donne le grade de chaque joueur de la guilde, mais aucun compte Discord. Le pseudo de /profil est
déclaré sans preuve : le staff valide donc une fois le lien entre un compte et un pseudo, en acceptant une candidature,
avec /guilde add, avec /grade ou depuis le tableau de bord. Sans ce lien, personne n'entre dans la guilde.
Ces rôles n'ont aucune permission, et l'accès à LA GUILDE reste géré par le rôle 👤 Membre.
Si l'API ne répond pas ou donne une liste incomplète, aucun rôle ne bouge.
"""
import asyncio
import json
import logging
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from core import config
from core.utils import Refus, embed, grade_texte, now, propre, role, send_log, staff_level
from core.visuals import log_card

log = logging.getLogger("moonybot.grades")
ERREURS = (aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError, AttributeError)
ENTETES = {"User-Agent": "MoonyBot (bot Discord de guilde)", "Accept": "application/json"}
URL = f"{config.MARKET_API}/module/guild/guilds/{config.GUILDE_ID}"
ROLES_GRADES = {name for name, _c in config.GRADES.values()}
INDISPONIBLE = "⏳ VikingCraft ne répond pas pour l'instant, aucun rôle n'a bougé. Réessaie dans quelques minutes."


def lire(data: dict) -> dict[str, tuple[str, str]]:
    """{pseudo en minuscules: (pseudo, grade)}. ValueError si la liste est vide ou incomplète."""
    membres = data["data"]["members"]
    joueurs = {m["player"].lower(): (m["player"], m["role"].replace("’", "'")) for m in membres["list"]}
    if not joueurs or len(joueurs) != membres["count"]:
        raise ValueError("liste des membres incomplète")
    return joueurs


def est_chef(member: discord.Member) -> bool:
    return member.id == member.guild.owner_id or role(member.guild, "fondateur") in member.roles


def page(lignes: list[str], limite: int = 1000) -> str:
    texte = ""
    for i, ligne in enumerate(lignes):
        if len(texte) + len(ligne) > limite:
            return texte + f"… et {len(lignes) - i} de plus"
        texte += ligne + "\n"
    return texte


class ValiderSelect(discord.ui.Select):
    def __init__(self, cog, attente):
        self.cog, self.pseudos = cog, {str(m.id): pseudo for m, pseudo in attente[:25]}
        super().__init__(placeholder="Valider des pseudos…", min_values=1, max_values=len(self.pseudos), options=[
            discord.SelectOption(label=pseudo[:100], description=f"{m.display_name} (@{m.name})"[:100], value=str(m.id))
            for m, pseudo in attente[:25]])

    async def callback(self, interaction: discord.Interaction):
        if staff_level(interaction.user) < config.STAFF_LEVELS["modo"]:
            return await interaction.response.send_message("⛔ Réservé aux Modérateurs et au-dessus.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        lignes = []
        for uid in self.values:
            m = interaction.guild.get_member(int(uid))
            lignes.append(await self.cog.lier(m, self.pseudos[uid], interaction.user) if m
                          else "⚠️ Cette personne a quitté le Discord.")
        await interaction.edit_original_response(view=None)
        await interaction.followup.send(page(lignes, 1900), ephemeral=True)


class Grades(commands.Cog):
    grade = app_commands.Group(name="grade", description="Grades de la guilde en jeu",
                               default_permissions=discord.Permissions(moderate_members=True))
    guilde = app_commands.Group(name="guilde", description="Gérer la guilde",
                                default_permissions=discord.Permissions(administrator=True))

    def __init__(self, bot):
        self.bot = bot
        self.verrou = asyncio.Lock()
        self.boucle.start()

    def cog_unload(self):
        self.boucle.cancel()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if staff_level(interaction.user) >= config.STAFF_LEVELS["modo"]:
            return True
        await interaction.response.send_message("⛔ Réservé aux Modérateurs et au-dessus.", ephemeral=True)
        return False

    async def joueurs(self) -> dict[str, tuple[str, str]]:
        async with aiohttp.ClientSession(headers=ENTETES, timeout=aiohttp.ClientTimeout(total=20)) as http:
            async with http.get(URL) as r:
                r.raise_for_status()
                return lire(await r.json())

    # -------------------------------------------------------------- synchronisation
    async def appliquer(self, member: discord.Member, grade: str | None):
        """Met le rôle du grade et retire les autres. None : aucun grade."""
        name = config.GRADES[grade][0] if grade else None
        if grade == "Chef" and not est_chef(member):
            log.warning("Grade Chef refusé à %s : réservé au Fondateur", member.id)
            name = None
        cible = discord.utils.get(member.guild.roles, name=name) if name else None
        if name and cible is None:
            return log.warning("Rôle introuvable : %s", name)
        trop = [r for r in member.roles if r.name in ROLES_GRADES and r != cible]
        if trop:
            await member.remove_roles(*trop, reason="Grade en jeu")
        if cible and cible not in member.roles:
            await member.add_roles(cible, reason="Grade en jeu")

    async def synchro(self, guild: discord.Guild) -> dict[str, tuple[str, str]]:
        async with self.verrou:
            joueurs = await self.joueurs()
            liens = {r["user_id"]: r for r in await self.bot.db.fetchall("SELECT * FROM grade_links")}
            acces = {role(guild, "membre"), role(guild, "nouveau")} - {None}
            for m in list(guild.members):
                lien = liens.get(m.id)
                if m.bot or (lien is None and not any(r.name in ROLES_GRADES for r in m.roles)):
                    continue
                joueur = joueurs.get(lien["pseudo"].lower()) if lien else None
                grade = joueur[1] if joueur else None
                if grade and grade not in config.GRADES:
                    log.warning("Grade inconnu, rôle laissé tel quel : %s", grade)
                    continue
                if not acces & set(m.roles):        # règlement pas encore accepté
                    grade = None
                try:
                    await self.appliquer(m, grade)
                except discord.HTTPException as exc:
                    log.warning("Grade impossible à changer pour %s : %s", m.id, exc)
                if lien and bool(lien["parti"]) == bool(joueur):
                    await self.bot.db.execute("UPDATE grade_links SET parti=? WHERE user_id=?", int(not joueur), m.id)
                    if not joueur:
                        await send_log(guild, "rapports", log_card(
                            "🚪 Plus dans la guilde en jeu", config.COLOR_WARN, m,
                            f"{m.mention} (**{propre(lien['pseudo'])}**) n'est plus dans la guilde sur VikingCraft, "
                            "ou a changé de pseudo. Son grade est retiré.\nSon accès à LA GUILDE n'a pas changé : "
                            "retire-le depuis le tableau de bord si besoin."))
            await self.signaler(guild, joueurs)
            return joueurs

    async def en_attente(self, guild: discord.Guild, joueurs) -> list[tuple[discord.Member, str]]:
        """Pseudos déclarés qui sont dans la guilde en jeu, mais pas encore validés."""
        liens = await self.bot.db.fetchall("SELECT * FROM grade_links")
        pris, lies = {r["pseudo"].lower() for r in liens}, {r["user_id"] for r in liens}
        out = []
        for r in await self.bot.db.fetchall("SELECT user_id, pseudo FROM profiles WHERE pseudo IS NOT NULL "
                                            "AND user_id NOT IN (SELECT user_id FROM applications "
                                            "WHERE status='en attente')"):
            cle, m = r["pseudo"].strip().lower(), guild.get_member(r["user_id"])
            if m and m.id not in lies and cle in joueurs and cle not in pris:
                out.append((m, joueurs[cle][0]))
        return out

    async def signaler(self, guild: discord.Guild, joueurs):
        """Prévient le staff une seule fois pour chaque pseudo à valider."""
        attente = await self.en_attente(guild, joueurs)
        vus = set(json.loads(await self.bot.db.get_setting("grades_signales", "[]")))
        cles = {f"{m.id}:{pseudo.lower()}" for m, pseudo in attente}
        neufs = [(m, p) for m, p in attente if f"{m.id}:{p.lower()}" not in vus]
        if neufs:
            e = embed("🎖️ Pseudos à valider", page([f"• {m.mention} dit être **{propre(p)}**" for m, p in neufs], 3500)
                      + "\nVérifie que c'est bien la bonne personne, puis tape `/grade voir`.", config.COLOR_WARN)
            if await send_log(guild, "rapports", e) is None:
                return
        if cles != vus:
            await self.bot.db.set_setting("grades_signales", json.dumps(sorted(cles)))

    @tasks.loop(minutes=config.GRADES_MINUTES)
    async def boucle(self):
        if self.bot.guild is None:
            return
        try:
            await self.synchro(self.bot.guild)
        except ERREURS as exc:
            log.warning("Grades reportés : %s", type(exc).__name__)
        except Exception:                           # une erreur imprévue ne doit pas arrêter la boucle
            log.exception("Erreur pendant la synchronisation des grades")

    @boucle.before_loop
    async def _attend(self):
        await self.bot.wait_until_ready()
        await self.bot.structure_ready.wait()

    # -------------------------------------------------------------- commandes
    async def chercher(self, pseudo: str) -> tuple[str, str | None]:
        """(pseudo exact, grade), ou (pseudo exact, None) pour un joueur VikingCraft hors de la guilde."""
        joueur = (await self.joueurs()).get(pseudo.lower())
        if joueur:
            return joueur
        async with aiohttp.ClientSession(headers=ENTETES, timeout=aiohttp.ClientTimeout(total=20)) as http:
            async with http.get(f"{config.MARKET_API}/module/playerinfo/players/{pseudo}") as r:
                if r.status == 404:
                    raise Refus(f"⚠️ VikingCraft ne connaît aucun joueur **{propre(pseudo)}**. Vérifie l'orthographe.")
                r.raise_for_status()
                return (await r.json())["data"]["player"], None

    async def verifier(self, member: discord.Member | None, pseudo: str) -> tuple[str, str | None]:
        """Contrôle un pseudo sans rien enregistrer. Si VikingCraft ne répond pas, il est gardé tel quel : le grade
        viendra au prochain passage."""
        pseudo = pseudo.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", pseudo):
            raise Refus("⚠️ Il faut le pseudo Minecraft exact : 3 à 16 lettres, chiffres ou _.")
        try:
            nom, grade = await self.chercher(pseudo)
        except ERREURS:
            nom, grade = pseudo, None
        uid = member.id if member else 0
        lien = await self.bot.db.fetchone("SELECT user_id FROM grade_links WHERE pseudo=? AND user_id!=?", nom, uid)
        if lien and self.bot.guild.get_member(lien["user_id"]):
            raise Refus(f"⚠️ **{propre(nom)}** est déjà lié à un autre compte Discord. Le staff peut le libérer avec "
                        "`/grade delier`.")
        if grade == "Chef" and not (member and est_chef(member)):
            raise Refus(f"⛔ **{propre(nom)}** est le Chef de la guilde : ce pseudo est réservé au Fondateur.")
        return nom, grade

    async def relier(self, member: discord.Member, pseudo: str, par: int) -> tuple[str, str | None]:
        """Enregistre le lien entre un compte et un pseudo, validé par `par`, puis met le grade."""
        nom, grade = await self.verifier(member, pseudo)
        await self.bot.db.execute("DELETE FROM grade_links WHERE pseudo=? AND user_id!=?", nom, member.id)
        await self.bot.db.execute(
            "INSERT INTO grade_links(user_id, pseudo, par, created_at, parti) VALUES(?,?,?,?,?) ON CONFLICT(user_id) "
            "DO UPDATE SET pseudo=excluded.pseudo, par=excluded.par, created_at=excluded.created_at, "
            "parti=excluded.parti", member.id, nom, par, now(), int(grade is None))
        await self.bot.db.execute(
            "INSERT INTO profiles(user_id, pseudo, updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
            "pseudo=excluded.pseudo, updated_at=excluded.updated_at", member.id, nom, now())
        await send_log(member.guild, "rapports", log_card(
            "🎖️ Pseudo validé", config.COLOR_OK, member,
            f"{member.mention} est **{propre(nom)}** · {grade_texte(grade)} · validé par <@{par}>"))
        await self.rafraichir(member.guild)
        return nom, grade

    async def rafraichir(self, guild: discord.Guild):
        try:
            await self.synchro(guild)
        except (*ERREURS, discord.HTTPException) as exc:
            log.warning("Grades reportés : %s", type(exc).__name__)

    async def est_lie(self, user_id: int) -> bool:
        return await self.bot.db.fetchone("SELECT 1 FROM grade_links WHERE user_id=?", user_id) is not None

    async def lier(self, member: discord.Member, pseudo: str, par: discord.Member) -> str:
        if member.bot:
            return "⚠️ Un bot n'a pas de grade."
        try:
            nom, grade = await self.relier(member, pseudo, par.id)
        except Refus as exc:
            return str(exc)
        if not {role(member.guild, "membre"), role(member.guild, "nouveau")} & set(member.roles):
            return f"✅ {member.mention} est lié à **{propre(nom)}**. Son grade arrivera quand le règlement sera accepté."
        return f"✅ {member.mention} est lié à **{propre(nom)}** · {grade_texte(grade)}"

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        """👤 Membre donné à la main dans Discord : le pseudo manque, le staff est prévenu."""
        membre = role(after.guild, "membre")
        if (after.guild.id == config.GUILD_ID and membre in after.roles and membre not in before.roles
                and not await self.est_lie(after.id)):
            await send_log(after.guild, "rapports", log_card(
                "⚠️ Membre sans pseudo en jeu", config.COLOR_WARN, after,
                f"{after.mention} a reçu le rôle Membre à la main, sans pseudo en jeu. Tape `/guilde add` pour le relier."))

    @guilde.command(name="add", description="Ajouter quelqu'un à la guilde avec son pseudo en jeu")
    @app_commands.describe(membre="Son compte Discord", pseudo="Son pseudo exact sur VikingCraft")
    async def cmd_add(self, interaction: discord.Interaction, membre: discord.Member,
                      pseudo: app_commands.Range[str, 3, 16]):
        if staff_level(interaction.user) < config.STAFF_LEVELS["admin"]:
            return await interaction.response.send_message("⛔ Réservé aux Administrateurs et au-dessus.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        _ok, msg = await self.bot.get_cog("Onboarding").add_member(membre, pseudo, interaction.user)
        await interaction.followup.send(msg, ephemeral=True)

    @grade.command(name="lier", description="Valider le pseudo en jeu d'un membre et lui donner son grade")
    @app_commands.describe(membre="Son compte Discord", pseudo="Son pseudo exact sur VikingCraft")
    async def cmd_lier(self, interaction: discord.Interaction, membre: discord.Member,
                       pseudo: app_commands.Range[str, 2, 32]):
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(await self.lier(membre, pseudo, interaction.user), ephemeral=True)

    @grade.command(name="delier", description="Retirer le lien entre un membre et son pseudo en jeu")
    async def cmd_delier(self, interaction: discord.Interaction, membre: discord.Member):
        await interaction.response.defer(ephemeral=True)
        async with self.verrou:
            n = await self.bot.db.change("DELETE FROM grade_links WHERE user_id=?", membre.id)
            await self.appliquer(membre, None)
        if n:
            await send_log(interaction.guild, "rapports", log_card(
                "🎖️ Pseudo délié", config.COLOR_WARN, membre,
                f"{membre.mention} n'a plus de grade · par {interaction.user.mention}"))
        await interaction.followup.send(f"✅ {membre.mention} n'est plus lié à un pseudo." if n else
                                        f"{membre.mention} n'était lié à aucun pseudo.", ephemeral=True)

    @grade.command(name="voir", description="Voir les grades de la guilde et valider les pseudos en attente")
    async def cmd_voir(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            joueurs = await self.synchro(interaction.guild)
        except ERREURS:
            return await interaction.followup.send(INDISPONIBLE, ephemeral=True)
        liens = {r["pseudo"].lower(): r["user_id"] for r in await self.bot.db.fetchall("SELECT * FROM grade_links")}
        attente = await self.en_attente(interaction.guild, joueurs)
        e = embed(f"🎖️ Grades de la guilde ({len(joueurs)} joueurs)")
        for grade, (name, _c) in config.GRADES.items():
            lignes = [f"• **{propre(p)}** → " + (f"<@{liens[k]}>" if k in liens else "pas lié")
                      for k, (p, g) in joueurs.items() if g == grade]
            if lignes:
                e.add_field(name=name, value=page(lignes, 700), inline=False)
        if attente:
            e.add_field(name="⏳ À valider", inline=False,
                        value=page([f"• {m.mention} dit être **{propre(p)}**" for m, p in attente], 700))
        else:
            e.set_footer(text="Pour lier quelqu'un : /grade lier")
        vue = discord.utils.MISSING
        if attente:
            vue = discord.ui.View(timeout=600)
            vue.add_item(ValiderSelect(self, attente))
        await interaction.followup.send(embed=e, view=vue, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Grades(bot))
