"""Met le serveur en conformité avec config.LAYOUT à chaque démarrage.

- renomme, crée ou supprime les rôles, catégories et salons
- applique les permissions (qui voit quoi, qui écrit où)
- publie le message de présentation de chaque salon et les panneaux
- n'active que l'anti-spam natif de Discord ; tout le reste passe par MoonyBot

Tout est idempotent : relancer le bot ne crée pas de doublons.
"""
import asyncio
import logging

import discord
from discord.ext import commands

from core import config
from core.texts import intro
from core.utils import category, channel, role
from core.visuals import banner_file

log = logging.getLogger("moonybot.structure")
PURGED_CATEGORIES = {"accueil", "communaute", "guilde", "evenements", "support"}
BASE = discord.Permissions(view_channel=True, send_messages=True, read_message_history=True, add_reactions=True,
                           embed_links=True, attach_files=True, connect=True, speak=True, use_voice_activation=True,
                           change_nickname=True, create_instant_invite=True, use_application_commands=True,
                           send_messages_in_threads=True, create_public_threads=True, use_external_emojis=True,
                           stream=True)
# Sans view_channel : un allié ne voit que les salons qui lui sont ouverts un par un.
ALLY = discord.Permissions(send_messages=True, read_message_history=True, add_reactions=True, embed_links=True,
                           attach_files=True, use_external_emojis=True, send_messages_in_threads=True)


async def post_block(bot, key: str, ch, embeds: list, view=None, banner: str | None = None, pin=False):
    """Publie (ou met à jour) un bloc de messages identifié par `key`."""
    if ch is None:
        return
    msg_id = await bot.db.get_setting(f"msg:{key}")
    if msg_id:
        try:
            msg = await ch.fetch_message(int(msg_id))
            # La bannière est une simple image jointe, affichée en grand au-dessus des cadres.
            # (Une bannière DANS un cadre s'affiche en double dès que Discord modifie le message.)
            if banner:
                f, _ = banner_file(banner)
                if [a.filename for a in msg.attachments] != [f.filename]:
                    await msg.edit(embeds=embeds, attachments=[f], view=view)
                    return msg
            await msg.edit(embeds=embeds, view=view)
            return msg
        except (discord.NotFound, discord.HTTPException):
            pass
    files = [banner_file(banner)[0]] if banner else []
    msg = await ch.send(embeds=embeds, files=files, view=view)
    await bot.db.set_setting(f"msg:{key}", msg.id)
    if pin:
        try:
            await msg.pin()
            await asyncio.sleep(1)
            async for m in ch.history(limit=5, after=msg):   # retire l'avis « a épinglé un message »
                if m.type == discord.MessageType.pins_add and m.author.id == bot.user.id:
                    await m.delete()
        except discord.HTTPException:
            pass
    return msg


class Structure(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.done = False

    @commands.Cog.listener()
    async def on_ready(self):
        if self.done:
            return
        self.done = True
        guild = self.bot.guild
        if guild is None:
            log.error("Le bot n'est pas sur le serveur %s", config.GUILD_ID)
            self.bot.structure_ready.set()
            return
        try:
            await self.sync_roles(guild)
            await self.sync_channels(guild)
            await self.sync_native_automod(guild)
            rebuild = await self.bot.db.get_setting("layout_version") != str(config.LAYOUT_VERSION)
            if rebuild:
                await self.purge_old_messages(guild)
            await self.post_intros(guild, rebuild)
            for cog in self.bot.cogs.values():
                if hasattr(cog, "ensure_panels"):
                    await cog.ensure_panels(guild)
            await self.bot.db.set_setting("layout_version", config.LAYOUT_VERSION)
        except Exception:
            log.exception("Erreur pendant la mise en place du serveur")
        finally:
            self.bot.structure_ready.set()
            log.info("Structure du serveur vérifiée")

    # -------------------------------------------------------------- rôles
    async def sync_roles(self, guild: discord.Guild):
        for old, new in config.ROLE_RENAMES.items():
            r = discord.utils.get(guild.roles, name=old)
            if r and not discord.utils.get(guild.roles, name=new):
                await r.edit(name=new, reason="MoonyBot : nouveau nom")
                log.info("Rôle renommé : %s -> %s", old, new)
        for name in config.ROLES_REMOVED:
            r = discord.utils.get(guild.roles, name=name)
            if r:
                await r.delete(reason="MoonyBot : rôle retiré")
                log.info("Rôle supprimé : %s", name)
        visiteur = role(guild, "nouveau")
        if visiteur and visiteur.permissions != BASE:
            await visiteur.edit(permissions=BASE, colour=discord.Colour(0x95A5A6), reason="Accès communauté")
        if role(guild, "allie") is None:
            await guild.create_role(name=config.ROLES["allie"], colour=discord.Colour(config.MINT), permissions=ALLY,
                                    reason="MoonyBot : rôle des alliés")
            log.info("Rôle créé : %s", config.ROLES["allie"])
        if role(guild, "etoile") is None:
            await self.create_star(guild)
        wanted = [(n, col, ment) for g in config.SELF_ROLES.values() for n, _e, col, ment, _d in g["roles"]]
        wanted += [(n, col, False) for _l, n, col in config.LEVEL_ROLES]
        wanted += [(n, col, False) for n, col in config.GRADES.values()]
        for name, color, mentionable in wanted:
            if discord.utils.get(guild.roles, name=name) is None:
                await guild.create_role(name=name, colour=discord.Colour(color), mentionable=mentionable,
                                        permissions=discord.Permissions.none(), reason="MoonyBot : rôle manquant")
                log.info("Rôle créé : %s", name)

    async def create_star(self, guild: discord.Guild):
        """Rôle sans couleur ni catégorie à part. Il doit rester au-dessus des Administrateurs : sinon, ils
        pourraient se le donner eux-mêmes. S'il ne peut pas être bien placé, il est supprimé."""
        star = None
        try:
            perms = discord.Permissions(administrator=True)
            star = await guild.create_role(name=config.ROLES["etoile"], permissions=perms, hoist=False,
                                           mentionable=False, reason="MoonyBot : rôle manquant")
            roles = [r for r in sorted(await guild.fetch_roles()) if r.id != star.id]
            top = max(r.id in {x.id for x in guild.me.roles} and i for i, r in enumerate(roles))
            names = [r.name for r in roles]
            founder, admin = config.ROLES["fondateur"], config.ROLES["admin"]
            index = min(top, names.index(founder)) if founder in names else top
            if admin in names and names.index(admin) >= index:
                raise RuntimeError("le rôle du bot doit être au-dessus du rôle Administrateur")
            order = roles[:index] + [star] + roles[index:]
            await guild.edit_role_positions({r: i for i, r in enumerate(order[:index + 1]) if i},
                                            reason="MoonyBot : ordre des rôles")
            log.info("Rôle créé : %s", star.name)
        except (discord.HTTPException, RuntimeError) as exc:
            log.error("Rôle %s impossible à créer : %s", config.ROLES["etoile"], exc)
            if star:
                try:
                    await star.delete(reason="MoonyBot : rôle mal placé")
                except discord.HTTPException:
                    log.error("Supprime le rôle %s à la main : il est mal placé.", star.name)

    # -------------------------------------------------------------- permissions
    def overwrites(self, guild, access: str, mode: str, voice: bool):
        R = lambda k: role(guild, k)
        community = [R(k) for k in ("nouveau", "membre", "vip", "booster", "support", "modo", "admin")]
        guild_roles = [R(k) for k in ("membre", "support", "modo", "admin")]
        staff = [R(k) for k in ("support", "modo", "admin")]
        staff_high = [R(k) for k in ("modo", "admin")]
        writers = [R(k) for k in ("nouveau", "membre", "vip", "booster")]

        if mode == "founders":
            access = "founders"
        elif mode == "staff_high":
            access = "staff_high"
        elif mode == "alliance":
            access = "alliance"
        elif mode == "reglement":
            access = "public"
        viewers = {"public": [], "accueil": community + [R("allie")], "community": community,
                   "guild": guild_roles, "staff": staff,
                   "alliance": guild_roles + [R("allie")],
                   "hidden": [], "staff_high": staff_high, "founders": [R("fondateur")]}[access]
        ow = {guild.default_role: discord.PermissionOverwrite(view_channel=(access == "public"))}
        for r in viewers:
            if r:
                ow[r] = discord.PermissionOverwrite(view_channel=True, **({"connect": True} if voice else {}))
        if mode in ("ro", "reglement") and not voice:
            ow[guild.default_role].send_messages = False
            for r in writers:
                if r:
                    ow.setdefault(r, discord.PermissionOverwrite()).send_messages = False
        if mode == "log":
            ow[guild.default_role].send_messages = False
            for r in viewers:
                if r:
                    ow[r].send_messages = False
        ow[guild.me] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                                   manage_messages=True, embed_links=True, attach_files=True,
                                                   read_message_history=True, connect=True)
        return ow

    async def shown(self, key: str) -> bool:
        """Salon affiché ? Ceux de CHANNELS_TOGGLE restent cachés tant que /events show n'a pas été tapé."""
        if key not in config.CHANNELS_TOGGLE:
            return True
        value = await self.bot.db.get_setting(f"salon_affiche:{key}")
        if value is None and key == "giveaways":     # premier passage : ne pas cacher un giveaway en cours
            return await self.bot.db.fetchone("SELECT 1 FROM giveaways WHERE ended=0") is not None
        return value == "1"

    async def toggle(self, guild, keys, on: bool) -> list:
        """Affiche ou cache des salons de CHANNELS_TOGGLE. Renvoie les salons modifiés."""
        done = []
        for _ck, _n, _l, access, chans in config.LAYOUT:
            for key, _name, kind, _o, _t, mode in chans:
                ch = channel(guild, key)
                if key not in keys or ch is None:
                    continue
                await ch.edit(overwrites=self.overwrites(guild, access if on else "hidden", mode, kind == "voice"),
                              reason="MoonyBot : salon affiché" if on else "MoonyBot : salon caché")
                await self.bot.db.set_setting(f"salon_affiche:{key}", int(on))
                done.append(ch)
        return done

    @staticmethod
    def _find(guild, names, kind):
        types = {"category": discord.CategoryChannel, "text": discord.TextChannel, "voice": discord.VoiceChannel}
        for name in names:
            for ch in guild.channels:
                if isinstance(ch, types[kind]) and ch.name == name:
                    return ch
        return None

    async def reorder(self, guild: discord.Guild, cat, ordered):
        """Range les salons d'une catégorie dans l'ordre de LAYOUT (une seule requête)."""
        current = sorted(ordered, key=lambda c: (c.position, c.id))
        if [c.id for c in current] == [c.id for c in ordered]:
            return
        payload = [{"id": c.id, "position": i} for i, c in enumerate(ordered)]
        try:
            await self.bot.http.bulk_channel_update(guild.id, payload, reason="MoonyBot : ordre des salons")
            log.info("Salons réordonnés : %s", cat.name)
        except discord.HTTPException as exc:
            log.warning("Ordre des salons impossible (%s) : %s", cat.name, exc)

    async def sync_channels(self, guild: discord.Guild):
        for name in config.CHANNELS_REMOVED:
            ch = discord.utils.get(guild.channels, name=name)
            if ch:
                await ch.delete(reason="MoonyBot : salon retiré")
                log.info("Salon supprimé : %s", name)

        stats = category(guild, "stats")
        # compteurs visibles seulement après avoir accepté le règlement
        stats_ow = self.overwrites(guild, "accueil", "rw", False)
        for target, ow in stats_ow.items():
            if target != guild.me:
                ow.connect = False
        if stats is None:
            stats = await guild.create_category(config.CATEGORIES["stats"], overwrites=stats_ow)
        for ch in [stats, *stats.voice_channels]:
            if ch.overwrites != stats_ow:
                await ch.edit(overwrites=stats_ow, reason="MoonyBot : mise à jour")
        if stats.position != 0:
            await stats.edit(position=0)

        for pos, (ckey, cname, legacy, access, chans) in enumerate(config.LAYOUT, start=1):
            cat = self._find(guild, [cname] + legacy, "category")
            cat_ow = self.overwrites(guild, access, "rw", False)
            if cat is None:
                cat = await guild.create_category(cname, overwrites=cat_ow, reason="MoonyBot")
                log.info("Catégorie créée : %s", cname)
            elif cat.name != cname or cat.overwrites != cat_ow:
                await cat.edit(name=cname, overwrites=cat_ow, reason="MoonyBot : mise à jour")
            if cat.position != pos:
                await cat.edit(position=pos)

            ordered = []
            for i, (key, name, kind, old_names, topic, mode) in enumerate(chans):
                voice = kind == "voice"
                ow = self.overwrites(guild, access if await self.shown(key) else "hidden", mode, voice)
                ch = self._find(guild, [name] + old_names, kind)
                if ch is None:
                    if voice:
                        ch = await guild.create_voice_channel(name, category=cat, overwrites=ow, reason="MoonyBot")
                    else:
                        ch = await guild.create_text_channel(name, category=cat, overwrites=ow, topic=topic,
                                                             reason="MoonyBot")
                    log.info("Salon créé : %s", name)
                    ordered.append(ch)
                    continue
                ordered.append(ch)
                changes = {}
                if ch.name != name:
                    changes["name"] = name
                if ch.category_id != cat.id:
                    changes["category"] = cat
                if ch.overwrites != ow:
                    changes["overwrites"] = ow
                if not voice and topic and ch.topic != topic:
                    changes["topic"] = topic
                if changes:
                    await ch.edit(**changes, reason="MoonyBot : mise à jour")
                    log.info("Salon mis à jour : %s (%s)", name, ", ".join(changes))
            await self.reorder(guild, cat, ordered)

        tickets = category(guild, "tickets")
        if tickets is None:
            await guild.create_category(config.CATEGORIES["tickets"], overwrites={
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                guild.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True)})
        afk = channel(guild, "afk")
        if afk and guild.afk_channel != afk:
            await guild.edit(afk_channel=afk, afk_timeout=300)

    # -------------------------------------------------------------- AutoMod natif
    async def sync_native_automod(self, guild: discord.Guild):
        rapports = channel(guild, "rapports")
        try:
            rules = await guild.fetch_automod_rules()
        except discord.HTTPException:
            return
        for rule in rules:
            if rule.trigger.type == discord.AutoModRuleTriggerType.spam:
                actions = [discord.AutoModRuleAction(type=discord.AutoModRuleActionType.block_message)]
                if rapports:
                    actions.append(discord.AutoModRuleAction(channel_id=rapports.id))
                current = {a.channel_id for a in rule.actions if a.channel_id}
                if rapports and current != {rapports.id}:
                    await rule.edit(actions=actions, enabled=True, reason="Alertes vers les rapports")
            elif rule.enabled:
                await rule.edit(enabled=False, reason="Remplacé par la modération de MoonyBot")
                log.info("Règle AutoMod native désactivée : %s", rule.name)

    # -------------------------------------------------------------- messages
    async def purge_old_messages(self, guild: discord.Guild):
        """Supprime les anciens messages du bot dans les salons publics avant de republier."""
        names = {name for ck, _n, _l, _a, chans in config.LAYOUT if ck in PURGED_CATEGORIES
                 for _k, name, kind, *_ in chans if kind == "text"}
        for ch in guild.text_channels:
            if ch.name not in names:
                continue
            try:
                await ch.purge(limit=100, check=lambda m: m.author.id == self.bot.user.id, bulk=True)
            except discord.HTTPException:
                async for m in ch.history(limit=100):
                    if m.author.id == self.bot.user.id:
                        await m.delete()
        # On n'oublie QUE les messages des salons purgés (intros publiques et panneaux). Les intros des
        # salons staff/fondateurs restent suivies et seront modifiées sur place, sans doublon.
        public_keys = {k for ck, _n, _l, _a, chans in config.LAYOUT if ck in PURGED_CATEGORIES
                       for k, *_ in chans}
        for row in await self.bot.db.fetchall("SELECT key FROM settings WHERE key LIKE 'msg:%' OR key LIKE 'panel:%'"):
            key = row["key"]
            if key.startswith(("msg:panel:", "panel:")) or key.removeprefix("msg:intro:") in public_keys:
                await self.bot.db.execute("DELETE FROM settings WHERE key=?", key)
        log.info("Anciens messages du bot supprimés")

    async def post_intros(self, guild: discord.Guild, rebuild: bool):
        def m(k):
            c = channel(guild, k)
            return c.mention if c else f"#{config.CHANNELS.get(k, k)}"

        def r(k):
            x = role(guild, k)
            return x.mention if x else k

        for ckey, _n, _l, _a, chans in config.LAYOUT:
            for key, _name, kind, *_ in chans:
                if kind != "text":
                    continue
                spec = intro(key, m, r)
                if spec is None:
                    continue
                banner, embeds = spec
                await post_block(self.bot, f"intro:{key}", channel(guild, key), embeds, banner=banner,
                                 pin=ckey not in PURGED_CATEGORIES)


async def setup(bot):
    await bot.add_cog(Structure(bot))
