"""Sanctions du staff (avertissements, timeouts, expulsions, bannissements) et leurs rapports."""
from datetime import timedelta

import discord

from . import config
from .utils import fmt_duration, now, safe_dm, send_log
from .visuals import card, log_card

# action : (titre, couleur)
ACTION_STYLE = {
    "avertissement": ("⚠️ Avertissement", config.MOON_GOLD),
    "timeout": ("⏳ Timeout", config.LANTERN),
    "fin de timeout": ("✅ Fin de timeout", config.MINT),
    "expulsion": ("👢 Expulsion", config.LAVENDER),
    "bannissement": ("🔨 Bannissement définitif", config.LAVENDER),
    "bannissement temporaire": ("⏱️ Bannissement temporaire", config.LAVENDER),
    "débannissement": ("🔓 Bannissement levé", config.MINT),
}


async def log_sanction(guild, action, target, mod, reason, duration: int | None = None, extra: str = None):
    title, color = ACTION_STYLE.get(action, (action.capitalize(), config.COLOR))
    e = log_card(title, color, target, thumbnail=True)
    e.add_field(name="👤 Membre", value=target.mention, inline=True)
    e.add_field(name="🛡️ Par", value=mod.mention if mod else "🤖 MoonyBot (automatique)", inline=True)
    if duration:
        e.add_field(name="⏱️ Durée", value=fmt_duration(duration), inline=True)
    e.add_field(name="📝 Raison", value=reason or "Aucune raison donnée", inline=False)
    if extra:
        e.add_field(name="📊 Détail", value=extra, inline=False)
    await send_log(guild, "rapports", e)


async def notify(target, action, guild, reason, duration=None):
    title, color = ACTION_STYLE.get(action, (action, config.COLOR))
    title = title.split(" ", 1)[-1] + (f" · {fmt_duration(duration)}" if duration else "")
    good = color == config.MINT
    e = card(title, f"**Raison :** {reason or 'Aucune raison donnée'}"
             + ("" if good else "\n-# Pas d'accord ? Ouvre un ticket sur le serveur."),
             color, pose="salut" if good else "alerte", over=f"Modération · {guild.name}")
    await safe_dm(target, embed=e)


async def add_warn(bot, member: discord.Member, mod: discord.Member | None, reason: str, auto=False):
    """Ajoute un avertissement du staff et applique l'escalade. Renvoie (total, sanction appliquée)."""
    await bot.db.execute("INSERT INTO warns(user_id, mod_id, reason, auto, created_at) VALUES(?,?,?,?,?)",
                         member.id, mod.id if mod else 0, reason, int(auto), now())
    count = (await bot.db.fetchone("SELECT COUNT(*) AS n FROM warns WHERE user_id=?", member.id))["n"]
    await notify(member, "avertissement", member.guild, f"{reason}\n*({count} avertissement(s) au total)*")
    await log_sanction(member.guild, "avertissement", member, mod, reason, extra=f"**{count}** avertissement(s)")
    applied = None
    step = config.WARN_ESCALATION.get(count)
    if step:
        action, duration = step
        why = f"Escalade automatique : {count} avertissements"
        try:
            if action == "timeout":
                await member.timeout(timedelta(seconds=duration), reason=why)
                applied = f"timeout de {fmt_duration(duration)}"
                await notify(member, "timeout", member.guild, why, duration)
                await log_sanction(member.guild, "timeout", member, None, why, duration)
            elif action == "kick":
                await notify(member, "expulsion", member.guild, why)
                await member.kick(reason=why)
                applied = "expulsion"
                await log_sanction(member.guild, "expulsion", member, None, why)
        except discord.HTTPException as exc:
            await send_log(member.guild, "rapports", log_card("❗ Escalade impossible", config.COLOR_BAD, member,
                                                              str(exc)))
    return count, applied
