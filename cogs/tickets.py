"""Tickets : panneau à menu, salon privé coloré, prise en charge, fermeture et archives HTML."""
import asyncio
import html
import io
import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import category, now, role, safe_dm, send_log, staff_level
from core.visuals import card, log_card, plain

log = logging.getLogger("moonybot.tickets")


def ttype(key):
    label, emoji, desc, roles, color = config.TICKET_TYPES[key]
    return label, emoji, desc, roles, color


def handler_roles(guild, key):
    return [r for r in (role(guild, k) for k in ttype(key)[3]) if r]


def can_handle(member: discord.Member, key: str) -> bool:
    if staff_level(member) >= config.STAFF_LEVELS["fondateur"]:
        return True
    names = {r.name for r in member.roles}
    return any(config.ROLES[k] in names for k in ttype(key)[3])


STATUS = {
    "ouvert": "En attente, un membre du staff arrive",
    "pris en charge": "Pris en charge",
    "fermé": "Fermé",
}


class TicketSelect(discord.ui.Select):
    def __init__(self, cog):
        options = [discord.SelectOption(label=label, value=key, emoji=emoji, description=desc)
                   for key, (label, emoji, desc, _r, _c) in config.TICKET_TYPES.items()]
        super().__init__(placeholder="📂 Choisis le type de ticket…", options=options, custom_id="ticket:open")
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        await self.cog.open_ticket(interaction, self.values[0])


class TicketPanel(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.add_item(TicketSelect(cog))


class TicketControls(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Prendre en charge", emoji="🙋", style=discord.ButtonStyle.success,
                       custom_id="ticket:claim")
    async def claim(self, interaction: discord.Interaction, _b):
        await self.cog.claim(interaction)

    @discord.ui.button(label="Fermer le ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                       custom_id="ticket:close")
    async def close(self, interaction: discord.Interaction, _b):
        await interaction.response.send_message(
            embed=card("🔒 Fermer ce ticket ?", "La conversation sera archivée et le salon supprimé.",
                       config.COLOR_BAD), view=ConfirmClose(self.cog), ephemeral=True)


class ConfirmClose(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=60)
        self.cog = cog

    @discord.ui.button(label="Oui, fermer", emoji="🔒", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, _b):
        await self.cog.close_ticket(interaction)


class Tickets(commands.Cog):
    ticket = app_commands.Group(name="ticket", description="Gestion des tickets")

    def __init__(self, bot):
        self.bot = bot
        bot.add_view(TicketPanel(self))
        bot.add_view(TicketControls(self))
        bot.controls["ticket_panel"] = lambda guild: [TicketPanel(self)]

    async def get_ticket(self, channel_id):
        return await self.bot.db.fetchone("SELECT * FROM tickets WHERE channel_id=? AND status!='fermé'", channel_id)

    def ticket_embed(self, t, member_mention: str):
        label, _emoji, _desc, roles, color = ttype(t["type"])
        status = STATUS.get(t["status"], STATUS["ouvert"]) + (f" par <@{t['claimed_by']}>" if t["claimed_by"] else "")
        e = card(label, f"Bonjour {member_mention}, explique ta demande en détail ici.\nAjoute des captures d'écran, des "
                        f"pseudos ou des dates : le staff ira plus vite.\n### {status}", color,
                 pose="lanterne", over=f"Ticket n°{t['id']:04d}")
        e.add_field(name="Ouvert par", value=member_mention)
        e.add_field(name="Ouvert", value=f"<t:{t['created_at']}:R>")
        e.add_field(name="Traité par", value=", ".join(config.ROLES[k] for k in roles))
        return e

    async def open_ticket(self, interaction: discord.Interaction, key: str):
        guild, member = interaction.guild, interaction.user
        if role(guild, "membre") not in member.roles and role(guild, "nouveau") not in member.roles \
                and staff_level(member) == 0:
            return await interaction.response.send_message("Accepte d'abord le règlement.", ephemeral=True)
        row = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM tickets WHERE user_id=? AND status!='fermé'",
                                         member.id)
        if row["n"] >= config.MAX_OPEN_TICKETS:
            return await interaction.response.send_message(embed=card(
                "📂 Trop de tickets ouverts", f"Tu as déjà {row['n']} ticket(s) ouvert(s). Ferme-en un avant "
                                             "d'en ouvrir un nouveau.", config.COLOR_WARN, pose="lanterne"), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        label, emoji, _d, _r, color = ttype(key)
        tid = await self.bot.db.execute("INSERT INTO tickets(user_id, type, created_at) VALUES(?,?,?)",
                                        member.id, key, now())
        slug = re.sub(r"[^a-z0-9]", "", member.name.lower())[:20] or "membre"
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                                  read_message_history=True, embed_links=True, attach_files=True),
            member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True,
                                                attach_files=True, embed_links=True),
        }
        for r in handler_roles(guild, key):
            overwrites[r] = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                        read_message_history=True, attach_files=True)
        ch = await guild.create_text_channel(
            f"{emoji}・{tid:04d}-{slug}", category=category(guild, "tickets"), overwrites=overwrites,
            topic=f"Ticket n°{tid} · {label} · ouvert par {member}", reason=f"Ticket {label}")
        await self.bot.db.execute("UPDATE tickets SET channel_id=? WHERE id=?", ch.id, tid)
        t = await self.bot.db.fetchone("SELECT * FROM tickets WHERE id=?", tid)
        pings = " ".join(r.mention for r in handler_roles(guild, key))
        await ch.send(content=f"{member.mention} · {pings}", embed=self.ticket_embed(t, member.mention),
                      view=TicketControls(self), allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        await interaction.followup.send(embed=card("✅ Ticket ouvert !", f"Rends-toi dans {ch.mention}, le staff "
                                                                         "a été prévenu.", config.COLOR_OK),
                                        ephemeral=True)
        e = log_card(f"📂 Ticket n°{tid:04d} ouvert · {emoji} {label}", color, member,
                     f"Salon : {ch.mention}")
        await send_log(guild, "archives_tickets", e)

    async def _refresh_header(self, ch, t):
        async for msg in ch.history(limit=5, oldest_first=True):
            if msg.author.id == self.bot.user.id and msg.embeds:
                await msg.edit(embed=self.ticket_embed(t, f"<@{t['user_id']}>"))
                return

    async def claim(self, interaction: discord.Interaction):
        t = await self.get_ticket(interaction.channel.id)
        if t is None:
            return await interaction.response.send_message("Ce salon n'est pas un ticket ouvert.", ephemeral=True)
        if not can_handle(interaction.user, t["type"]):
            return await interaction.response.send_message("⛔ Réservé au staff concerné.", ephemeral=True)
        if t["claimed_by"]:
            return await interaction.response.send_message(f"Déjà pris en charge par <@{t['claimed_by']}>.",
                                                           ephemeral=True)
        await interaction.response.defer()
        await self.do_claim(interaction.channel, t, interaction.user)

    async def do_claim(self, ch, t, member) -> bool:
        if not await self.bot.db.change("UPDATE tickets SET claimed_by=?, status='pris en charge' WHERE id=? "
                                        "AND claimed_by IS NULL AND status!='fermé'", member.id, t["id"]):
            return False
        t = await self.bot.db.fetchone("SELECT * FROM tickets WHERE id=?", t["id"])
        await ch.send(embed=card("🙋 Ticket pris en charge", f"{member.mention} s'occupe de ta demande.",
                                 config.COLOR_OK, pose="salut"))
        await self._refresh_header(ch, t)
        return True

    async def close_ticket(self, interaction: discord.Interaction):
        t = await self.get_ticket(interaction.channel.id)
        if t is None:
            return await interaction.response.send_message("Ce salon n'est pas un ticket ouvert.", ephemeral=True)
        if interaction.user.id != t["user_id"] and not can_handle(interaction.user, t["type"]):
            return await interaction.response.send_message("⛔ Tu ne peux pas fermer ce ticket.", ephemeral=True)
        await interaction.response.send_message(embed=card(
            "🔒 Fermeture du ticket", "Archivage de la conversation… Le salon sera supprimé dans 5 secondes.",
            config.COLOR_BAD))
        await self.do_close(interaction.channel, t, interaction.user)

    async def do_close(self, ch, t, member) -> bool:
        """Archive puis supprime le salon (depuis Discord ou le tableau de bord)."""
        label, emoji, _d, _r, color = ttype(t["type"])
        page, count = await self.transcript(ch, t, label)      # la copie d'abord : rien n'est perdu si elle échoue
        if not await self.bot.db.change("UPDATE tickets SET status='fermé', closed_at=?, closed_by=? WHERE id=? "
                                        "AND status!='fermé'", now(), member.id, t["id"]):
            return False
        name = f"ticket-{t['id']:04d}.html"
        (config.ARCHIVE_DIR / name).write_text(page, encoding="utf-8")
        guild = ch.guild
        owner = guild.get_member(t["user_id"]) or await self.bot.fetch_user(t["user_id"])
        e = log_card(f"🔒 Ticket n°{t['id']:04d} fermé · {emoji} {label}", config.COLOR_GREY, owner)
        e.add_field(name="👤 Ouvert par", value=f"<@{t['user_id']}>", inline=True)
        e.add_field(name="🔒 Fermé par", value=member.mention, inline=True)
        e.add_field(name="🙋 Pris en charge", value=f"<@{t['claimed_by']}>" if t["claimed_by"] else "personne",
                    inline=True)
        e.add_field(name="⏱️ Durée", value=f"ouvert <t:{t['created_at']}:R>", inline=True)
        e.add_field(name="💬 Messages", value=str(count), inline=True)
        e.add_field(name="📄 Copie", value="Fichier ci-dessous, à ouvrir dans le navigateur", inline=False)
        await send_log(guild, "archives_tickets", e, file=discord.File(io.BytesIO(page.encode()), filename=name))
        if isinstance(owner, discord.Member):
            await safe_dm(owner, embed=card(f"🔒 Ton ticket « {label} » est fermé",
                                            "Merci d'avoir contacté le staff de Moonasty ! Voici la copie de la "
                                            "conversation.", color, pose="dodo"),
                          file=discord.File(io.BytesIO(page.encode()), filename=name))
        await asyncio.sleep(5)
        await ch.delete(reason=f"Ticket fermé par {member}")
        return True

    @staticmethod
    async def transcript(ch: discord.TextChannel, t, label: str) -> tuple[str, int]:
        rows, count = [], 0
        async for m in ch.history(limit=None, oldest_first=True):
            count += 1
            text = html.escape(m.content or "").replace("\n", "<br>")
            for e in m.embeds:
                title, desc = plain(e)
                if title or desc:
                    text += f'<div class="embed"><b>{html.escape(title)}</b><br>' \
                            f'{html.escape(desc).replace(chr(10), "<br>")}</div>'
            for a in m.attachments:
                text += f'<div><a href="{html.escape(a.url)}">📎 {html.escape(a.filename)}</a></div>'
            bot = ' <span class="tag">BOT</span>' if m.author.bot else ""
            rows.append(f'<div class="msg"><img src="{m.author.display_avatar.url}"><div><div class="head">'
                        f'<b>{html.escape(m.author.display_name)}</b>{bot} '
                        f'<span class="time">{m.created_at:%d/%m/%Y %H:%M}</span></div>{text}</div></div>')
        page = f"""<!doctype html><html lang="fr"><meta charset="utf-8">
<title>Ticket n°{t['id']:04d} · {html.escape(label)}</title>
<style>body{{background:#313338;color:#dbdee1;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:24px}}
h1{{color:#fff;font-size:20px;margin:0 0 4px}}.sub{{color:#949ba4;margin-bottom:20px}}
.msg{{display:flex;gap:12px;padding:8px 0}}img{{width:40px;height:40px;border-radius:50%}}
.head b{{color:#fff}}.time{{color:#949ba4;font-size:12px}}.tag{{background:#5865f2;color:#fff;font-size:10px;
padding:1px 4px;border-radius:3px}}.embed{{border-left:4px solid #5865f2;background:#2b2d31;padding:8px 12px;
margin-top:4px;border-radius:4px}}a{{color:#00a8fc}}</style>
<h1>🎫 Ticket n°{t['id']:04d} · {html.escape(label)}</h1>
<div class="sub">Moonasty · {count} messages</div>{''.join(rows)}</html>"""
        return page, count

    # -------------------------------------------------------------- commandes
    @ticket.command(name="add", description="Ajouter un membre à ce ticket")
    async def add(self, interaction: discord.Interaction, membre: discord.Member):
        t = await self.get_ticket(interaction.channel.id)
        if t is None or not can_handle(interaction.user, t["type"]):
            return await interaction.response.send_message("⛔ Utilisable par le staff, dans un ticket.", ephemeral=True)
        await interaction.channel.set_permissions(membre, view_channel=True, send_messages=True,
                                                  read_message_history=True)
        await interaction.response.send_message(embed=card("➕ Membre ajouté", f"{membre.mention} a rejoint le "
                                                                              "ticket.", config.COLOR_OK))

    @ticket.command(name="remove", description="Retirer un membre de ce ticket")
    async def remove(self, interaction: discord.Interaction, membre: discord.Member):
        t = await self.get_ticket(interaction.channel.id)
        if t is None or not can_handle(interaction.user, t["type"]):
            return await interaction.response.send_message("⛔ Utilisable par le staff, dans un ticket.", ephemeral=True)
        await interaction.channel.set_permissions(membre, overwrite=None)
        await interaction.response.send_message(embed=card("➖ Membre retiré", f"{membre.mention} n'a plus accès "
                                                                              "au ticket.", config.COLOR_GREY))

    @ticket.command(name="close", description="Fermer ce ticket")
    async def close_cmd(self, interaction: discord.Interaction):
        await self.close_ticket(interaction)


async def setup(bot):
    await bot.add_cog(Tickets(bot))
