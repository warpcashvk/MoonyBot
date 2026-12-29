"use strict";
/* Pages du tableau de bord (sauf l'éditeur de messages). */

// ---------------------------------------------------------------- graphique en colonnes
const NS = "http://www.w3.org/2000/svg";
function s(name, attrs, ...kids) { const el = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); add(el, kids); return el; }
function niceMax(v) { if (v <= 4) return 4; const p = 10 ** Math.floor(Math.log10(v)); return [1, 2, 4, 5, 10].map(x => x * p).find(x => x >= v); }
function bars(rows, series) {
  // redessiné à la largeur réelle : le texte garde toujours sa taille
  const box = h("div", { class: "chartbox" }); let w = 0;
  new ResizeObserver(([e]) => { const n = Math.round(e.contentRect.width); if (n > 100 && n !== w) { w = n; fill(box, drawBars(rows, series, n)); } }).observe(box);
  const fmt = d => new Date(d + "T12:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short" }), n = series.length;
  return h("div", {}, n > 1 && h("div", { class: "legend" }, series.map((x, k) => h("span", {}, h("i", { class: "k" + (k + 1) }), x.label))), box,
    h("details", { class: "data" }, h("summary", {}, "Voir les chiffres"), h("div", { class: "table" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Jour"), series.map(x => h("th", { class: "r" }, x.label)))), h("tbody", {}, rows.slice().reverse().map(r => h("tr", {}, h("td", {}, fmt(r.day)), series.map(x => h("td", { class: "r num" }, r[x.key])))))))));
}
function drawBars(rows, series, W) {
  const H = 180, L = 40, B = 20, T = 8, max = niceMax(Math.max(0, ...rows.flatMap(r => series.map(x => r[x.key])))), y = v => T + (H - T - B) * (1 - v / max), step = (W - L) / rows.length, n = series.length;
  const bw = Math.min(24, (step - 4 - 2 * (n - 1)) / n), svg = s("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": series.map(x => x.label).join(" et ") + " par jour sur 30 jours" });
  for (const v of [0, max / 2, max]) svg.append(s("line", { class: "grid", x1: L, x2: W, y1: y(v), y2: y(v) }), s("text", { x: L - 7, y: y(v) + 4, "text-anchor": "end" }, v.toLocaleString("fr-FR")));
  const fmt = d => new Date(d + "T12:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
  let tip = null; const hide = () => { if (tip) tip.remove(); tip = null; };
  rows.forEach((r, i) => {
    const x0 = L + i * step, left = x0 + (step - n * bw - 2 * (n - 1)) / 2;
    series.forEach((se, k) => { const v = r[se.key]; if (!v) return; const x = left + k * (bw + 2), t = y(v), q = Math.min(4, bw / 2, y(0) - t); svg.append(s("path", { class: se.cls, d: `M${x},${y(0)}V${t + q}Q${x},${t} ${x + q},${t}H${x + bw - q}Q${x + bw},${t} ${x + bw},${t + q}V${y(0)}Z` })); });
    if (i % (W < 420 ? 10 : 7) === 2) svg.append(s("text", { x: x0 + step / 2, y: H - 4, "text-anchor": "middle" }, fmt(r.day)));
    const hit = s("rect", { class: "hit", x: x0, y: 0, width: step, height: H - B });
    hit.addEventListener("pointermove", e => { if (!tip) document.body.append(tip = h("div", { class: "tip" })); tip.textContent = fmt(r.day) + "\n" + series.map(x => `${x.label} : ${r[x.key].toLocaleString("fr-FR")}`).join("\n"); tip.style.left = Math.min(e.clientX + 14, innerWidth - 190) + "px"; tip.style.top = e.clientY + 14 + "px"; });
    hit.addEventListener("pointerleave", hide);
    svg.append(hit);
  });
  addEventListener("hashchange", hide, { once: true });
  return svg;
}
function person(u, sub, ...right) { return h("div", { class: "item" }, avatar(u), h("div", { class: "grow" }, h("div", { class: "clip" }, u ? u.name : "Inconnu"), sub && h("div", { class: "small muted wrap" }, sub)), right); }
const openBtn = u => u && btn("Fiche", () => openMember(u.id), "mini ghost");

// ---------------------------------------------------------------- accueil
PAGES.accueil = async (page, alive) => {
  const d = await get("/api/overview"); if (!alive()) return;
  setCounts(d);
  const card = (k, title, text, n, label) => allowed(k) && h("a", { class: "card", href: "#" + k }, h("img", { src: `/${k}.png`, alt: "" }), h("span", { class: "badge" }, icon(k)), h("div", { class: "txt" }, h("b", {}, title), h("p", {}, text), h("small", {}, h("b", { class: "num" }, n), " " + label)));
  const stat = (n, label, k) => h(k && allowed(k) ? "a" : "div", { class: "stat", href: k && allowed(k) ? "#" + k : undefined }, h("b", { class: "num" }, n), h("span", {}, label));
  const title = (t, k, more) => h("div", { class: "row between" }, h("h2", { class: "sec" }, t), k && allowed(k) && h("a", { class: "more", href: "#" + k }, more || "Voir tout"));
  const s = (n, one, many) => n > 1 ? many : one;
  fill(page, h("section", { class: "hero" }, h("img", { class: "moon", src: "/lune.png", alt: "" }), h("div", { class: "txt" }, h("p", { class: "cap" }, "Tableau de bord", h("i", { "aria-hidden": "true" }, "× × ×")), h("h1", {}, pixelText(S.me.server) || S.me.server), h("p", {}, `Bonjour ${S.me.user.name}. Bot en ligne depuis ${span(d.uptime)}${d.latency == null ? "" : `, réponse de Discord en ${d.latency} ms`}.`))),
    !S.me.secure && h("div", { class: "notice small" }, icon("alerte"), "Ce site fonctionne sans HTTPS : évite de t'y connecter depuis un Wi-Fi public."),
    d.raid && h("div", { class: "notice bad" }, icon("alerte"), "Le mode anti-raid est actif. Il se règle dans la page Réglages."),
    title("La guilde", "membres", "Tous les membres"),
    h("div", { class: "deck" }, card("guilde", "Guilde", "Ajoute, invite ou retire des membres.", d.guild_members, s(d.guild_members, "membre", "membres")), card("candidatures", "Candidatures", "Accepte ou refuse les demandes d'entrée.", d.apps, "à traiter"),
      card("moderation", "Modération", "Signalements, sanctions et bannissements.", d.reports, s(d.reports, "signalement ouvert", "signalements ouverts")), card("tickets", "Tickets", "Réponds aux demandes des membres.", d.tickets, s(d.tickets, "ticket ouvert", "tickets ouverts"))),
    title("En bref"),
    h("div", { class: "stats" }, stat(d.members, s(d.members, "membre sur Discord", "membres sur Discord"), "membres"), stat(d.guild_members, "dans la guilde", "guilde"), stat(d.voice, "en vocal"), stat(d.planned, s(d.planned, "message programmé", "messages programmés"), "programme")),
    title("Activité des 30 derniers jours"),
    h("div", { class: "grid2" }, h("div", { class: "panel" }, h("h2", {}, "Messages par jour"), bars(d.days, [{ key: "messages", label: "Messages", cls: "s1" }])),
      h("div", { class: "panel" }, h("h2", {}, "Arrivées et départs par jour"), bars(d.days, [{ key: "joins", label: "Arrivées", cls: "s1" }, { key: "leaves", label: "Départs", cls: "s2" }]))),
    title("Les plus actifs", "membres"),
    h("div", { class: "panel" }, d.top.length ? h("div", { class: "list" }, d.top.map((t, i) => h("div", { class: "item" }, h("span", { class: "muted num" }, i + 1), avatar(t.user), h("span", { class: "grow clip" }, t.user.name), h("span", { class: "small muted num" }, `niveau ${t.level}, ${t.messages.toLocaleString("fr-FR")} messages`)))) : empty("Pas encore de données.")));
};

// ---------------------------------------------------------------- membres
async function memberList(page, alive, title, text, filters, start, ...extra) {
  let flt = start, timer, asked = 0; const box = h("div", { class: "list" }), tabs = h("div", { class: "tabs" }), info = h("p", { class: "small muted" }), q = h("input", { type: "search", placeholder: "Pseudo Discord, pseudo en jeu ou identifiant", "aria-label": "Rechercher un membre" });
  async function load() {
    const my = ++asked, r = await get(`/api/members?filter=${flt}&q=${encodeURIComponent(q.value)}`);
    if (!alive() || my !== asked) return;
    fill(tabs, filters.map(([k, l]) => h("button", { type: "button", class: k === flt ? "on" : "", onclick: () => { flt = k; load().catch(fail); } }, `${l} (${r.counts[k]})`)));
    info.textContent = r.found > r.members.length ? `${r.found} résultats, les ${r.members.length} premiers sont affichés. Affine la recherche.` : "";
    fill(box, r.members.length ? r.members.map(m => h("button", { type: "button", class: "item", onclick: () => openMember(m.id) }, avatar(m), h("div", { class: "grow" }, h("div", { class: "clip" }, m.name, m.pseudo && h("span", { class: "muted" }, "  · en jeu : " + m.pseudo)), h("div", { class: "small muted clip" }, `@${m.tag} · niveau ${m.level}`)), m.timeout && tag("muet", "bad"), m.staff && tag(m.staff, "gold"), m.guild ? tag("Guilde", "ok") : m.visitor ? tag("Visiteur") : tag("Sans rôle"))) : empty("Personne ne correspond."));
  }
  if (S.find) { q.value = S.find; S.find = ""; }
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load().catch(fail), 250); });
  fill(page, head(title, text, ...extra), h("div", { class: "panel stack" }, q, tabs, info, box));
  await load();
}
PAGES.membres = (page, alive) => memberList(page, alive, "Membres", "Clique sur quelqu'un pour voir sa fiche et agir.", [["all", "Tous"], ["guild", "Guilde"], ["visitor", "Visiteurs"], ["none", "Sans rôle"], ["staff", "Staff"]], "all");

async function openMember(id) {
  let m; try { m = await get("/api/members/" + id); } catch (e) { return fail(e); }
  modal((box, close) => {
    const L = S.me.level, again = () => { close(); refresh(); openMember(id); };
    const act = (path, body, done) => post(path, body).then(r => { toast(r.message || done || "Fait."); again(); });
    const sanction = (kind, title, o = {}) => modal((b, c) => {
      const reason = h("textarea", { maxLength: 400, required: true }), dur = h("input", { placeholder: o.perm ? "Vide = définitif, sinon 3j, 1sem…" : "30min, 2h, 1j…", required: !!o.dur && !o.perm }), days = select([[0, "Aucun"], [1, "Dernier jour"], [3, "3 derniers jours"], [7, "7 derniers jours"]], 0);
      add(b, [h("h2", {}, title), h("p", { class: "muted" }, `${m.name} recevra la raison en message privé.`), h("form", { class: "stack", onsubmit: async e => { e.preventDefault(); const go = e.submitter; go.disabled = true; try { await act(`/api/members/${id}/sanction`, { kind, reason: reason.value, duration: dur.value, purge_days: +days.value }); c(); } catch (x) { fail(x); } finally { go.disabled = false; } } }, o.dur && field("Durée", dur), field("Raison", reason), o.purge && field("Messages à supprimer", days), h("div", { class: "row" }, h("button", { class: "btn danger" }, title), btn("Annuler", c)))]);
    });
    add(box, [h("div", { class: "row nowrap" }, avatar(m, "l"), h("div", { class: "grow" }, h("h1", { class: "clip" }, m.name), h("div", { class: "muted clip" }, "@" + m.tag)), btn("Fermer", close, "mini")),
      m.gone ? h("div", { class: "notice" }, "Cette personne n'est plus sur le serveur.") : h("div", { class: "row" }, m.staff && tag(m.staff, "gold"), m.guild ? tag("Membre de la guilde", "ok") : tag("Hors guilde"), m.timeout_until > 0 && tag("Muet jusqu'au " + date(m.timeout_until), "bad")),
      h("div", { class: "stack tight small" }, h("div", {}, h("span", { class: "muted" }, "Pseudo en jeu : "), m.pseudo || "non renseigné", " ", L >= 2 && !m.gone && btn("Modifier", async () => { const v = await askText("Pseudo en jeu", "Pseudo", { value: m.pseudo, max: 32 }); if (v) await act(`/api/members/${id}/pseudo`, { pseudo: v }, "Pseudo enregistré."); }, "mini ghost")), h("div", {}, h("span", { class: "muted" }, "Activité : "), `niveau ${m.level}, ${m.messages.toLocaleString("fr-FR")} messages`), !m.gone && h("div", {}, h("span", { class: "muted" }, "Sur le serveur depuis : "), day(m.joined), h("span", { class: "muted" }, " · compte créé : "), day(m.created)), m.infos && h("div", { class: "wrap" }, m.infos), h("div", { class: "muted" }, "Identifiant : " + m.id)),
      !m.gone && m.roles.length > 0 && h("div", { class: "row" }, m.roles.map(r => tag(r.name))),
      L >= 2 && !m.gone && h("div", { class: "row" }, m.guild ? btn("Retirer de la guilde", async () => { const reason = await askText("Retirer de la guilde", "Raison", { danger: true, ok: "Retirer", text: `${m.name} perd le rôle Membre et reste Visiteur.` }); if (reason) await act("/api/guild/remove", { id, reason }); }, "danger") : btn("Ajouter à la guilde", async () => { const pseudo = await askText("Ajouter à la guilde", "Pseudo en jeu (facultatif)", { value: m.pseudo, max: 32, optional: true, ok: "Ajouter", text: `${m.name} reçoit le rôle Membre et un message de bienvenue. Son arrivée est annoncée dans le salon de la guilde.` }); if (pseudo != null) await act("/api/guild/add", { id, pseudo }); }, "main-b")),
      m.blocked ? h("p", { class: "small muted" }, m.blocked) : h("div", { class: "row" }, !m.gone && [btn("Avertir", () => sanction("warn", "Avertir"), "mini"), m.timeout_until > 0 ? btn("Rendre la parole", () => act(`/api/members/${id}/sanction`, { kind: "untimeout", reason: "" }), "mini") : btn("Rendre muet", () => sanction("timeout", "Rendre muet", { dur: true }), "mini"), L >= 2 && btn("Expulser", () => sanction("kick", "Expulser"), "mini danger")], L >= 2 && btn("Bannir", () => sanction("ban", "Bannir", { dur: true, perm: true, purge: true }), "mini danger")),
      h("div", {}, h("div", { class: "row between" }, h("h2", {}, `Avertissements (${m.warns.length})`)), m.warns.length ? h("div", { class: "list" }, m.warns.map(w => h("div", { class: "item top" }, h("div", { class: "grow" }, h("div", { class: "wrap" }, w.reason), h("div", { class: "small muted" }, `${w.by ? w.by.name : "Automatique"} · ${date(w.at)}`)), L >= 2 && btn("Retirer", async () => { if (await confirmBox("Retirer cet avertissement ?", w.reason, "Retirer")) await act(`/api/warns/${w.id}/delete`, {}, "Avertissement retiré."); }, "mini ghost")))) : empty("Aucun.")),
      h("div", {}, h("div", { class: "row between" }, h("h2", {}, `Notes du staff (${m.notes.length})`), btn("Ajouter une note", async () => { const t = await askText("Nouvelle note", "Note (visible par le staff)", { long: true, max: 1000 }); if (t) await act(`/api/members/${id}/note`, { text: t }, "Note ajoutée."); }, "mini")), m.notes.length ? h("div", { class: "list" }, m.notes.map(n => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "wrap" }, n.text), h("div", { class: "small muted" }, `${n.by ? n.by.name : "?"} · ${date(n.at)}`))))) : empty("Aucune.")),
      h("div", {}, h("h2", {}, `Infractions automatiques (${m.infractions.length})`), m.infractions.length ? h("div", { class: "list" }, m.infractions.map(i => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", {}, i.rule), h("div", { class: "small muted wrap" }, i.content.slice(0, 200)), h("div", { class: "small muted" }, date(i.at)))))) : empty("Aucune."))]);
  }, true);
}

// ---------------------------------------------------------------- guilde
PAGES.guilde = async (page, alive) => {
  const top = h("div"), bottom = h("div", { class: "panel stack" });
  const invite = () => modal((box, close) => {
    const pseudo = h("input", { maxLength: 32 }), dis = h("input", { maxLength: 32, placeholder: "ex. moonisty32" });
    add(box, [h("h2", {}, "Inviter quelqu'un qui n'est pas sur le Discord"), h("p", { class: "muted" }, "Le bot crée un lien personnel, valable 7 jours et pour une seule personne. À son arrivée, elle devient Membre automatiquement."), h("form", { class: "stack", onsubmit: async e => { e.preventDefault(); try { const r = await post("/api/invites", { pseudo: pseudo.value, discord: dis.value }); fill(box, h("h2", {}, "Lien prêt"), h("p", { class: "muted" }, "Envoie-le seulement à la bonne personne."), h("input", { value: r.url, readOnly: true, onfocus: ev => ev.target.select(), "aria-label": "Lien d'invitation" }), h("div", { class: "row" }, btn("Terminé", () => { close(); refresh(); }, "main-b"))); } catch (x) { fail(x); } } },
      field("Pseudo en jeu", pseudo), field("Pseudo Discord (facultatif, plus sûr : le lien ne marche que pour ce compte)", dis), h("div", { class: "row" }, h("button", { class: "btn main-b" }, "Créer le lien"), btn("Annuler", close)))]);
  });
  const addSomeone = () => modal((box, close) => {
    let timer; const q = h("input", { type: "search", placeholder: "Rechercher un pseudo", "aria-label": "Rechercher" }), list = h("div", { class: "list" });
    const look = async () => { try { const r = await get("/api/members?filter=all&q=" + encodeURIComponent(q.value)), x = r.members.filter(m => !m.guild).slice(0, 12); fill(list, x.length ? x.map(m => person(m, "@" + m.tag, btn("Ajouter", async () => { if (!await confirmBox("Ajouter à la guilde ?", `${m.name} devient Membre, reçoit un message de bienvenue et son arrivée est annoncée.`, "Ajouter")) return; const z = await post("/api/guild/add", { id: m.id }); toast(z.message); close(); refresh(); }, "mini main-b"))) : empty("Personne ne correspond parmi les membres hors guilde.")); } catch (e) { fail(e); } };
    q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 250); });
    add(box, [h("h2", {}, "Ajouter quelqu'un déjà sur le Discord"), q, list, btn("Fermer", close)]); look();
  });
  fill(page, top, bottom);
  await memberList(top, alive, "Guilde", "Les membres de Moonasty. Clique sur quelqu'un pour le gérer.", [["guild", "Dans la guilde"], ["visitor", "Visiteurs"]], "guild", btn("Ajouter un membre", addSomeone, "main-b"), btn("Inviter un absent", invite));
  top.className = "page";
  const r = await get("/api/invites"); if (!alive()) return;
  fill(bottom, h("h2", {}, "Invitations personnelles"), r.invites.length ? h("div", { class: "list" }, r.invites.map(i => h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "clip" }, [i.pseudo, i.discord && "@" + i.discord].filter(Boolean).join(" · ")), h("div", { class: "small muted wrap" }, i.url ? `${i.url} · expire le ${date(i.expires)}` : `créée par ${i.by ? i.by.name : "?"} le ${date(i.at)}${i.used_by ? ` · utilisée par ${i.used_by.name}` : ""}`)), tag(i.status, i.status === "utilisée" ? "ok" : i.status === "à vérifier" ? "bad" : i.url ? "gold" : ""), i.url && btn("Annuler", async () => { if (await confirmBox("Annuler cette invitation ?", "Le lien ne marchera plus.", "Annuler l'invitation", true)) { await post(`/api/invites/${i.id}/revoke`); toast("Invitation annulée."); refresh(); } }, "mini ghost")))) : empty("Aucune invitation. Utilise « Inviter un absent » pour faire entrer quelqu'un qui n'est pas encore sur le Discord."));
};

// ---------------------------------------------------------------- candidatures
PAGES.candidatures = async (page, alive) => {
  const r = await get("/api/applications"); if (!alive()) return;
  const wait = r.applications.filter(a => a.status === "en attente"), done = r.applications.filter(a => a.status !== "en attente"); setCountsPart("apps", wait.length);
  const Q = [["experience", "Expérience"], ["dispos", "Disponibilités"], ["motivation", "Motivation"], ["autre", "Autre"]];
  const answers = a => Q.filter(([k]) => a.answers[k]).map(([k, l]) => h("div", {}, h("div", { class: "small muted" }, l), h("div", { class: "wrap" }, a.answers[k])));
  fill(page, head("Candidatures", "La décision est envoyée en message privé au candidat.", btn("Actualiser", refresh)),
    wait.length ? h("div", { class: "grid2" }, wait.map(a => h("div", { class: "panel stack" }, h("div", { class: "row nowrap" }, avatar(a.user), h("div", { class: "grow" }, h("h2", { class: "clip" }, a.answers.pseudo || a.user.name), h("div", { class: "small muted clip" }, `@${a.user.tag} · ${ago(a.at)}`)), openBtn(a.user)), !a.present && h("div", { class: "notice small" }, "Le candidat a quitté le serveur."), answers(a),
      h("div", { class: "row" }, btn("Accepter", async () => { if (!await confirmBox("Accepter cette candidature ?", `${a.user.name} devient Membre de la guilde.`, "Accepter")) return; toast((await post("/api/applications/" + a.id, { accepted: true })).message); refresh(); }, "main-b"), btn("Refuser", async () => { const reason = await askText("Refuser la candidature", "Raison (envoyée au candidat)", { long: true, max: 500, danger: true, ok: "Refuser" }); if (!reason) return; toast((await post("/api/applications/" + a.id, { accepted: false, reason })).message); refresh(); }, "danger"))))) : h("div", { class: "panel" }, empty("Aucune candidature en attente.")),
    done.length > 0 && h("div", { class: "panel" }, h("h2", {}, "Déjà traitées"), h("div", { class: "list" }, done.map(a => h("details", { class: "more item top" }, h("summary", {}, `${a.answers.pseudo || a.user.name} · ${a.status}${a.by ? " par " + a.by.name : ""} · ${date(a.at)}`), h("div", { class: "stack" }, answers(a)))))));
};
function setCountsPart(k, n) { document.querySelectorAll(`[data-c="${k}"]`).forEach(c => { c.textContent = n; c.hidden = !n; }); }

// ---------------------------------------------------------------- modération
PAGES.moderation = async (page, alive) => {
  const d = await get("/api/moderation"); if (!alive()) return;
  const open = d.reports.filter(r => r.status !== "classé"), box = h("div", { class: "panel" }), tabs = h("div", { class: "tabs" }); setCountsPart("reports", open.length);
  const setRep = async (r, status) => { await post("/api/reports/" + r.id, { status }); toast("Signalement mis à jour."); refresh(); };
  const views = {
    ["Signalements (" + open.length + ")"]: () => d.reports.length ? d.reports.map(r => h("div", { class: "item top" }, avatar(r.target), h("div", { class: "grow" }, h("div", {}, h("b", {}, r.target.name), " ", tag(r.status, r.status === "classé" ? "ok" : "gold")), h("div", { class: "wrap" }, r.reason), h("div", { class: "small muted" }, `par ${r.by.name} · ${date(r.at)}${r.handler ? " · suivi par " + r.handler.name : ""} `, r.link && h("a", { href: r.link, target: "_blank", rel: "noopener noreferrer" }, "voir le message"))), openBtn(r.target), r.status === "ouvert" && btn("Prendre en charge", () => setRep(r, "pris en charge"), "mini"), r.status !== "classé" && btn("Classer", () => setRep(r, "classé"), "mini"))) : empty("Aucun signalement."),
    ["Muets (" + d.timeouts.length + ")"]: () => d.timeouts.length ? d.timeouts.map(t => person(t.user, "jusqu'au " + date(t.until), openBtn(t.user))) : empty("Personne n'est muet."),
    "Messages supprimés": () => d.infractions.length ? d.infractions.map(i => person(i.user, `${i.rule} · ${date(i.at)}\n${i.content.slice(0, 240)}`, openBtn(i.user))) : empty("Aucune infraction automatique."),
    "Avertissements": () => d.warns.length ? d.warns.map(w => person(w.user, `${w.reason}\npar ${w.by ? w.by.name : "automatique"} · ${date(w.at)}`, openBtn(w.user))) : empty("Aucun avertissement."),
  };
  if (S.me.level >= 2) views["Bannis"] = async () => { const r = await get("/api/bans"); return r.bans.length ? r.bans.map(b => person(b.user, `${b.reason || "Sans raison"}${b.until ? " · jusqu'au " + date(b.until) : " · définitif"}`, btn("Lever", async () => { const reason = await askText("Lever le bannissement", "Raison", { optional: true, text: `${b.user.name} pourra revenir sur le serveur.` }); if (reason == null) return; await post(`/api/bans/${b.user.id}/lift`, { reason }); toast("Bannissement levé."); refresh(); }, "mini"))) : empty("Personne n'est banni."); };
  let n = 0;
  const show = async k => { const my = ++n; fill(tabs, Object.keys(views).map(v => h("button", { type: "button", class: v === k ? "on" : "", onclick: () => show(v).catch(fail) }, v))); fill(box, empty("Chargement…")); const c = await views[k](); if (my === n) fill(box, h("div", { class: "list" }, c)); };
  fill(page, head("Modération", "Pour sanctionner quelqu'un, ouvre sa fiche.", h("a", { class: "btn", href: "#membres" }, "Chercher un membre")), d.raid && h("div", { class: "notice bad" }, icon("alerte"), "Mode anti-raid actif."), tabs, box);
  await show(Object.keys(views)[0]);
};

// ---------------------------------------------------------------- tickets
PAGES.tickets = async (page, alive) => {
  const r = await get("/api/tickets"); if (!alive()) return;
  const open = r.tickets.filter(t => t.status !== "fermé"), closed = r.tickets.filter(t => t.status === "fermé"); setCountsPart("tickets", open.length);
  const num = t => `n°${String(t.id).padStart(4, "0")}`;
  fill(page, head("Tickets", "Seuls les types de tickets que ton grade peut traiter apparaissent.", btn("Actualiser", refresh)),
    h("div", { class: "panel" }, h("h2", {}, "Ouverts"), open.length ? h("div", { class: "list" }, open.map(t => person(t.user, `${t.label} · ${num(t)} · ${ago(t.at)}${t.claimed ? " · suivi par " + t.claimed.name : ""}`, tag(t.status, t.claimed ? "ok" : "gold"), btn("Ouvrir", () => openTicket(t), "mini")))) : empty("Aucun ticket ouvert.")),
    h("div", { class: "panel" }, h("h2", {}, "Archives"), closed.length ? h("div", { class: "list" }, closed.map(t => person(t.user, `${t.label} · ${num(t)} · fermé le ${date(t.closed_at)}${t.closed_by ? " par " + t.closed_by.name : ""}`, h("a", { class: "btn mini", href: `/api/tickets/${t.id}/archive`, target: "_blank", rel: "noopener" }, "Lire la copie")))) : empty("Aucune archive.")));
};
async function openTicket(t) {
  let d; try { d = await get("/api/tickets/" + t.id); } catch (e) { return fail(e); }
  modal((box, close) => {
    const chat = h("div", { class: "chat" }), reply = h("textarea", { maxLength: 3500, "aria-label": "Réponse" });
    const draw = () => { fill(chat, d.messages.map(m => h("div", { class: "m" }, avatar(m.author), h("div", {}, h("div", {}, h("b", {}, m.author.name), " ", m.author.bot && tag("BOT"), h("span", { class: "small muted" }, " " + date(m.at))), m.content && md(m.content), m.embeds.map(e => h("div", { class: "em", css: { "--c": hex(e.color) } }, e.title && h("b", {}, e.title), e.description && md(e.description))), m.files.map(f => f.image ? h("a", { href: f.url, target: "_blank", rel: "noopener noreferrer" }, h("img", { class: "file", src: f.url, alt: f.name, loading: "lazy" })) : h("div", {}, h("a", { href: f.url, target: "_blank", rel: "noopener noreferrer" }, icon("fichier"), f.name))))))); chat.scrollTop = chat.scrollHeight; };
    const reload = async () => { d = await get("/api/tickets/" + t.id); draw(); };
    add(box, [h("div", { class: "row nowrap between" }, h("h1", { class: "clip" }, `${t.label}`), btn("Fermer la fenêtre", close, "mini")), h("div", { class: "row" }, tag(d.status, d.claimed ? "ok" : "gold"), d.claimed ? h("span", { class: "small muted" }, "suivi par " + d.claimed.name) : btn("Prendre en charge", async () => { await post(`/api/tickets/${t.id}/claim`); toast("Ticket pris en charge."); close(); refresh(); openTicket(t); }, "mini"), btn("Actualiser", reload, "mini ghost")), chat,
      field("Répondre (envoyé par le bot, avec ton nom)", reply), h("div", { class: "row between" }, btn("Envoyer", async () => { if (!reply.value.trim()) return; await post(`/api/tickets/${t.id}/reply`, { text: reply.value }); reply.value = ""; await reload(); }, "main-b"), btn("Fermer le ticket", async () => { if (!await confirmBox("Fermer ce ticket ?", "La conversation est archivée et le salon supprimé.", "Fermer le ticket", true)) return; await post(`/api/tickets/${t.id}/close`); toast("Ticket fermé et archivé."); close(); refresh(); }, "danger"))]);
    setTimeout(draw);
  }, true);
}

// ---------------------------------------------------------------- messages programmés
PAGES.programme = async (page, alive) => {
  const [r] = await Promise.all([get("/api/schedule"), meta()]); if (!alive()) return;
  const card = x => h("div", { class: "panel stack" }, h("div", { class: "row between" }, h("h2", { class: "clip" }, x.name), tag(x.status, x.status === "prévu" ? "gold" : x.status === "envoyé" ? "ok" : x.status === "annulé" ? "" : "bad")), h("div", { class: "small muted" }, `#${x.channel} · ${date(x.next, true)} · ${x.repeat_label}${x.by ? " · par " + x.by.name : ""}`), x.info && h("p", { class: "small bad" }, x.info),
    h("details", { class: "more" }, h("summary", {}, "Voir le message"), renderMessage(x.payload)), h("div", { class: "row" }, btn("Reprendre dans l'éditeur", () => openInEditor(x.payload, { channel: x.channel_id }), "mini"), x.status === "prévu" && btn("Annuler l'envoi", async () => { if (await confirmBox("Annuler cet envoi ?", x.name, "Annuler l'envoi", true)) { await post(`/api/schedule/${x.id}/cancel`); toast("Envoi annulé."); refresh(); } }, "mini danger")));
  const next = r.schedule.filter(x => x.status === "prévu"), old = r.schedule.filter(x => x.status !== "prévu").reverse();
  fill(page, head("Messages programmés", "Crée un message dans l'éditeur, puis choisis « Programmer ».", h("a", { class: "btn main-b", href: "#messages" }, "Créer un message")), next.length ? h("div", { class: "grid2" }, next.map(card)) : h("div", { class: "panel" }, empty("Rien de programmé.")), old.length > 0 && [h("h2", {}, "Historique"), h("div", { class: "grid2" }, old.map(card))]);
};

// ---------------------------------------------------------------- Warp Cash
PAGES.warpcash = async (page, alive) => {
  const d = await get("/api/market"); if (!alive()) return;
  const name = x => h("td", {}, x.icon && h("img", { src: x.icon, alt: "" }), x.name, x.kind === "buy" && [" ", tag("rachat")]);
  const low = d.shops.filter(x => x.kind === "sell" && x.stock < 64);
  fill(page, head("Warp Cash", d.checked ? `Dernier contrôle ${ago(d.checked)}, toutes les ${d.every} minutes. Prix à l'unité.` : "Premier contrôle en cours, reviens dans une minute.", btn("Actualiser", refresh)),
    h("div", { class: "stats" }, [[d.shops.length, "shops"], [d.compared, "items comparés"], [d.issues.length, "prix battus"], [low.length, "stocks faibles"]].map(([n, l]) => h("div", { class: "stat" }, h("b", { class: "num" }, n), h("span", {}, l)))),
    h("div", { class: "panel" }, h("h2", {}, "Prix battus par un concurrent"), d.issues.length ? h("div", { class: "table" }, h("table", {}, h("thead", {}, h("tr", {}, ["Item", "Notre prix", "Son prix", "Écart", "Concurrent", "Où"].map((t, i) => h("th", { class: i > 0 && i < 4 ? "r" : "" }, t)))), h("tbody", {}, d.issues.map(x => h("tr", {}, name(x), h("td", { class: "r num" }, money(x.ours)), h("td", { class: "r num" }, money(x.price)), h("td", { class: "r num" }, `${x.kind === "sell" ? "−" : "+"}${x.gap.toLocaleString("fr-FR")} %`), h("td", {}, x.rival), h("td", { class: "muted" }, x.where)))))) : empty("Nous avons le meilleur prix partout.")),
    h("div", { class: "panel" }, h("h2", {}, "Nos shops, du plus vide au plus plein"), d.shops.length ? h("div", { class: "table" }, h("table", {}, h("thead", {}, h("tr", {}, ["Item", "Stock", "Prix", "Propriétaire", "Où", "État"].map((t, i) => h("th", { class: i === 1 || i === 2 ? "r" : "" }, t)))), h("tbody", {}, d.shops.map(x => h("tr", {}, name(x), h("td", { class: "r num" }, x.stock.toLocaleString("fr-FR")), h("td", { class: "r num" }, money(x.unit)), h("td", {}, x.owner), h("td", { class: "muted" }, x.where), h("td", {}, x.kind === "sell" && x.stock <= 0 ? tag("vide", "bad") : x.kind === "sell" && x.stock < 64 ? tag("stock faible", "gold") : x.beaten ? tag("prix battu", "bad") : tag("ok", "ok"))))))) : empty("Pas encore de données.")));
};

// ---------------------------------------------------------------- réglages
PAGES.reglages = async (page, alive) => {
  const d = await get("/api/settings"); if (!alive()) return;
  const inputs = new Map(), groups = [...new Set(d.settings.map(x => x.group))], words = h("textarea", { rows: 12, spellcheck: false, "aria-label": "Mots interdits" }); words.value = d.words;
  fill(page, head("Réglages", "Chaque enregistrement demande un code 2FA et est noté dans le journal."),
    h("div", { class: "panel row between" }, h("div", {}, h("h2", {}, "Mode anti-raid"), h("p", { class: "muted small" }, d.raid ? "Actif : vérification au maximum et règlement suspendu." : "Inactif. Il se déclenche seul en cas d'arrivées massives.")), btn(d.raid ? "Désactiver" : "Activer", async () => { if (!d.raid && !await confirmBox("Activer l'anti-raid ?", "Personne ne pourra accepter le règlement tant qu'il est actif.", "Activer", true)) return; await post("/api/raid", { on: !d.raid }); toast("Anti-raid mis à jour."); refresh(); }, d.raid ? "main-b" : "danger")),
    h("div", { class: "grid2" }, groups.map(g => h("div", { class: "panel stack" }, h("h2", {}, g), d.settings.filter(x => x.group === g).map(x => { const i = h("input", { value: x.value, inputMode: x.kind === "durees" ? "text" : "decimal" }); inputs.set(x.key, [i, String(x.value)]); return h("label", { class: "f" }, h("span", {}, x.label, x.help && h("span", { class: "small" }, " · " + x.help)), i); }))),
      h("div", { class: "panel stack" }, h("h2", {}, "Mots interdits"), h("p", { class: "small muted" }, "Un mot ou une expression par ligne. Accents et majuscules ignorés. Les lignes qui commencent par # sont des commentaires."), words, h("div", {}, btn("Enregistrer les mots", async () => { await post("/api/words", { words: words.value }); toast("Mots interdits enregistrés."); }, "main-b")))),
    h("div", {}, btn("Enregistrer les réglages", async () => { const changes = {}; for (const [k, [i, was]] of inputs) if (i.value.trim() !== was) changes[k] = i.value.trim(); if (!Object.keys(changes).length) return toast("Aucun changement."); toast((await post("/api/settings", { changes })).message); refresh(); }, "main-b")));
};

// ---------------------------------------------------------------- accès et journal
PAGES.acces = async (page, alive) => {
  const d = await get("/api/access"); if (!alive()) return;
  fill(page, head("Accès et journal", "Pour ajouter ou retirer quelqu'un, utilise /access sur le serveur Discord.", btn("Actualiser", refresh)),
    h("div", { class: "panel" }, h("h2", {}, "Personnes autorisées"), h("div", { class: "list" }, d.access.map(a => person(a.user, `${a.grade} · dernière connexion : ${a.last ? date(a.last) : "jamais"}`, a.online && tag("en ligne", "ok"), !a.active ? tag("suspendu", "bad") : a.twofa ? tag("2FA active", "ok") : tag("2FA à faire", "gold"), a.online && btn("Déconnecter", async () => { toast((await post(`/api/access/${a.user.id}/disconnect`)).message); refresh(); }, "mini ghost"))))),
    h("div", { class: "panel" }, h("h2", {}, "Journal (150 dernières entrées)"), d.audit.length ? h("div", { class: "list" }, d.audit.map(x => person(x.user, `${x.action}${x.detail ? " · " + x.detail : ""}`, h("span", { class: "small muted" }, date(x.at))))) : empty("Vide.")));
};
