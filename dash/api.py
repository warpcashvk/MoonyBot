"""Données et actions du tableau de bord. Chaque action applique les mêmes règles que les commandes Discord."""
import asyncio
import datetime as dt
import json
import re
from zoneinfo import ZoneInfo

import discord
from aiohttp import web

from core import config
from core.sanctions import add_warn, log_sanction, notify
from core.utils import (can_sanction, channel, embed, fmt_duration, now, parse_duration, role, send_log, today,
                        user_line)
from core.visuals import card, log_card

from . import messages, settings
from .auth import dash_level
from .server import ApiError, Me, route

PARIS = ZoneInfo(config.TIMEZONE)
LEVEL_NAMES = {1: "Support", 2: "Modérateur", 3: "Administrateur", 4: "Fondateur", 5: "Propriétaire"}
# salons de journal : on n'y publie et on n'y modifie rien depuis le site
LOG_CHANNELS = {config.CHANNELS[k] for k in ("rapports", "arrivees", "historique", "archives_tickets", "statistiques",
                                             "candidatures_staff", "signalements", "notes")}
ARCHIVE_DIR = config.ARCHIVE_DIR
ARCHIVE_CSP = "sandbox; default-src 'none'; img-src https:; style-src 'unsafe-inline'; frame-ancestors 'self'"
WARN_SPOOF = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# ---------------------------------------------------------------- outils
def snowflake(v) -> int:
    try:
        n = int(str(v))
    except ValueError:
        n = 0
    if not 0 < n < 2 ** 63:
        raise ApiError(400, "Identifiant invalide.")
    return n


def text(data: dict, key: str, limit: int, required: str = "") -> str:
    v = data.get(key) or ""
    if not isinstance(v, str):
        raise ApiError(400, "Texte attendu.")
    v = WARN_SPOOF.sub("", v).strip()
    if required and not v:
        raise ApiError(400, required)
    if len(v) > limit:
        raise ApiError(400, f"Texte trop long ({limit} caractères maximum).")
    return v


def get_member(me: Me, uid) -> discord.Member:
    m = me.guild.get_member(snowflake(uid))
    if m is None:
        raise ApiError(404, "Cette personne n'est plus sur le serveur.")
    return m


def who(me: Me, uid) -> dict | None:
    if not uid:
        return None
    u = me.guild.get_member(uid) or me.bot.get_user(uid)
    return {"id": str(uid), "name": u.display_name if u else "Compte inconnu", "tag": u.name if u else str(uid),
            "avatar": u.display_avatar.replace(size=64).url if u else ""}


def brief(m: discord.Member) -> dict:
    names = {r.name for r in m.roles}
    grade = next((config.ROLES[k] for k in config.STAFF_LEVELS if config.ROLES[k] in names), "")
    return {"id": str(m.id), "name": m.display_name, "tag": m.name, "avatar": m.display_avatar.replace(size=64).url,
            "guild": config.ROLES["membre"] in names, "visitor": config.ROLES["nouveau"] in names, "staff": grade,
            "timeout": bool(m.is_timed_out()), "joined": int(m.joined_at.timestamp()) if m.joined_at else 0,
            "status": str(m.status)}


def cog(me: Me, name: str):
    c = me.bot.get_cog(name)
    if c is None:
        raise ApiError(503, "Module indisponible.")
    return c


def postable(me: Me) -> list[discord.TextChannel]:
    """Salons où cette personne peut écrire elle-même sur Discord (et le bot aussi)."""
    out = []
    for ch in me.guild.text_channels:
        if ch.name in LOG_CHANNELS or (ch.category and ch.category.name == config.CATEGORIES["tickets"]):
            continue
        p, b = ch.permissions_for(me.member), ch.permissions_for(me.guild.me)
        if p.view_channel and p.send_messages and b.view_channel and b.send_messages and b.embed_links:
            out.append(ch)
    return sorted(out, key=lambda c: (c.category.position if c.category else -1, c.position))


def post_channel(me: Me, cid) -> discord.TextChannel:
    cid = snowflake(cid)
    ch = next((c for c in postable(me) if c.id == cid), None)
    if ch is None:
        raise ApiError(403, "Tu ne peux pas publier dans ce salon.")
    return ch


def clean_payload(data: dict, allow_empty=False) -> dict:
    try:
        p = messages.clean(data.get("payload"))
    except messages.Invalid as exc:
        raise ApiError(400, str(exc))
    if not allow_empty and messages.is_empty(p):
        raise ApiError(400, "Le message est vide.")
    return p


def build(p: dict, guild, **kw) -> dict:
    try:
        return messages.build(p, guild, **kw)
    except messages.Invalid as exc:
        raise ApiError(400, str(exc))


async def check_ping(me: Me, p: dict, data: dict):
    if p["ping"] == "everyone":
        me.need_level(3)
        await me.need_code(data)


# ---------------------------------------------------------------- session et données générales
@route("GET", "/api/me")
async def get_me(me: Me, request, data):
    return {"user": brief(me.member), "level": me.level, "grade": LEVEL_NAMES[me.level], "csrf": me.session.csrf,
            "secure": me.dash.secure, "server": me.guild.name,
            "icon": me.guild.icon.replace(size=64).url if me.guild.icon else "",
            "bot": {"name": me.bot.user.display_name, "avatar": me.bot.user.display_avatar.replace(size=128).url}}


@route("GET", "/api/meta")
async def get_meta(me: Me, request, data):
    g = me.guild
    default = channel(g, "annonces")
    return {
        "channels": [{"id": str(c.id), "name": c.name, "cat": c.category.name if c.category else ""}
                     for c in postable(me)] if me.level >= 2 else [],
        "default_channel": str(default.id) if default else "",
        "pings": [n for n in messages.PING_ROLES if discord.utils.get(g.roles, name=n)],
        "roles": [{"id": str(r.id), "name": r.name, "color": r.colour.value} for r in g.roles if not r.is_default()],
        "emojis": [{"id": str(e.id), "name": e.name, "animated": e.animated} for e in g.emojis],
        "banners": messages.banner_keys(),
        "colors": [["Bleu Moonasty", config.COLOR], ["Glacier", config.GLACIER], ["Lune dorée", config.MOON_GOLD],
                   ["Lanterne", config.LANTERN], ["Menthe", config.MINT], ["Rose", config.ROSE],
                   ["Lavande", config.LAVENDER], ["Nuit", config.INDIGO], ["Acier", config.STEEL]],
    }


@route("GET", "/api/overview")
async def overview(me: Me, request, data):
    g, db = me.guild, me.db
    humans = [m for m in g.members if not m.bot]
    membre = role(g, "membre")
    n = {}
    for key, sql in {"tickets": "SELECT COUNT(*) AS n FROM tickets WHERE status!='fermé'",
                     "reports": "SELECT COUNT(*) AS n FROM reports WHERE status!='classé'",
                     "apps": "SELECT COUNT(*) AS n FROM applications WHERE status='en attente'",
                     "planned": "SELECT COUNT(*) AS n FROM dash_schedule WHERE status='prévu'"}.items():
        n[key] = (await db.fetchone(sql))["n"]
    rows = {r["day"]: r for r in await db.fetchall("SELECT * FROM daily_stats ORDER BY day DESC LIMIT 40")}
    first = dt.date.fromisoformat(today()) - dt.timedelta(days=29)
    days = [(first + dt.timedelta(days=i)).isoformat() for i in range(30)]
    top = await db.fetchall("SELECT * FROM xp ORDER BY level DESC, xp DESC LIMIT 5")
    recent = await db.fetchall("SELECT * FROM dash_audit WHERE action NOT LIKE 'connexion%' AND action NOT LIKE "
                               "'code 2FA%' ORDER BY id DESC LIMIT 8") if me.level >= 3 else []
    return {
        "members": len(humans), "guild_members": len([m for m in membre.members if not m.bot]) if membre else 0,
        "online": sum(1 for m in humans if str(m.status) != "offline"),
        "voice": sum(1 for c in g.voice_channels for m in c.members if not m.bot),
        **n, "raid": await db.get_setting("raid_mode") == "1",
        "latency": round(me.bot.latency * 1000) if me.bot.latency == me.bot.latency else None,
        "uptime": now() - me.dash.started,
        "days": [{"day": d, **{k: rows[d][k] if d in rows else 0 for k in ("joins", "leaves", "messages")}}
                 for d in days],
        "top": [{"user": who(me, r["user_id"]), "level": r["level"], "messages": r["messages"]} for r in top],
        "recent": [{"user": who(me, r["user_id"]), "action": r["action"], "detail": r["detail"],
                    "at": r["created_at"]} for r in recent],
        "staff": [who(me, uid) for uid in me.dash.sessions.online()],
    }


@route("GET", "/api/side")
async def side(me: Me, request, data):
    """Colonne de droite : à traiter, staff, activité récente (tout le journal à partir d'Administrateur)."""
    from cogs.tickets import can_handle
    db, on_site, presences, staff = me.db, me.dash.sessions.online(), me.bot.intents.presences, []
    for m in me.guild.members:
        level = 0 if m.bot else dash_level(m)
        if level and (m.id in on_site or (presences and str(m.status) != "offline")):
            star = brief(m)["staff"] == config.ROLES["etoile"]
            staff.append({"user": who(me, m.id), "grade": config.ROLES["etoile"] if star else LEVEL_NAMES[level],
                          "level": 0 if star else level, "site": m.id in on_site,
                          "status": str(m.status) if presences else "online"})
    n = {}
    for key, sql in {"reports": "SELECT COUNT(*) AS n FROM reports WHERE status!='classé'",
                     "apps": "SELECT COUNT(*) AS n FROM applications WHERE status='en attente'"}.items():
        n[key] = (await db.fetchone(sql))["n"]
    n["tickets"] = sum(1 for r in await db.fetchall("SELECT type FROM tickets WHERE status!='fermé'")
                       if r["type"] in config.TICKET_TYPES and can_handle(me.member, r["type"]))
    sql = "SELECT * FROM dash_audit WHERE action NOT LIKE 'connexion%' AND action NOT LIKE 'code 2FA%'"
    recent = (await db.fetchall(sql + " ORDER BY id DESC LIMIT 6") if me.level >= 3 else
              await db.fetchall(sql + " AND user_id=? ORDER BY id DESC LIMIT 6", me.member.id))
    wave = {r["day"]: r["messages"] for r in
            await db.fetchall("SELECT day, messages FROM daily_stats ORDER BY day DESC LIMIT 40")}
    first = dt.date.fromisoformat(today()) - dt.timedelta(days=29)
    return {"counts": n, "presences": presences,
            "staff": sorted(staff, key=lambda s: (-s["level"], s["user"]["name"].lower()))[:12],
            "recent": [{"user": who(me, r["user_id"]), "action": r["action"], "at": r["created_at"]} for r in recent],
            "wave": [wave.get((first + dt.timedelta(days=i)).isoformat(), 0) for i in range(30)]}


# ---------------------------------------------------------------- membres
@route("GET", "/api/members")
async def members(me: Me, request, data):
    q = request.query.get("q", "").strip().lower()[:60]
    flt = request.query.get("filter", "all")
    pseudos = {r["user_id"]: r["pseudo"] for r in await me.db.fetchall("SELECT user_id, pseudo FROM profiles")}
    levels = {r["user_id"]: r["level"] for r in await me.db.fetchall("SELECT user_id, level FROM xp")}
    out, counts = [], {"all": 0, "guild": 0, "visitor": 0, "none": 0, "staff": 0}
    for m in me.guild.members:
        if m.bot:
            continue
        b = brief(m)
        groups = {"all": True, "guild": b["guild"], "visitor": b["visitor"] and not b["guild"],
                  "none": not b["guild"] and not b["visitor"], "staff": bool(b["staff"])}
        for k, v in groups.items():
            counts[k] += v
        pseudo = pseudos.get(m.id) or ""
        if not groups.get(flt) or (q and q not in f"{m.display_name}\n{m.name}\n{pseudo}\n{m.id}".lower()):
            continue
        out.append({**b, "pseudo": pseudo, "level": levels.get(m.id, 0)})
    out.sort(key=lambda b: (not b["staff"], not b["guild"], b["name"].lower()))
    return {"counts": counts, "found": len(out), "members": out[:200]}


@route("GET", "/api/members/{id}")
async def member_detail(me: Me, request, data):
    uid, db = snowflake(request.match_info["id"]), me.db
    m = me.guild.get_member(uid)
    p = await db.fetchone("SELECT * FROM profiles WHERE user_id=?", uid)
    x = await db.fetchone("SELECT * FROM xp WHERE user_id=?", uid)
    base = brief(m) if m else {**who(me, uid), "guild": False, "gone": True}
    from cogs.security import RULES
    return {
        **base, "pseudo": p["pseudo"] if p else "", "infos": p["notes"] if p else "",
        "level": x["level"] if x else 0, "messages": x["messages"] if x else 0,
        "created": int(m.created_at.timestamp()) if m else 0,
        "roles": [{"name": r.name, "color": r.colour.value} for r in reversed(m.roles) if not r.is_default()] if m else [],
        "timeout_until": int(m.timed_out_until.timestamp()) if m and m.is_timed_out() else 0,
        "blocked": can_sanction(me.member, m) if m else None,
        "warns": [{"id": r["id"], "reason": r["reason"], "by": who(me, r["mod_id"]), "at": r["created_at"]}
                  for r in await db.fetchall("SELECT * FROM warns WHERE user_id=? ORDER BY id DESC LIMIT 50", uid)],
        "notes": [{"id": r["id"], "text": r["text"], "by": who(me, r["mod_id"]), "at": r["created_at"]}
                  for r in await db.fetchall("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC LIMIT 50", uid)],
        "infractions": [{"rule": RULES.get(r["rule"], (r["rule"],))[0], "content": r["content"], "mute": r["mute"],
                         "at": r["created_at"]} for r in await db.fetchall(
                            "SELECT * FROM infractions WHERE user_id=? ORDER BY id DESC LIMIT 30", uid)],
    }


@route("POST", "/api/members/{id}/note")
async def add_note(me: Me, request, data):
    uid = snowflake(request.match_info["id"])
    txt = text(data, "text", 1000, "Écris la note.")
    user = me.guild.get_member(uid) or await me.bot.fetch_user(uid)
    nid = await me.db.execute("INSERT INTO notes(user_id, mod_id, text, created_at) VALUES(?,?,?,?)",
                              uid, me.member.id, txt, now())
    await send_log(me.guild, "notes", embed(f"📝 Note #{nid}", f"{user_line(user)}\n{txt}\nPar {me.member.mention}"))
    await me.log("note ajoutée", f"{user} : {txt}")


@route("POST", "/api/members/{id}/pseudo", level=2)
async def set_pseudo(me: Me, request, data):
    m = get_member(me, request.match_info["id"])
    pseudo = text(data, "pseudo", 32, "Écris le pseudo.")
    await me.db.execute("INSERT INTO profiles(user_id, pseudo, updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO "
                        "UPDATE SET pseudo=excluded.pseudo, updated_at=excluded.updated_at", m.id, pseudo, now())
    await me.log("pseudo en jeu modifié", f"{m} : {pseudo}")


SANCTIONS = {"warn": 1, "timeout": 1, "untimeout": 1, "kick": 2, "ban": 2}


@route("POST", "/api/members/{id}/sanction")
async def sanction(me: Me, request, data):
    kind = data.get("kind")
    if kind not in SANCTIONS:
        raise ApiError(400, "Sanction inconnue.")
    me.need_level(SANCTIONS[kind])
    uid, g = snowflake(request.match_info["id"]), me.guild
    reason = text(data, "reason", 400, "" if kind == "untimeout" else "Écris la raison.")
    m = g.get_member(uid)
    if m is None and kind != "ban":
        raise ApiError(404, "Cette personne n'est plus sur le serveur.")
    err = can_sanction(me.member, m) if m else None
    if err:
        raise ApiError(403, err)
    seconds = None
    if kind in ("timeout", "ban") and data.get("duration"):
        seconds = parse_duration(str(data["duration"])[:20])
        if not seconds or seconds > (28 if kind == "timeout" else 3650) * 86400:
            raise ApiError(400, "Durée invalide. Exemples : 10min, 2h, 3j, 1sem" +
                           (" (28 j maximum)." if kind == "timeout" else "."))
    if kind == "timeout" and not seconds:
        raise ApiError(400, "Indique la durée, par exemple 30min ou 2h.")
    why = f"{me.member} : {reason}"[:500]

    if kind == "warn":
        count, applied = await add_warn(me.bot, m, me.member, reason)
        msg = f"Avertissement donné ({count} au total)." + (f" Sanction automatique : {applied}." if applied else "")
    elif kind == "timeout":
        await m.timeout(dt.timedelta(seconds=seconds), reason=why)
        await notify(m, "timeout", g, reason, seconds)
        await log_sanction(g, "timeout", m, me.member, reason, seconds)
        msg = f"Muet pour {fmt_duration(seconds)}."
    elif kind == "untimeout":
        await m.timeout(None, reason=f"Retiré par {me.member}")
        await log_sanction(g, "fin de timeout", m, me.member, reason or "Retiré depuis le tableau de bord")
        msg = "Timeout retiré."
    elif kind == "kick":
        await me.need_code(data)
        await notify(m, "expulsion", g, reason)
        await m.kick(reason=why)
        await log_sanction(g, "expulsion", m, me.member, reason)
        msg = "Membre expulsé."
    else:
        days = data.get("purge_days", 0)
        if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 7:
            raise ApiError(400, "Messages à supprimer : de 0 à 7 jours.")
        user = m or await me.bot.fetch_user(uid)
        await me.need_code(data)
        action = "bannissement temporaire" if seconds else "bannissement"
        if m:
            await notify(m, action, g, reason, seconds)
        await g.ban(user, reason=why, delete_message_seconds=days * 86400)
        if seconds:
            await me.db.execute("INSERT INTO tempbans(user_id, until, reason) VALUES(?,?,?) ON CONFLICT(user_id) DO "
                                "UPDATE SET until=excluded.until, reason=excluded.reason", uid, now() + seconds, reason)
        else:
            await me.db.execute("DELETE FROM tempbans WHERE user_id=?", uid)
        await log_sanction(g, action, user, me.member, reason, seconds)
        msg = f"Banni {'pour ' + fmt_duration(seconds) if seconds else 'définitivement'}."
    await me.log(f"sanction : {kind}", f"{m or uid} · {reason}")
    return {"message": msg}


@route("POST", "/api/warns/{id}/delete", level=2)
async def delete_warn(me: Me, request, data):
    wid = snowflake(request.match_info["id"])
    row = await me.db.fetchone("SELECT * FROM warns WHERE id=?", wid)
    if row is None or not await me.db.change("DELETE FROM warns WHERE id=?", wid):
        raise ApiError(404, "Avertissement introuvable.")
    e = log_card("🗑️ Avertissement retiré", config.COLOR_OK, description=f"Avertissement **#{wid}** de <@{row['user_id']}>")
    e.add_field(name="📝 Raison d'origine", value=(row["reason"] or "—")[:1000], inline=False)
    e.add_field(name="🛡️ Retiré par", value=me.member.mention, inline=True)
    await send_log(me.guild, "rapports", e)
    await me.log("avertissement retiré", f"#{wid}")


# ---------------------------------------------------------------- modération
@route("GET", "/api/moderation")
async def moderation(me: Me, request, data):
    from cogs.security import RULES
    db = me.db
    return {
        "raid": await db.get_setting("raid_mode") == "1",
        "timeouts": [{"user": brief(m), "until": int(m.timed_out_until.timestamp())}
                     for m in me.guild.members if m.is_timed_out()],
        "infractions": [{"user": who(me, r["user_id"]), "rule": RULES.get(r["rule"], (r["rule"],))[0],
                         "content": r["content"], "mute": r["mute"], "at": r["created_at"]}
                        for r in await db.fetchall("SELECT * FROM infractions ORDER BY id DESC LIMIT 40")],
        "warns": [{"id": r["id"], "user": who(me, r["user_id"]), "by": who(me, r["mod_id"]), "reason": r["reason"],
                   "at": r["created_at"]} for r in await db.fetchall("SELECT * FROM warns ORDER BY id DESC LIMIT 40")],
        "reports": [{"id": r["id"], "target": who(me, r["target_id"]), "by": who(me, r["reporter_id"]),
                     "reason": r["reason"], "link": r["link"] or "", "status": r["status"],
                     "handler": who(me, r["handler_id"]), "at": r["created_at"]}
                    for r in await db.fetchall("SELECT * FROM reports ORDER BY status='classé', id DESC LIMIT 60")],
    }


@route("GET", "/api/bans", level=2)
async def bans(me: Me, request, data):
    temp = {r["user_id"]: r["until"] for r in await me.db.fetchall("SELECT * FROM tempbans")}
    return {"bans": [{"user": {"id": str(b.user.id), "name": b.user.display_name, "tag": b.user.name,
                               "avatar": b.user.display_avatar.replace(size=64).url},
                      "reason": b.reason or "", "until": temp.get(b.user.id, 0)}
                     async for b in me.guild.bans(limit=300)]}


@route("POST", "/api/bans/{id}/lift", level=2, code=True)
async def lift_ban(me: Me, request, data):
    user = await me.bot.fetch_user(snowflake(request.match_info["id"]))
    reason = text(data, "reason", 400) or "Levée du bannissement"
    await me.guild.unban(user, reason=f"{me.member} : {reason}")
    await me.db.execute("DELETE FROM tempbans WHERE user_id=?", user.id)
    await log_sanction(me.guild, "débannissement", user, me.member, reason)
    await me.log("bannissement levé", str(user))


@route("POST", "/api/reports/{id}")
async def set_report(me: Me, request, data):
    status = data.get("status")
    if status not in ("pris en charge", "classé"):
        raise ApiError(400, "Statut inconnu.")
    rep = await me.db.fetchone("SELECT * FROM reports WHERE id=?", snowflake(request.match_info["id"]))
    if rep is None or rep["status"] == "classé":
        raise ApiError(404, "Signalement introuvable ou déjà classé.")
    from cogs.moderation import ReportView
    mod, ch, msg = cog(me, "Moderation"), channel(me.guild, "signalements"), None
    if ch and rep["message_id"]:
        try:
            msg = await ch.fetch_message(rep["message_id"])
        except discord.NotFound:
            pass
    if msg and msg.embeds:
        e = await mod.mark_report(rep, msg.embeds[0], status, me.member)
        await msg.edit(embed=e, view=None if status == "classé" else ReportView(mod))
    else:
        await me.db.execute("UPDATE reports SET status=?, handler_id=? WHERE id=?", status, me.member.id, rep["id"])
    await me.log(f"signalement n°{rep['id']} {status}")


# ---------------------------------------------------------------- guilde
@route("POST", "/api/guild/add", level=2)
async def guild_add(me: Me, request, data):
    m = get_member(me, data.get("id"))
    if m.bot:
        raise ApiError(400, "Un bot ne peut pas rejoindre la guilde.")
    if role(me.guild, "membre") in m.roles:
        raise ApiError(409, "Cette personne fait déjà partie de la guilde.")
    waits = role(me.guild, "nouveau") not in m.roles     # Visiteur d'abord : entre après avoir accepté le règlement
    app = await me.db.fetchone("SELECT id FROM applications WHERE user_id=? AND status='en attente'", m.id)
    if app:
        ok, msg = await cog(me, "Onboarding").decide(me.guild, me.member, app["id"], True, None)
        if not ok:
            raise ApiError(409, msg)
        sent = True
    else:
        sent = await cog(me, "Onboarding").admit(m, f"Ajouté à la guilde par {me.member}")
    pseudo = text(data, "pseudo", 32)
    if pseudo:
        await me.db.execute("INSERT INTO profiles(user_id, pseudo, updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO "
                            "UPDATE SET pseudo=excluded.pseudo, updated_at=excluded.updated_at", m.id, pseudo, now())
    if not app:
        await send_log(me.guild, "arrivees", log_card("⚔️ Ajouté à la guilde" + (
            " · doit accepter le règlement" if waits else ""), config.COLOR_OK, m,
                                                      f"{m.mention} ajouté par {me.member.mention} (tableau de bord)"))
    await me.log("ajout dans la guilde", str(m))
    if waits:
        return {"message": f"{m.display_name} entrera dans la guilde dès que le règlement sera accepté."}
    return {"message": f"{m.display_name} fait partie de la guilde." +
            ("" if sent else " Son message privé de bienvenue n'a pas pu être envoyé (MP fermés).")}


@route("POST", "/api/guild/remove", level=2)
async def guild_remove(me: Me, request, data):
    m = get_member(me, data.get("id"))
    r = role(me.guild, "membre")
    if r not in m.roles:
        raise ApiError(409, "Cette personne n'est pas dans la guilde.")
    err = can_sanction(me.member, m)
    if err:
        raise ApiError(403, err)
    reason = text(data, "reason", 400, "Écris la raison.")
    await me.need_code(data)
    visiteur = role(me.guild, "nouveau")
    if visiteur and visiteur not in m.roles:          # reste dans la communauté
        await m.add_roles(visiteur, reason="Retiré de la guilde")
    await m.remove_roles(r, reason=f"{me.member} : {reason}"[:500])
    e = log_card("🚪 Retiré de la guilde", config.COLOR_WARN, m, f"{m.mention} retiré par {me.member.mention}")
    e.add_field(name="📝 Raison", value=reason, inline=False)
    await send_log(me.guild, "arrivees", e)
    await me.log("retrait de la guilde", f"{m} · {reason}")
    return {"message": f"{m.display_name} n'est plus dans la guilde (reste sur le serveur)."}


@route("GET", "/api/invites", level=2)
async def invites(me: Me, request, data):
    await me.db.execute("UPDATE dash_invites SET status='expirée' WHERE status='en attente' AND expires_at<?", now())
    rows = await me.db.fetchall("SELECT * FROM dash_invites ORDER BY status!='en attente', id DESC LIMIT 60")
    return {"invites": [{"id": r["id"], "url": f"https://discord.gg/{r['code']}" if r["status"] == "en attente" else "",
                         "pseudo": r["pseudo"] or "", "discord": r["discord_name"] or "", "status": r["status"],
                         "by": who(me, r["created_by"]), "used_by": who(me, r["used_by"]),
                         "expires": r["expires_at"], "at": r["created_at"]} for r in rows]}


@route("POST", "/api/invites", level=2)
async def create_invite(me: Me, request, data):
    pseudo = text(data, "pseudo", 32)
    name = text(data, "discord", 32).lower().lstrip("@")
    if name and not re.fullmatch(r"[a-z0-9._]{2,32}", name):
        raise ApiError(400, "Le pseudo Discord n'a que des lettres, chiffres, points et tirets bas (pas le nom affiché).")
    if not pseudo and not name:
        raise ApiError(400, "Indique le pseudo en jeu ou le pseudo Discord, pour savoir à qui est l'invitation.")
    ch = channel(me.guild, "bienvenue")
    if ch is None:
        raise ApiError(409, "Salon d'accueil introuvable.")
    # 2 usages côté Discord pour que l'invitation reste visible après l'arrivée : le bot la supprime dès la première.
    inv = await ch.create_invite(max_age=7 * 86400, max_uses=2, unique=True,
                                 reason=f"Invitation guilde par {me.member}")
    await me.db.execute("INSERT INTO dash_invites(code, pseudo, discord_name, created_by, created_at, expires_at) "
                        "VALUES(?,?,?,?,?,?)", inv.code, pseudo, name, me.member.id, now(), now() + 7 * 86400)
    await me.log("invitation guilde créée", pseudo or name, discord_log=True)
    return {"url": inv.url}


@route("POST", "/api/invites/{id}/revoke", level=2)
async def revoke_invite(me: Me, request, data):
    r = await me.db.fetchone("SELECT * FROM dash_invites WHERE id=?", snowflake(request.match_info["id"]))
    if r is None or not await me.db.change("UPDATE dash_invites SET status='annulée' WHERE id=? AND "
                                           "status='en attente'", r["id"]):
        raise ApiError(404, "Invitation introuvable ou déjà utilisée.")
    try:
        await me.bot.http.delete_invite(r["code"], reason=f"Annulée par {me.member}")
    except discord.NotFound:
        pass
    await me.log("invitation guilde annulée", r["pseudo"] or r["discord_name"])


# ---------------------------------------------------------------- candidatures
@route("GET", "/api/applications", level=2)
async def applications(me: Me, request, data):
    rows = await me.db.fetchall("SELECT * FROM applications ORDER BY status!='en attente', id DESC LIMIT 100")
    out = []
    for r in rows:
        try:
            answers = json.loads(r["data"])
        except ValueError:
            answers = {}
        out.append({"id": r["id"], "user": who(me, r["user_id"]), "answers": answers, "status": r["status"],
                    "by": who(me, r["reviewer_id"]), "at": r["created_at"],
                    "present": me.guild.get_member(r["user_id"]) is not None})
    return {"applications": out}


@route("POST", "/api/applications/{id}", level=2)
async def decide(me: Me, request, data):
    accepted = data.get("accepted")
    if not isinstance(accepted, bool):
        raise ApiError(400, "Décision invalide.")
    reason = None if accepted else text(data, "reason", 500, "Écris la raison, elle est envoyée au candidat.")
    aid = snowflake(request.match_info["id"])
    ok, msg = await cog(me, "Onboarding").decide(me.guild, me.member, aid, accepted, reason)
    if not ok:
        raise ApiError(409, msg)
    await me.log(f"candidature n°{aid} {'acceptée' if accepted else 'refusée'}", reason or "")
    return {"message": msg.replace("\n", " ")}


# ---------------------------------------------------------------- tickets
async def my_ticket(me: Me, request, opened=True):
    from cogs.tickets import can_handle
    t = await me.db.fetchone("SELECT * FROM tickets WHERE id=?", snowflake(request.match_info["id"]))
    if t is None or t["type"] not in config.TICKET_TYPES or not can_handle(me.member, t["type"]):
        raise ApiError(404, "Ticket introuvable.")
    ch = me.guild.get_channel(t["channel_id"]) if t["channel_id"] else None
    if opened and (t["status"] == "fermé" or ch is None):
        raise ApiError(409, "Ce ticket est fermé.")
    return t, ch


@route("GET", "/api/tickets")
async def tickets(me: Me, request, data):
    from cogs.tickets import can_handle
    rows = await me.db.fetchall("SELECT * FROM tickets ORDER BY status='fermé', id DESC LIMIT 200")
    out = []
    for r in rows:
        if r["type"] in config.TICKET_TYPES and can_handle(me.member, r["type"]):
            label, emoji, *_ = config.TICKET_TYPES[r["type"]]
            out.append({"id": r["id"], "label": label, "emoji": emoji, "user": who(me, r["user_id"]),
                        "status": r["status"], "claimed": who(me, r["claimed_by"]), "at": r["created_at"],
                        "closed_at": r["closed_at"] or 0, "closed_by": who(me, r["closed_by"])})
    return {"tickets": out}


@route("GET", "/api/tickets/{id}")
async def ticket_messages(me: Me, request, data):
    t, ch = await my_ticket(me, request)
    out = []
    async for m in ch.history(limit=100):
        out.append({"id": str(m.id), "author": {"name": m.author.display_name, "bot": m.author.bot,
                                                "avatar": m.author.display_avatar.replace(size=64).url},
                    "content": m.content, "at": int(m.created_at.timestamp()),
                    "embeds": [{"title": e.title or "", "description": e.description or "",
                                "color": e.colour.value if e.colour else 0} for e in m.embeds],
                    "files": [{"name": a.filename, "url": a.url,
                               "image": (a.content_type or "").startswith("image/")} for a in m.attachments]})
    return {"id": t["id"], "status": t["status"], "claimed": who(me, t["claimed_by"]), "messages": out[::-1]}


@route("POST", "/api/tickets/{id}/claim")
async def ticket_claim(me: Me, request, data):
    t, ch = await my_ticket(me, request)
    if not await cog(me, "Tickets").do_claim(ch, t, me.member):
        raise ApiError(409, "Ce ticket est déjà pris en charge.")
    await me.log(f"ticket n°{t['id']} pris en charge")


@route("POST", "/api/tickets/{id}/reply")
async def ticket_reply(me: Me, request, data):
    t, ch = await my_ticket(me, request)
    txt = text(data, "text", 3500, "Écris la réponse.")
    e = discord.Embed(description=txt, color=config.COLOR)
    e.set_author(name=me.member.display_name, icon_url=me.member.display_avatar.url)
    e.set_footer(text="Réponse du staff • Moonasty")
    await ch.send(content=f"<@{t['user_id']}>", embed=e, allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(id=t["user_id"])]))
    await me.log(f"réponse au ticket n°{t['id']}")


@route("POST", "/api/tickets/{id}/close")
async def ticket_close(me: Me, request, data):
    t, ch = await my_ticket(me, request)
    await ch.send(embed=card("🔒 Fermeture du ticket", f"Fermé par {me.member.mention}. Archivage en cours…",
                             config.COLOR_BAD))
    if not await cog(me, "Tickets").do_close(ch, t, me.member):
        raise ApiError(409, "Ce ticket est déjà fermé.")
    await me.log(f"ticket n°{t['id']} fermé")


@route("GET", "/api/tickets/{id}/archive")
async def ticket_archive(me: Me, request, data):
    t, _ch = await my_ticket(me, request, opened=False)
    name = f"ticket-{t['id']:04d}.html"
    path, page = ARCHIVE_DIR / name, None
    if path.is_file():
        page = path.read_bytes()
    else:                                              # tickets fermés avant l'installation du tableau de bord
        ch = channel(me.guild, "archives_tickets")
        if ch and t["closed_at"]:
            around = dt.datetime.fromtimestamp(t["closed_at"], dt.timezone.utc)
            async for m in ch.history(limit=100, after=around - dt.timedelta(minutes=5),
                                      before=around + dt.timedelta(minutes=30)):
                a = next((a for a in m.attachments if a.filename == name and a.size < 8_000_000), None)
                if a:
                    page = await a.read()
                    ARCHIVE_DIR.mkdir(exist_ok=True)
                    path.write_bytes(page)
                    break
    if page is None:
        raise ApiError(404, "Copie introuvable pour ce ticket.")
    # page isolée : aucun script, aucun accès à la session
    return web.Response(body=page, content_type="text/html", charset="utf-8",
                        headers={"Content-Security-Policy": ARCHIVE_CSP})


# ---------------------------------------------------------------- messages
async def protected_ids(me: Me) -> set[int]:
    """Messages gérés automatiquement (panneaux, présentations, veille des prix) : le bot les réécrit lui-même."""
    ids = {int(r["value"]) for r in await me.db.fetchall("SELECT value FROM settings WHERE key LIKE 'msg:%'")
           if str(r["value"]).isdigit()}
    state = json.loads(await me.db.get_setting("market:v2") or "{}")
    ids |= {int(v["msg"]) for v in state.values() if v.get("msg")}
    return ids | {r["message_id"] for r in await me.db.fetchall("SELECT message_id FROM giveaways")}


def editable(me: Me, m: discord.Message, protected: set[int]) -> bool:
    return (m.author.id == me.bot.user.id and m.id not in protected and messages.link_only(m)
            and m.type == discord.MessageType.default and m.poll is None)


@route("POST", "/api/messages/send", level=2)
async def send_message(me: Me, request, data):
    ch, p = post_channel(me, data.get("channel")), clean_payload(data)
    kw = build(p, me.guild)
    await check_ping(me, p, data)
    m = await ch.send(**kw)
    await me.log("message publié", f"{ch.mention} · {m.jump_url}", discord_log=True)
    return {"url": m.jump_url, "message": f"Publié dans #{ch.name}."}


@route("POST", "/api/messages/test", level=1)
async def test_message(me: Me, request, data):
    kw = build(clean_payload(data), me.guild, ping=False)
    try:
        await me.member.send(**kw)
    except discord.Forbidden:
        raise ApiError(400, "Tes messages privés sont fermés : autorise-les sur le serveur pour recevoir le test.")
    return {"message": "Envoyé dans tes messages privés."}


@route("GET", "/api/messages", level=2)
async def list_messages(me: Me, request, data):
    ch, protected = post_channel(me, request.query.get("channel")), await protected_ids(me)
    out = []
    async for m in ch.history(limit=60):
        if editable(me, m, protected):
            e = m.embeds[0] if m.embeds else None
            out.append({"id": str(m.id), "at": int(m.created_at.timestamp()), "files": len(m.attachments),
                        "title": ((e and (e.title or e.description)) or m.content or "Image")[:90]})
    return {"messages": out}


async def own_message(me: Me, cid, mid) -> discord.Message:
    m = await post_channel(me, cid).fetch_message(snowflake(mid))
    if not editable(me, m, await protected_ids(me)):
        raise ApiError(403, "Ce message est géré automatiquement par le bot, il ne peut pas être modifié ici.")
    return m


@route("GET", "/api/messages/{channel}/{id}", level=2)
async def read_message(me: Me, request, data):
    m = await own_message(me, request.match_info["channel"], request.match_info["id"])
    return {"payload": messages.to_payload(m), "url": m.jump_url,
            "images": [a.url for a in m.attachments if (a.content_type or "").startswith("image/")]}


@route("POST", "/api/messages/{channel}/{id}", level=2)
async def edit_message(me: Me, request, data):
    m = await own_message(me, request.match_info["channel"], request.match_info["id"])
    p = clean_payload(data, allow_empty=bool(m.attachments))
    kw = build(p, me.guild, ping=False, files=False)
    await m.edit(content=kw["content"], embeds=kw["embeds"], view=kw.get("view"),
                 allowed_mentions=discord.AllowedMentions.none())
    await me.log("message modifié", f"{m.channel.mention} · {m.jump_url}", discord_log=True)
    return {"message": "Message modifié.", "url": m.jump_url}


@route("POST", "/api/files", level=2, raw=True)
async def upload(me: Me, request, data):
    raw = await request.read()
    try:
        name = await asyncio.to_thread(messages.save_image, raw)
    except messages.Invalid as exc:
        raise ApiError(400, str(exc))
    return {"name": name}


@route("GET", "/api/files/{name}", level=1)
async def get_file(me: Me, request, data):
    path = messages.file_path(request.match_info["name"])
    if path is None:
        raise ApiError(404, "Image introuvable.")
    return web.FileResponse(path, headers={"Content-Type": messages.MIME[path.suffix[1:]],
                                           "Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------- modèles
@route("GET", "/api/templates", level=2)
async def templates(me: Me, request, data):
    return {"templates": [{"id": r["id"], "name": r["name"], "payload": json.loads(r["payload"]),
                           "by": who(me, r["author_id"]), "at": r["updated_at"]}
                          for r in await me.db.fetchall("SELECT * FROM dash_templates ORDER BY name")]}


@route("POST", "/api/templates", level=2)
async def save_template(me: Me, request, data):
    name, p = text(data, "name", 60, "Donne un nom au modèle."), clean_payload(data)
    raw = json.dumps(p, ensure_ascii=False)
    if data.get("id"):
        tid = snowflake(data["id"])
        if not await me.db.change("UPDATE dash_templates SET name=?, payload=?, author_id=?, updated_at=? WHERE id=?",
                                  name, raw, me.member.id, now(), tid):
            raise ApiError(404, "Modèle introuvable.")
    else:
        if (await me.db.fetchone("SELECT COUNT(*) AS n FROM dash_templates"))["n"] >= 100:
            raise ApiError(409, "100 modèles maximum.")
        tid = await me.db.execute("INSERT INTO dash_templates(name, payload, author_id, updated_at) VALUES(?,?,?,?)",
                                  name, raw, me.member.id, now())
    await me.log("modèle enregistré", name)
    return {"id": tid}


@route("POST", "/api/templates/{id}/delete", level=2)
async def delete_template(me: Me, request, data):
    if not await me.db.change("DELETE FROM dash_templates WHERE id=?", snowflake(request.match_info["id"])):
        raise ApiError(404, "Modèle introuvable.")
    await me.log("modèle supprimé", request.match_info["id"])


# ---------------------------------------------------------------- messages programmés
REPEATS = {"none": "une fois", "daily": "tous les jours", "weekly": "toutes les semaines", "monthly": "tous les mois"}


def next_time(ts: int, repeat: str, after: int) -> int:
    """Prochaine date, à la même heure de Paris (le changement d'heure est pris en compte)."""
    first = dt.datetime.fromtimestamp(ts, PARIS)
    for k in range(1, 4000):
        if repeat == "monthly":
            y, m = divmod(first.year * 12 + first.month - 1 + k, 12)
            last = (dt.date(y + (m == 11), (m + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
            d = dt.date(y, m + 1, min(first.day, last))
        else:
            d = first.date() + dt.timedelta(days=k * (7 if repeat == "weekly" else 1))
        t = int(dt.datetime.combine(d, first.time(), PARIS).timestamp())
        if t > after:
            return t
    return after + 86400


@route("GET", "/api/schedule", level=2)
async def schedule(me: Me, request, data):
    rows = await me.db.fetchall("SELECT * FROM dash_schedule ORDER BY status!='prévu', next_at LIMIT 100")
    allowed = {c.id for c in postable(me)}
    out = []
    for r in rows:
        ch = me.guild.get_channel(r["channel_id"])
        if ch is None or ch.id in allowed:
            out.append({"id": r["id"], "name": r["name"], "channel": ch.name if ch else "salon supprimé",
                        "channel_id": str(r["channel_id"]), "payload": json.loads(r["payload"]), "next": r["next_at"],
                        "repeat": r["repeat"], "repeat_label": REPEATS[r["repeat"]], "status": r["status"],
                        "info": r["info"] or "", "by": who(me, r["author_id"])})
    return {"schedule": out}


@route("POST", "/api/schedule", level=2)
async def add_schedule(me: Me, request, data):
    ch, p = post_channel(me, data.get("channel")), clean_payload(data)
    name, repeat = text(data, "name", 60, "Donne un nom à ce message."), data.get("repeat", "none")
    if repeat not in REPEATS:
        raise ApiError(400, "Répétition inconnue.")
    try:
        when = dt.datetime.strptime(str(data.get("when")), "%Y-%m-%dT%H:%M").replace(tzinfo=PARIS)
    except ValueError:
        raise ApiError(400, "Choisis une date et une heure.")
    ts = int(when.timestamp())
    if not now() + 30 <= ts <= now() + 2 * 366 * 86400:
        raise ApiError(400, "La date doit être dans le futur (2 ans maximum).")
    if (await me.db.fetchone("SELECT COUNT(*) AS n FROM dash_schedule WHERE status='prévu'"))["n"] >= 50:
        raise ApiError(409, "50 messages programmés maximum.")
    build(p, me.guild)
    await check_ping(me, p, data)
    await me.db.execute("INSERT INTO dash_schedule(name, channel_id, payload, next_at, repeat, author_id, created_at) "
                        "VALUES(?,?,?,?,?,?,?)", name, ch.id, json.dumps(p, ensure_ascii=False), ts, repeat,
                        me.member.id, now())
    await me.log("message programmé", f"{name} · {ch.mention} · <t:{ts}:f> · {REPEATS[repeat]}", discord_log=True)
    return {"message": "Message programmé."}


@route("POST", "/api/schedule/{id}/cancel", level=2)
async def cancel_schedule(me: Me, request, data):
    r = await me.db.fetchone("SELECT * FROM dash_schedule WHERE id=?", snowflake(request.match_info["id"]))
    if r is None or (me.guild.get_channel(r["channel_id"]) and r["channel_id"] not in {c.id for c in postable(me)}):
        raise ApiError(404, "Message programmé introuvable.")
    if not await me.db.change("UPDATE dash_schedule SET status='annulé' WHERE id=? AND status='prévu'", r["id"]):
        raise ApiError(409, "Ce message n'est plus programmé.")
    await me.log("message programmé annulé", r["name"], discord_log=True)


async def run_due(dash):
    """Publie les messages programmés arrivés à échéance (appelé toutes les 20 secondes)."""
    g, db = dash.bot.guild, dash.db
    if g is None:
        return
    for r in await db.fetchall("SELECT * FROM dash_schedule WHERE status='prévu' AND next_at<=?", now()):
        late = now() - r["next_at"] > 3600                       # bot éteint à l'heure prévue : on ne publie pas
        again = r["repeat"] != "none"
        nxt = next_time(r["next_at"], r["repeat"], now()) if again else r["next_at"]
        # l'échéance est consommée AVANT l'envoi : jamais deux publications, même en cas de coupure
        if not await db.change("UPDATE dash_schedule SET status=?, next_at=?, info=? WHERE id=? AND status='prévu' "
                               "AND next_at=?", "prévu" if again else "manqué" if late else "envoyé", nxt,
                               "Dernier envoi manqué : le bot était éteint." if late else "", r["id"], r["next_at"]):
            continue
        if late:
            continue
        try:
            member, level, _row = await dash.access(r["author_id"])
            if level < 2:
                raise ApiError(403, "L'auteur n'a plus accès au tableau de bord.")
            p = messages.clean(json.loads(r["payload"]))
            if p["ping"] == "everyone" and level < 3:
                raise ApiError(403, "L'auteur ne peut plus mentionner tout le monde.")
            me = Me(dash, member, level, None)
            await post_channel(me, r["channel_id"]).send(**messages.build(p, g))
        except Exception as exc:
            reason = getattr(exc, "message", None) or str(exc) or type(exc).__name__
            await db.execute("UPDATE dash_schedule SET status='échec', info=? WHERE id=?", reason[:300], r["id"])
            await send_log(g, "rapports", log_card("❗ Message programmé non publié", config.COLOR_BAD,
                                                   description=f"**{r['name']}**\n{reason[:500]}"))


# ---------------------------------------------------------------- réglages
@route("GET", "/api/settings", level=3)
async def get_settings(me: Me, request, data):
    words = config.BAD_WORDS_FILE.read_text(encoding="utf-8") if config.BAD_WORDS_FILE.exists() else ""
    return {"settings": [{"key": k, "group": g, "label": lb, "help": h, "kind": kind, "value": settings.show(k)}
                         for k, (g, lb, h, _lo, _hi, kind) in settings.DEFS.items()],
            "words": words, "raid": await me.db.get_setting("raid_mode") == "1"}


@route("POST", "/api/settings", level=3, code=True)
async def set_settings(me: Me, request, data):
    if not isinstance(data.get("changes"), dict):
        raise ApiError(400, "Réglages illisibles.")
    try:
        lines = await settings.save(me.db, data["changes"])
    except ValueError as exc:
        raise ApiError(400, str(exc))
    if lines:
        await me.log("réglages modifiés", "\n".join(lines), discord_log=True)
    return {"message": f"{len(lines)} réglage(s) modifié(s)." if lines else "Aucun changement."}


@route("POST", "/api/words", level=3, code=True)
async def set_words(me: Me, request, data):
    words = data.get("words")
    if not isinstance(words, str) or len(words) > 20000:
        raise ApiError(400, "Liste trop longue.")
    clean = "\n".join(line.strip() for line in words.replace("\r", "").split("\n"))
    if any(len(line) < 2 for line in clean.split("\n") if line):
        raise ApiError(400, "Chaque mot doit faire au moins 2 lettres (sinon presque tous les messages seraient supprimés).")
    config.BAD_WORDS_FILE.write_text(clean.strip() + "\n", encoding="utf-8")
    sec = cog(me, "Security")
    sec.bad_re = sec.load_bad_words()
    await me.log("mots interdits modifiés", "", discord_log=True)


@route("POST", "/api/raid", level=3, code=True)
async def set_raid(me: Me, request, data):
    on = data.get("on")
    if not isinstance(on, bool):
        raise ApiError(400, "Valeur invalide.")
    if (await me.db.get_setting("raid_mode") == "1") == on:
        raise ApiError(409, "Le mode anti-raid est déjà dans cet état.")
    await cog(me, "Security").set_raid(me.guild, on, f"{'Activé' if on else 'Désactivé'} par {me.member.mention} "
                                                     "(tableau de bord)")
    await me.log(f"anti-raid {'activé' if on else 'désactivé'}")


# ---------------------------------------------------------------- Warp Cash (fondateurs)
@route("GET", "/api/market", level=4)
async def market(me: Me, request, data):
    c = cog(me, "Market")
    from cogs.market import unit
    issues, compared = c.last or ([], 0)
    emojis = {e.name: f"https://cdn.discordapp.com/emojis/{e.id}.png" for e in me.guild.emojis}
    from cogs.market import emoji_name
    beaten = {i.key for i in issues}
    return {
        "checked": c.checked_at, "compared": compared, "every": config.MARKET_CHECK_MINUTES,
        "issues": [{"name": i.name, "kind": i.kind, "ours": i.ours, "rival": i.rival, "price": i.rival_price,
                    "gap": round(i.gap, 1), "where": i.where, "icon": emojis.get(emoji_name(i.material), "")}
                   for i in issues],
        "shops": sorted(({"name": s.get("name") or s["material"], "kind": s["type"], "unit": unit(s),
                          "stock": int(s.get("remainingStock") or 0), "owner": s["ownerName"],
                          "where": f"x {s['x']} · z {s['z']}", "icon": emojis.get(emoji_name(s["material"]), ""),
                          "beaten": f"{s['type']}:{s['material']}" in beaten} for s in c.ours),
                        key=lambda s: (s["kind"] != "sell", s["stock"])),
    }


# ---------------------------------------------------------------- accès et journal (fondateurs)
@route("GET", "/api/access", level=4)
async def access(me: Me, request, data):
    out = []
    for r in await me.db.fetchall("SELECT * FROM dash_access ORDER BY created_at"):
        _m, level, _row = await me.dash.access(r["user_id"])
        out.append({"user": who(me, r["user_id"]), "by": who(me, r["added_by"]), "at": r["created_at"],
                    "grade": LEVEL_NAMES.get(level, "Aucun (accès suspendu)"), "active": level > 0,
                    "twofa": bool(r["totp_ok"]), "last": r["last_login"] or 0,
                    "online": r["user_id"] in me.dash.sessions.online()})
    audit = await me.db.fetchall("SELECT * FROM dash_audit ORDER BY id DESC LIMIT 150")
    return {"access": out, "audit": [{"user": who(me, r["user_id"]), "action": r["action"], "detail": r["detail"],
                                      "at": r["created_at"]} for r in audit]}


@route("POST", "/api/access/{id}/disconnect", level=4)
async def disconnect(me: Me, request, data):
    uid = snowflake(request.match_info["id"])
    n = me.dash.sessions.drop_user(uid)
    await me.log("sessions coupées", str(uid))
    return {"message": f"{n} session(s) coupée(s)."}
