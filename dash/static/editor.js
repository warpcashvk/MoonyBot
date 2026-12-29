"use strict";
/* Éditeur de messages : mise en forme Discord, aperçu en direct, modèles, publication. */

// ---------------------------------------------------------------- mise en forme Discord -> éléments
const MD = /(`{1,2})([^`]+?)\1|\\([*_~|`>#\-[\]()\\])|\*\*\*([^]+?)\*\*\*|\*\*([^]+?)\*\*|__([^]+?)__|~~([^]+?)~~|\|\|([^]+?)\|\||\*([^*\n]+?)\*|(?<![\p{L}\d])_([^_\n]+?)_(?![\p{L}\d])|<@&(\d+)>|<@!?(\d+)>|<#(\d+)>|<t:(-?\d{1,12})(?::([tTdDfFR]))?>|<(a?):(\w{2,32}):(\d+)>|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>]+)/u;
function mdInline(text, depth = 0) {
  const out = [];
  while (text) {
    const m = depth > 12 ? null : MD.exec(text);
    if (!m) { out.push(text); break; }
    if (m.index) out.push(text.slice(0, m.index));
    text = text.slice(m.index + m[0].length);
    const sub = t => mdInline(t, depth + 1), b = t => h("strong", {}, sub(t)), M = S.meta || {};
    if (m[2] != null) out.push(h("code", {}, m[2]));
    else if (m[3] != null) out.push(m[3]);
    else if (m[4] != null) out.push(h("em", {}, b(m[4])));
    else if (m[5] != null) out.push(b(m[5]));
    else if (m[6] != null) out.push(h("u", {}, sub(m[6])));
    else if (m[7] != null) out.push(h("s", {}, sub(m[7])));
    else if (m[8] != null) out.push(h("span", { class: "sp", title: "Texte caché" }, sub(m[8])));
    else if (m[9] != null || m[10] != null) out.push(h("em", {}, sub(m[9] ?? m[10])));
    else if (m[11]) { const r = (M.roles || []).find(x => x.id === m[11]); out.push(h("span", { class: "at" }, "@" + (r ? r.name : "rôle inconnu"))); }
    else if (m[12]) out.push(h("span", { class: "at" }, "@membre"));
    else if (m[13]) { const c = (M.channels || []).find(x => x.id === m[13]); out.push(h("span", { class: "at" }, "#" + (c ? c.name : "salon"))); }
    else if (m[14]) out.push(h("span", { class: "at" }, m[15] === "R" ? relative(+m[14]) : date(+m[14], true)));
    else if (m[18]) out.push(h("img", { class: "e", alt: ":" + m[17] + ":", src: `https://cdn.discordapp.com/emojis/${m[18]}.${m[16] ? "gif" : "png"}` }));
    else if (m[19]) out.push(h("a", { href: m[20], target: "_blank", rel: "noopener noreferrer" }, sub(m[19])));
    else if (m[21]) out.push(h("a", { href: m[21], target: "_blank", rel: "noopener noreferrer" }, m[21]));
  }
  return out;
}
function relative(t) {
  const d = t - Date.now() / 1000, a = Math.abs(d), u = a < 3600 ? [60, "minute"] : a < 86400 ? [3600, "hour"] : a < 2592000 ? [86400, "day"] : [2592000, "month"];
  return new Intl.RelativeTimeFormat("fr").format(Math.round(d / u[0]), u[1]);
}
function md(text) {
  const box = h("div", { class: "md" });
  for (const [i, part] of String(text || "").split(/```(?:[\w+-]*\n)?([^]*?)```/).entries()) {
    if (i % 2) { box.append(h("pre", {}, part.replace(/\u001b\[[\d;]*m/g, "").replace(/\n$/, ""))); continue; }
    if (!part) continue;
    const lines = part.replace(/^\n|\n$/g, "").split("\n");
    for (let k = 0; k < lines.length; k++) {
      const l = lines[k]; let m;
      if (l.startsWith(">>> ")) { box.append(h("div", { class: "q" }, md([l.slice(4), ...lines.slice(k + 1)].join("\n")))); break; }
      if ((m = /^(#{1,3}) (.+)/.exec(l))) box.append(h("h" + (m[1].length + 2), {}, mdInline(m[2])));
      else if ((m = /^-# (.+)/.exec(l))) box.append(h("div", { class: "sub" }, mdInline(m[1])));
      else if ((m = /^> ?(.*)/.exec(l))) box.append(h("div", { class: "q" }, mdInline(m[1]), "​"));
      else if ((m = /^\s*[-*] (.+)/.exec(l))) box.append(h("div", { class: "li" }, mdInline(m[1])));
      else box.append(h("div", {}, mdInline(l)));
    }
  }
  return box;
}
const fileUrl = ref => "/api/files/" + encodeURIComponent(ref);
function renderMessage(p, images) {
  const body = h("div", { class: "body" }, h("div", { class: "who" }, S.me.bot.name, " ", h("span", { class: "app" }, "APP"), h("span", {}, "maintenant")));
  if (p.ping) body.append(h("div", { class: "md" }, h("div", {}, h("span", { class: "at" }, "@" + p.ping))));
  if (p.content) body.append(md(p.content));
  for (const f of p.files || []) body.append(h("img", { class: "att", alt: "Image jointe", src: fileUrl(f) }));
  for (const u of images || []) body.append(h("img", { class: "att", alt: "Image jointe", src: u }));
  for (const e of p.embeds) {
    const m = h("div", { class: "m" });
    if (e.author) m.append(h("div", { class: "au" }, e.author_icon && h("img", { src: e.author_icon, alt: "" }), e.author));
    if (e.title) m.append(h("div", { class: "ti" + (e.url ? " l" : "") }, mdInline(e.title)));
    if (e.description) m.append(md(e.description));
    if (e.fields.length) {
      const fs = h("div", { class: "fs" });
      for (let i = 0; i < e.fields.length;) {
        let n = 1;
        if (e.fields[i].inline) while (n < 3 && e.fields[i + n] && e.fields[i + n].inline) n++;
        for (let k = 0; k < n; k++, i++) fs.append(h("div", { class: "w" + (e.fields[i].inline && n > 1 ? 12 / n : 12) }, h("b", {}, mdInline(e.fields[i].name || "…")), md(e.fields[i].value || "…")));
      }
      m.append(fs);
    }
    body.append(h("div", { class: "em" + (e.thumbnail ? " th" : ""), css: { "--c": hex(e.color) } }, m, e.thumbnail && h("img", { class: "thumb", src: e.thumbnail, alt: "" }), e.image && h("img", { class: "big", src: e.image, alt: "" }),
      (e.footer || e.timestamp) && h("div", { class: "ft" }, [e.footer, e.timestamp && date(Date.now() / 1000)].filter(Boolean).join(" • "))));
  }
  if (p.buttons.length) body.append(h("div", { class: "bt" }, p.buttons.map(b => h("span", {}, b.label || "Bouton", " ↗"))));
  return h("div", { class: "dc" }, h("img", { src: S.me.bot.avatar, alt: "" }), body);
}

// ---------------------------------------------------------------- modèles de départ
const newEmbed = (o = {}) => ({ title: "", url: "", description: "", color: 0x6a82e0, author: "", author_icon: "", footer: "", image: "", thumbnail: "", timestamp: false, fields: [], ...o });
const newPayload = (o = {}) => ({ content: "", embeds: [], buttons: [], files: [], ping: "", ...o });
const STARTERS = [
  ["Annonce", () => newPayload({ ping: "🔔 Annonces", embeds: [newEmbed({ title: "Titre de l'annonce", description: "Présente ici l'information principale en une ou deux phrases.\n\n### Ce qui change\n- premier point\n- deuxième point\n\nDes questions ? Ouvre un ticket !", footer: "L'équipe Moonasty", timestamp: true })] })],
  ["Événement", () => newPayload({ ping: "📅 Événements", embeds: [newEmbed({ title: "Nom de l'événement", color: 0xf2d49b, description: "Explique en quelques mots ce qu'on va faire ensemble.", fields: [{ name: "Quand", value: "Samedi à 21 h", inline: true }, { name: "Où", value: "Vocal général", inline: true }, { name: "À gagner", value: "Surprise !", inline: true }], footer: "Réagis pour dire que tu viens" })] })],
  ["Recrutement", () => newPayload({ embeds: [newEmbed({ title: "Moonasty recrute !", color: 0xf2a33a, description: "Une guilde **soudée** et **active** t'attend.\n\n> Ambiance chill, entraide et projets communs.", fields: [{ name: "On cherche", value: "- des joueurs motivés\n- une présence régulière", inline: true }, { name: "Postuler", value: "Remplis le formulaire dans le salon candidature.", inline: true }] })] })],
  ["Information", () => newPayload({ embeds: [newEmbed({ title: "Bon à savoir", color: 0xaac3f5, description: "Ton texte ici." })] })],
];
const EMO = "🌙 ⭐ ✨ 🌊 🏝️ 🏮 ⚔️ 🛡️ 🏹 👑 💎 💰 💸 🎁 🎉 🎊 🏆 🥇 📢 📣 📅 🕐 📍 📌 📜 📝 📋 📚 💡 🔥 ❤️ 💙 👍 👀 🙌 🤝 ✅ ❌ ⚠️ ❓ ❗ 🔔 🔒 🔑 🔗 🚀 🎮 🎯 ⛏️ 🪓 🏗️ 🌾 🐉 🎙️ 📸 ➡️ ⬇️ 🔵 🟢 🟡 🔴 🟣".split(" ");

// ---------------------------------------------------------------- éditeur
const DRAFT = "mb_brouillon";
let pendingLoad = null;                       // message à ouvrir depuis une autre page
function readDraft() { try { const d = JSON.parse(localStorage.getItem(DRAFT)); return d && Array.isArray(d.embeds) ? { ...newPayload(), ...d } : null; } catch { return null; } }
function openInEditor(payload, extra = {}) { pendingLoad = { payload: structuredClone(payload), ...extra }; if (location.hash === "#messages") go(); else location.hash = "messages"; }

PAGES.messages = async (page, alive) => {
  const M = await meta(), E = { p: null, channel: M.default_channel, edit: null, images: [], template: null };
  if (!alive()) return;
  if (pendingLoad) { E.p = pendingLoad.payload; E.template = pendingLoad.template || null; E.edit = pendingLoad.edit || null; E.images = pendingLoad.images || []; E.channel = pendingLoad.channel || E.channel; pendingLoad = null; }
  else E.p = readDraft() || STARTERS[0][1]();
  if (!M.channels.some(c => c.id === E.channel)) E.channel = M.channels[0] && M.channels[0].id;
  if (!M.channels.length) return fill(page, head("Messages"), h("div", { class: "notice" }, "Tu ne peux écrire dans aucun salon."));

  const prev = h("div"), form = h("div", { class: "stack" }), count = h("span", { class: "small muted num" });
  let last = null;                             // dernier champ utilisé, pour insérer les émojis
  const draw = () => {
    fill(prev, renderMessage(E.p, E.images));
    const n = E.p.embeds.reduce((t, e) => t + e.title.length + e.description.length + e.author.length + e.footer.length + e.fields.reduce((x, f) => x + f.name.length + f.value.length, 0), 0);
    count.textContent = `Texte ${E.p.content.length}/2000 · cadres ${n}/6000`;
    count.classList.toggle("bad", n > 6000 || E.p.content.length > 2000);
    if (!E.edit) try { localStorage.setItem(DRAFT, JSON.stringify(E.p)); } catch { /* stockage indisponible */ }
  };
  const bind = (el, obj, key) => { el.value = obj[key] || ""; el.addEventListener("input", () => { obj[key] = el.value; draw(); }); el.addEventListener("focus", () => { last = el; }); return el; };
  const put = (el, before, after = "") => {
    const a = el.selectionStart ?? el.value.length, b = el.selectionEnd ?? a, sel = el.value.slice(a, b);
    el.setRangeText(before + (sel || (after ? "texte" : "")) + after, a, b, "end");
    if (after && !sel) el.setSelectionRange(a + before.length, a + before.length + 5);
    el.dispatchEvent(new Event("input")); el.focus();
  };
  const area = (obj, key, max, rows) => {
    const t = bind(h("textarea", { maxLength: max, rows: rows || 5 }), obj, key), line = pre => () => { const a = t.value.lastIndexOf("\n", t.selectionStart - 1) + 1; t.setRangeText(pre, a, a, "end"); t.dispatchEvent(new Event("input")); t.focus(); };
    const b = (txt, title, fn) => h("button", { type: "button", title, "aria-label": title, onclick: fn }, txt);
    return h("div", { class: "stack tight" }, h("div", { class: "tools" }, b(h("b", {}, "G"), "Gras", () => put(t, "**", "**")), b(h("i", {}, "I"), "Italique", () => put(t, "*", "*")), b(h("u", {}, "S"), "Souligné", () => put(t, "__", "__")), b(h("s", {}, "B"), "Barré", () => put(t, "~~", "~~")),
      b("T1", "Grand titre", line("# ")), b("T2", "Titre moyen", line("## ")), b("T3", "Petit titre", line("### ")), b(icon("liste"), "Liste", line("- ")), b(icon("citation"), "Citation", line("> ")), b(icon("code"), "Code", () => put(t, "`", "`")), b(icon("cache"), "Texte caché", () => put(t, "||", "||")), b(icon("lien"), "Lien", () => put(t, "[", "](https://)")),
      b(icon("salon"), "Mentionner un salon", () => pickChannel(id => put(t, `<#${id}>`))), b(icon("horloge"), "Date et heure", () => pickDate(ts => put(t, `<t:${ts}:f>`))), b(icon("visage"), "Émojis", () => { last = t; pickEmoji(x => put(t, x)); })), t);
  };
  const pickChannel = fn => modal((box, close) => { const s = select(M.channels.map(c => [c.id, c.name])); add(box, [h("h2", {}, "Mentionner un salon"), s, h("div", { class: "row" }, btn("Insérer", () => { close(); fn(s.value); }, "main-b"), btn("Annuler", close))]); });
  const pickDate = fn => modal((box, close) => { const i = h("input", { type: "datetime-local", required: true }); add(box, [h("h2", {}, "Insérer une date"), h("p", { class: "muted" }, "Chaque membre la voit dans son propre fuseau horaire."), h("form", { class: "stack", onsubmit: e => { e.preventDefault(); close(); fn(Math.floor(new Date(i.value).getTime() / 1000)); } }, i, h("div", { class: "row" }, h("button", { class: "btn main-b" }, "Insérer"), btn("Annuler", close)))]); });
  const pickEmoji = fn => modal((box, close) => {
    const one = (label, v) => h("button", { type: "button", title: v, onclick: () => { close(); fn(v); } }, label);
    add(box, [h("h2", {}, "Émojis"), M.emojis.length && h("div", { class: "emojis" }, M.emojis.map(e => one(h("img", { src: `https://cdn.discordapp.com/emojis/${e.id}.png`, alt: e.name, loading: "lazy" }), `<${e.animated ? "a" : ""}:${e.name}:${e.id}>`))), h("div", { class: "emojis" }, EMO.map(x => one(x, x))), btn("Fermer", close)]);
  });

  const redraw = () => { fill(form, build()); draw(); };
  const load = (p, o = {}) => { E.p = { ...newPayload(), ...structuredClone(p) }; E.edit = o.edit || null; E.images = o.images || []; E.template = o.template || null; redraw(); scrollTo(0, 0); };
  const swap = (arr, i, d) => { const j = i + d; if (j < 0 || j >= arr.length) return; [arr[i], arr[j]] = [arr[j], arr[i]]; redraw(); };

  function embedForm(e, i) {
    const block = h("div", { class: "block", css: { "--c": hex(e.color) } }), color = h("input", { type: "color", value: hex(e.color), title: "Autre couleur", "aria-label": "Autre couleur" });
    const sw = h("div", { class: "swatches" });
    const setColor = n => { e.color = n; block.style.setProperty("--c", hex(n)); color.value = hex(n); sw.querySelectorAll("button").forEach(b => b.classList.toggle("on", +b.dataset.n === n)); draw(); };
    add(sw, [M.colors.map(([name, n]) => h("button", { type: "button", title: name, "aria-label": "Couleur " + name, "data-n": n, class: n === e.color ? "on" : "", css: { background: hex(n) }, onclick: () => setColor(n) })), color]);
    color.addEventListener("input", () => setColor(parseInt(color.value.slice(1), 16)));
    const ts = h("input", { type: "checkbox", checked: e.timestamp, onchange: () => { e.timestamp = ts.checked; draw(); } });
    const inp = (key, max, ph) => bind(h("input", { maxLength: max, placeholder: ph || "" }), e, key);
    return add(block, [
      h("div", { class: "row between" }, h("h2", {}, E.p.embeds.length > 1 ? `Cadre ${i + 1}` : "Cadre"), h("div", { class: "row" }, i > 0 && btn("↑", () => swap(E.p.embeds, i, -1), "mini ghost", { title: "Monter", "aria-label": "Monter le cadre" }), i < E.p.embeds.length - 1 && btn("↓", () => swap(E.p.embeds, i, 1), "mini ghost", { title: "Descendre", "aria-label": "Descendre le cadre" }), E.p.embeds.length < 10 && btn("Dupliquer", () => { E.p.embeds.splice(i + 1, 0, structuredClone(e)); redraw(); }, "mini ghost"), btn("Retirer", () => { E.p.embeds.splice(i, 1); redraw(); }, "mini ghost"))),
      sw, field("Titre", inp("title", 256)), h("div", { class: "f" }, h("span", { class: "small muted" }, "Texte"), area(e, "description", 4096, 7)),
      e.fields.map((f, k) => h("div", { class: "stack tight" }, h("div", { class: "row nowrap" }, h("div", { class: "grow" }, bind(h("input", { maxLength: 256, placeholder: "Titre du champ", "aria-label": "Titre du champ" }), f, "name")), h("label", { class: "check" }, h("input", { type: "checkbox", checked: f.inline, onchange: ev => { f.inline = ev.target.checked; draw(); } }), "Côte à côte"), btn(icon("fermer"), () => { e.fields.splice(k, 1); redraw(); }, "mini ghost", { "aria-label": "Retirer le champ" })), bind(h("textarea", { maxLength: 1024, rows: 2, placeholder: "Texte du champ", "aria-label": "Texte du champ" }), f, "value"))),
      e.fields.length < 25 && h("div", {}, btn("+ Ajouter un champ", () => { e.fields.push({ name: "", value: "", inline: true }); redraw(); }, "mini")),
      h("details", { class: "more", open: !!(e.image || e.thumbnail || e.author || e.footer || e.url) }, h("summary", {}, "Images, auteur et pied de cadre"), h("div", { class: "stack" },
        h("div", { class: "two" }, field("Grande image (lien https)", inp("image", 1000, "https://…")), field("Vignette à droite (lien https)", inp("thumbnail", 1000, "https://…"))),
        h("div", { class: "two" }, field("Auteur", inp("author", 256)), field("Icône de l'auteur (lien https)", inp("author_icon", 1000, "https://…"))),
        h("div", { class: "two" }, field("Pied de cadre", inp("footer", 2048)), field("Lien du titre", inp("url", 1000, "https://…"))),
        h("label", { class: "check" }, ts, "Afficher la date d'envoi")))]);
  }

  function images() {
    const up = h("input", { type: "file", accept: "image/png,image/jpeg,image/gif,image/webp", hidden: true });
    const addFile = ref => { if (E.p.files.length >= 4) return toast("4 images jointes maximum.", true); if (!E.p.files.includes(ref)) E.p.files.push(ref); redraw(); };
    up.addEventListener("change", async () => {
      const f = up.files[0]; if (!f) return;
      if (f.size > 8 * 1024 * 1024) return toast("Image trop lourde (8 Mo maximum).", true);
      try { addFile((await api("POST", "/api/files", f, f.type || "application/octet-stream")).name); } catch (e) { fail(e); }
    });
    return h("div", { class: "stack" }, h("p", { class: "small muted" }, "Les images jointes s'affichent en grand au-dessus des cadres."),
      E.p.files.length > 0 && h("div", { class: "thumbs" }, E.p.files.map((f, i) => h("div", { class: "t" }, h("img", { src: fileUrl(f), alt: "Image jointe " + (i + 1) }), btn(icon("fermer"), () => { E.p.files.splice(i, 1); redraw(); }, "mini", { "aria-label": "Retirer l'image" })))),
      h("div", { class: "row" }, up, btn("Ajouter une image", () => up.click(), "mini"), btn("Choisir une bannière", () => modal((box, close) => add(box, [h("h2", {}, "Bannières du serveur"), h("div", { class: "thumbs" }, M.banners.map(b => h("button", { type: "button", title: b, onclick: () => { close(); addFile("banniere:" + b); } }, h("img", { src: fileUrl("banniere:" + b), alt: "Bannière " + b, loading: "lazy" })))), btn("Fermer", close)])), "mini")));
  }

  function build() {
    const ch = select(M.channels.map(c => [c.id, (c.cat ? c.cat + " › " : "") + c.name]), E.channel, v => { E.channel = v; }); ch.disabled = !!E.edit;
    const ping = select([["", "Personne"], ...M.pings.map(p => [p, p]), ...(S.me.level >= 3 ? [["everyone", "@everyone (code 2FA demandé)"]] : [])], E.p.ping, v => { E.p.ping = v; draw(); });
    const out = [];
    if (E.edit) out.push(h("div", { class: "notice row between" }, h("span", {}, "Tu modifies un message déjà publié. Personne ne sera notifié."), btn("Arrêter", () => load(readDraft() || newPayload()), "mini")));
    out.push(h("div", { class: "panel stack" }, h("div", { class: "two" }, field("Salon", ch), !E.edit && field("Mentionner", ping)), h("div", { class: "f" }, h("span", { class: "small muted" }, "Texte au-dessus (facultatif)"), area(E.p, "content", 2000, 3))));
    out.push(h("div", { class: "stack" }, E.p.embeds.map(embedForm), E.p.embeds.length < 10 && h("div", {}, btn("+ Ajouter un cadre", () => { E.p.embeds.push(newEmbed()); redraw(); }))));
    if (!E.edit) out.push(h("details", { class: "panel more", open: E.p.files.length > 0 }, h("summary", {}, "Images et bannières"), images()));
    out.push(h("details", { class: "panel more", open: E.p.buttons.length > 0 }, h("summary", {}, "Boutons vers un lien"), h("div", { class: "stack" }, E.p.buttons.map((b, k) => h("div", { class: "row nowrap" }, h("div", { class: "grow" }, bind(h("input", { maxLength: 80, placeholder: "Texte du bouton", "aria-label": "Texte du bouton" }), b, "label")), h("div", { class: "grow" }, bind(h("input", { maxLength: 512, placeholder: "https://…", "aria-label": "Lien du bouton" }), b, "url")), btn(icon("fermer"), () => { E.p.buttons.splice(k, 1); redraw(); }, "mini ghost", { "aria-label": "Retirer le bouton" }))), E.p.buttons.length < 5 && h("div", {}, btn("+ Ajouter un bouton", () => { E.p.buttons.push({ label: "", url: "" }); redraw(); }, "mini")))));
    return out;
  }

  async function publish() {
    const name = M.channels.find(c => c.id === E.channel).name;
    if (E.edit) { const r = await post(`/api/messages/${E.edit.channel}/${E.edit.id}`, { payload: E.p }); toast(r.message); return; }
    if (!await confirmBox("Publier maintenant ?", `Salon : #${name}\nMention : ${E.p.ping || "personne"}`, "Publier")) return;
    const r = await post("/api/messages/send", { channel: E.channel, payload: E.p });
    toast(r.message);
  }
  const test = async () => toast((await post("/api/messages/test", { payload: E.p })).message);
  async function saveTpl() {
    const name = await askText(E.template ? "Mettre à jour le modèle" : "Enregistrer comme modèle", "Nom du modèle", { value: E.template ? E.template.name : "" });
    if (name == null) return;
    const r = await post("/api/templates", { id: E.template && E.template.name === name ? E.template.id : null, name, payload: E.p });
    E.template = { id: r.id, name }; toast("Modèle enregistré.");
  }
  const plan = () => modal((box, close) => {
    const d = new Date(Date.now() + 3600000), pad = n => String(n).padStart(2, "0");
    const when = h("input", { type: "datetime-local", required: true, value: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00` });
    const rep = select([["none", "Une seule fois"], ["daily", "Tous les jours"], ["weekly", "Toutes les semaines"], ["monthly", "Tous les mois"]], "none"), name = h("input", { maxLength: 60, required: true, value: (E.p.embeds[0] && E.p.embeds[0].title || E.p.content).slice(0, 50) });
    add(box, [h("h2", {}, "Programmer ce message"), h("p", { class: "muted" }, "Heure de Paris. Le bot doit être allumé à ce moment-là."), h("form", { class: "stack", onsubmit: async e => { e.preventDefault(); try { const r = await post("/api/schedule", { name: name.value, channel: E.channel, when: when.value, repeat: rep.value, payload: E.p }); close(); toast(r.message); location.hash = "programme"; } catch (x) { fail(x); } } },
      field("Nom (pour s'y retrouver)", name), h("div", { class: "two" }, field("Date et heure", when), field("Répétition", rep)), h("div", { class: "row" }, h("button", { class: "btn main-b" }, "Programmer"), btn("Annuler", close)))]);
  });
  const library = () => modal(async (box, close) => {
    const list = h("div", { class: "list" }, empty("Chargement…"));
    add(box, [h("h2", {}, "Partir d'un modèle"), h("div", { class: "row" }, btn("Message vide", () => { close(); load(newPayload()); }, "mini"), STARTERS.map(([n, f]) => btn(n, () => { close(); load(f()); }, "mini"))), h("h2", {}, "Modèles enregistrés"), list, btn("Fermer", close)]);
    try {
      const r = await get("/api/templates");
      fill(list, r.templates.length ? r.templates.map(t => { const row = h("div", { class: "item" }, h("div", { class: "grow" }, h("div", { class: "clip" }, t.name), h("div", { class: "small muted" }, `${t.by ? t.by.name : ""} · ${date(t.at)}`)), btn("Ouvrir", () => { close(); load(t.payload, { template: { id: t.id, name: t.name } }); }, "mini"), btn("Supprimer", async () => { if (await confirmBox("Supprimer ce modèle ?", t.name, "Supprimer", true)) { await post(`/api/templates/${t.id}/delete`); row.remove(); toast("Modèle supprimé."); } }, "mini ghost")); return row; }) : empty("Aucun modèle pour l'instant."));
    } catch (e) { fill(list, h("p", { class: "bad" }, e.message)); }
  });
  const existing = () => modal((box, close) => {
    const list = h("div", { class: "list" }), ch = select(M.channels.map(c => [c.id, c.name]), E.channel, look);
    async function look() {
      fill(list, empty("Chargement…"));
      try {
        const cid = ch.value, r = await get("/api/messages?channel=" + cid);
        if (cid !== ch.value) return;
        fill(list, r.messages.length ? r.messages.map(m => h("button", { type: "button", class: "item", onclick: async () => { try { const x = await get(`/api/messages/${cid}/${m.id}`); close(); E.channel = cid; load(x.payload, { edit: { channel: cid, id: m.id }, images: x.images }); } catch (e) { fail(e); } } }, h("div", { class: "grow" }, h("div", { class: "clip" }, m.title), h("div", { class: "small muted" }, date(m.at))))) : empty("Aucun message modifiable ici. Les panneaux gérés automatiquement par le bot n'apparaissent pas."));
      } catch (e) { fill(list, h("p", { class: "bad" }, e.message)); }
    }
    add(box, [h("h2", {}, "Modifier un message du bot"), field("Salon", ch), list, btn("Fermer", close)]);
    look();
  });

  fill(page, head("Messages", "Crée une annonce, regarde le rendu, teste-la en privé, puis publie.", btn("Modèles", library), btn("Modifier un message publié", existing)),
    h("div", { class: "editor" }, form, h("div", { class: "preview stack" }, h("div", { class: "row between" }, h("h2", {}, "Aperçu Discord"), count), prev,
      h("div", { class: "row" }, btn("Publier", publish, "main-b"), btn("M'envoyer un test", test), btn("Programmer", plan), btn("Enregistrer le modèle", saveTpl)))));
  redraw();
};
