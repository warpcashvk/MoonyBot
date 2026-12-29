"use strict";
/* Base du tableau de bord : connexion, appels au bot, fenêtres, navigation.
   Règle de sécurité : tout texte venant de Discord passe par des nœuds texte, jamais par du HTML. */
const S = { me: null, meta: null, page: null };
const PAGES = {};

// ---------------------------------------------------------------- fabrication d'éléments
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "css") for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (k === "href" || k === "src") { if (safeUrl(v)) el.setAttribute(k, v); }
    else if (k in el && k !== "list" && k !== "form") el[k] = v;
    else el.setAttribute(k, v);
  }
  add(el, kids);
  return el;
}
function add(el, kids) {
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) el.append(k.nodeType ? k : String(k));
  return el;
}
function safeUrl(u) { return /^(https?:\/\/|\/(?!\/)|#|blob:)/i.test(String(u)); }
function fill(el, ...kids) { el.replaceChildren(); return add(el, kids); }
const avatar = (u, c) => u && u.avatar ? h("img", { class: "av " + (c || ""), src: u.avatar, alt: "", loading: "lazy" }) : h("span", { class: "av " + (c || "") });
const hex = n => "#" + (n || 0).toString(16).padStart(6, "0");
const empty = t => h("p", { class: "empty" }, t);
/* Texte sans emoji : les noms de rôles et de salons Discord en contiennent, l'interface utilise des icônes. */
const plain = t => String(t).replace(/(?:\p{Extended_Pictographic}|\uFE0F|\u200D|[\u{1F1E6}-\u{1F1FF}])+[・ ]?/gu, "");
const tag = (t, c) => h("span", { class: "tag " + (c || "") }, plain(t));
function btn(label, fn, cls, props) {
  const b = h("button", { type: "button", class: "btn " + (cls || ""), ...(props || {}) }, label);
  b.addEventListener("click", async () => { if (b.disabled) return; b.disabled = true; try { await fn(b); } catch (e) { fail(e); } finally { b.disabled = false; } });
  return b;
}
function field(label, input) { return h("label", { class: "f" }, label, input); }
function select(options, value, fn) {
  const s = h("select", { onchange: () => fn && fn(s.value) }, options.map(([v, t]) => h("option", { value: v }, plain(t))));
  if (value != null) s.value = value;
  return s;
}
const date = (t, long) => t ? new Date(t * 1000).toLocaleString("fr-FR", long ? { dateStyle: "long", timeStyle: "short" } : { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—";
const day = t => t ? new Date(t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }) : "—";
function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}
function span(s) { const d = Math.floor(s / 86400), x = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d} j ${x} h` : x ? `${x} h ${m} min` : `${m} min`; }
const money = v => v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// ---------------------------------------------------------------- messages
function toast(text, bad) {
  const t = h("div", { class: "toast" + (bad ? " bad" : "") }, plain(text));
  document.getElementById("toasts").append(t);
  setTimeout(() => { t.classList.add("bye"); setTimeout(() => t.remove(), 250); }, bad ? 8000 : 4500);
}
function fail(e) { if (e && e.silent) return; toast(e && e.message || "Erreur inattendue.", true); if (!(e && e.status)) console.error(e); }

// ---------------------------------------------------------------- appels au bot
class ApiFail extends Error { constructor(status, body) { super(body.error || "Erreur " + status); this.status = status; this.body = body; } }
async function raw(method, path, body, type) {
  const headers = {};
  if (method !== "GET") { headers["X-Moony"] = "1"; if (S.me) headers["X-CSRF"] = S.me.csrf; headers["Content-Type"] = type || "application/json"; }
  let r;
  try { r = await fetch(path, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : type ? body : JSON.stringify(body) }); }
  catch { throw new ApiFail(0, { error: "Le bot ne répond pas. Vérifie ta connexion ou attends son redémarrage." }); }
  let data = {};
  try { data = await r.json(); } catch { /* réponse sans JSON */ }
  if (!r.ok) { if (r.status === 413 && !data.error) data.error = "Fichier trop lourd (8 Mo maximum)."; throw new ApiFail(r.status, data); }
  return data;
}
async function api(method, path, body, type) {
  try { return await raw(method, path, body, type); }
  catch (e) {
    if (e.status === 401 && S.me) { S.me = null; document.querySelectorAll("dialog").forEach(d => d.remove()); toast("Session terminée, reconnecte-toi.", true); boot(); e.silent = true; throw e; }
    if (e.status === 428 && e.body.need_code) {
      return askCode(code => raw(method, path, { ...body, code }), e, body && body.code ? e.message : "");
    }
    throw e;
  }
}
const get = p => api("GET", p);
const post = (p, b) => api("POST", p, b || {});

// ---------------------------------------------------------------- fenêtres
function modal(build, drawer) {
  const d = h("dialog", { class: drawer ? "drawer" : "" }), box = h("div", { class: "in" });
  d.append(box);
  const close = () => { if (d.open) d.close(); setTimeout(() => d.remove(), 250); };      // le temps de l'animation de sortie
  d.addEventListener("cancel", e => { e.preventDefault(); if (d.locked && d.locked()) return; close(); d.dispatchEvent(new Event("closed")); });
  if (drawer) d.addEventListener("click", e => { if (e.target === d) close(); });
  document.body.append(d);
  build(box, close, d);
  d.showModal();
  return close;
}
/* Code accepté : les chiffres se rassemblent, un cercle bleu s'enroule autour, puis la coche se dessine. */
function ring() {
  const NS = "http://www.w3.org/2000/svg", make = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const svg = make("svg", { class: "ring", viewBox: "0 0 120 120", "aria-hidden": "true" }), c = (cls, r) => make("circle", { class: cls, cx: 60, cy: 60, r, pathLength: 1 });
  svg.append(c("r0", 52), c("r1", 52), c("r2", 45), c("r3", 52), make("path", { class: "ck", d: "M42 61l12 12 25-26", pathLength: 1 }));
  return svg;
}
/* Code 2FA en 6 cases, envoyé tout seul au 6e chiffre. Un code n'est envoyé qu'une fois : le bot limite les essais. */
function codeInput(send, done, error) {
  const i = h("input", { inputMode: "numeric", autocomplete: "one-time-code", maxLength: 12, "aria-label": "Code à 6 chiffres, validé automatiquement" });
  const cells = [...Array(6)].map(() => h("span", { "aria-hidden": "true" }));
  const pin = h("div", { class: "pin" }, i, cells), msg = h("p", { class: "small muted hint", role: "status" }), idle = "Le code se valide tout seul.";
  const say = (text, bad) => { msg.textContent = text; msg.classList.toggle("bad", !!bad); msg.classList.toggle("muted", !bad); };
  const draw = () => cells.forEach((c, k) => { c.textContent = i.value[k] || ""; c.className = i.value[k] ? "full" : k === i.value.length ? "next" : ""; });
  const box = h("div", { class: "stack tight" }, pin, msg);
  box.busy = false; box.start = () => i.focus();
  i.addEventListener("input", async () => {
    if (box.busy) return draw();
    i.value = i.value.replace(/\D/g, "").slice(0, 6); draw();
    if (i.value.length) say(idle);
    if (i.value.length < 6) return;
    box.busy = i.readOnly = true; pin.className = "pin wait"; say("Vérification…");
    try {
      const r = await send(i.value);
      const mid = pin.getBoundingClientRect();
      cells.forEach((c, k) => { const b = c.getBoundingClientRect(); c.style.setProperty("--dx", mid.left + mid.width / 2 - b.left - b.width / 2 + (k - 2.5) * 13 + "px"); });
      pin.append(ring()); pin.className = "pin good"; say("Code accepté.");
      setTimeout(() => done(r), still.matches ? 450 : 1650);
    } catch (e) {
      box.busy = i.readOnly = false; pin.className = "pin wrong"; i.value = ""; draw(); say(e.message, true); i.focus();
      setTimeout(() => pin.classList.remove("wrong"), 500);
      if (box.failed) box.failed(e);
    }
  });
  i.addEventListener("select", () => { if (i.selectionStart !== i.value.length) i.setSelectionRange(i.value.length, i.value.length); });
  draw(); say(error || idle, !!error);
  return box;
}
/* Redemande un code pour une action sensible. La fenêtre reste ouverte tant que le code est faux. */
function askCode(send, first, error) {
  return new Promise((ok, no) => modal((box, close, d) => {
    const quit = () => { first.silent = true; no(first); };
    const pin = codeInput(send, r => { close(); ok(r); }, error);
    pin.failed = e => { if (e.status !== 428) { close(); no(e); } };
    d.locked = () => pin.busy;
    d.addEventListener("closed", quit);
    add(box, [h("h2", {}, "Confirme avec ton code 2FA"), h("p", { class: "muted" }, "Cette action est sensible. Entre le code affiché dans ton application d'authentification."),
      pin, h("div", { class: "row" }, btn("Annuler", () => { if (pin.busy) return; close(); quit(); }))]);
    setTimeout(pin.start);
  }));
}
function confirmBox(title, text, label, danger) {
  return new Promise(done => modal((box, close, d) => {
    d.addEventListener("closed", () => done(false));
    add(box, [h("h2", {}, title), h("p", { class: "muted wrap" }, plain(text)), h("div", { class: "row" }, btn(label, () => { close(); done(true); }, danger ? "danger" : "main-b"), btn("Annuler", () => { close(); done(false); }))]);
  }));
}
function askText(title, label, opts = {}) {
  return new Promise(done => modal((box, close, d) => {
    const i = opts.long ? h("textarea", { maxLength: opts.max || 400, required: !opts.optional }) : h("input", { maxLength: opts.max || 60, required: !opts.optional });
    i.value = opts.value || "";
    d.addEventListener("closed", () => done(null));
    add(box, [h("h2", {}, title), opts.text && h("p", { class: "muted" }, opts.text), h("form", { class: "stack", onsubmit: e => { e.preventDefault(); close(); done(i.value.trim()); } }, field(label, i),
      h("div", { class: "row" }, h("button", { class: "btn " + (opts.danger ? "danger" : "main-b") }, opts.ok || "Valider"), btn("Annuler", () => { close(); done(null); })))]);
    setTimeout(() => i.focus());
  }));
}

// ---------------------------------------------------------------- connexion
const ERRORS = { trop: "Trop de tentatives. Attends 10 minutes.", session: "La connexion a expiré, recommence.", annule: "Connexion annulée sur Discord.",
  discord: "Discord n'a pas confirmé ton identité. Réessaie.", acces: "Ce compte Discord n'a pas accès. Un Fondateur peut l'ouvrir avec /access add." };
function loginPage(step) {
  const app = document.getElementById("app"), m = /^#erreur=(\w+)/.exec(location.hash);
  const err = m && ERRORS[m[1]];
  if (m) history.replaceState(null, "", "/");
  const box = h("div", { class: "panel" }, medal("big"), h("p", { class: "over" }, "Moonasty"));
  if (step === "2fa") {
    const pin = codeInput(code => raw("POST", "/auth/2fa", { code }), boot);
    pin.failed = x => { if (x.body && x.body.step === "login") { toast(x.message, true); loginPage("login"); } };
    add(box, [h("div", { class: "stack tight" }, h("h1", {}, "Code de connexion"), h("p", { class: "muted" }, "Entre le code à 6 chiffres de ton application d'authentification. Première fois ? Tape d'abord /2fa sur le serveur Discord.")),
      pin, btn("Changer de compte", async () => { if (pin.busy) return; await raw("POST", "/auth/logout", {}); loginPage("login"); }, "ghost")]);
    setTimeout(pin.start);
  } else {
    add(box, [h("div", { class: "stack tight" }, h("h1", {}, "Tableau de bord"), h("p", { class: "muted" }, "Réservé au staff de Moonasty.")),
      err && h("p", { class: "notice bad", role: "alert" }, err), h("a", { class: "btn main-b", href: "/auth/login" }, "Se connecter avec Discord")]);
  }
  topEl = null;
  fill(app, h("div", { class: "login" }, modeBtn(), box));
}

// ---------------------------------------------------------------- navigation
const NAV = [["accueil", "Accueil", 1], ["membres", "Membres", 1], ["guilde", "Guilde", 2], ["candidatures", "Candidatures", 2, "apps"],
  ["moderation", "Modération", 1, "reports"], ["tickets", "Tickets", 1, "tickets"], ["messages", "Messages", 2], ["programme", "Programmés", 2],
  ["warpcash", "Warp Cash", 4], ["reglages", "Réglages", 3], ["acces", "Accès et journal", 4]];
const MORE = [["programme", "Les messages prévus"], ["warpcash", "Nos prix et nos stocks"], ["reglages", "Le comportement du bot"], ["acces", "Qui peut entrer, qui a fait quoi"]];
const OVER = { membres: "La guilde", guilde: "La guilde", candidatures: "La guilde", moderation: "Modération", tickets: "Modération", messages: "Messages", programme: "Messages", warpcash: "Gestion", reglages: "Gestion", acces: "Gestion" };
const allowed = k => { const n = NAV.find(x => x[0] === k); return n && S.me.level >= n[2] ? n : null; };
const quit = async () => { await raw("POST", "/auth/logout", {}); S.me = null; S.meta = null; S.side = null; loginPage("login"); };
const medal = cls => h("span", { class: "medal " + (cls || "") }, icon("lune"));
const modeBtn = () => h("button", { type: "button", class: "ib mode", title: "Mode clair ou sombre", "aria-label": "Changer de mode, clair ou sombre", onclick: () => THEME.toggle() }, icon("lune", "i-lune"), icon("soleil", "i-soleil"));
let topEl, mainEl, current = "accueil";
/* Menu qui s'ouvre sous un bouton de la barre. */
function drop(cls, label, props, ...kids) {
  const b = h("button", { type: "button", "aria-expanded": "false", ...props }, label), box = h("div", { class: "drop " + cls }, b, h("div", { class: "pop" }, kids));
  b.addEventListener("click", () => { const on = !box.classList.contains("open"); closeMenus(); box.classList.toggle("open", on); b.setAttribute("aria-expanded", String(on)); });
  return box;
}
function closeMenus() { document.querySelectorAll(".drop.open").forEach(d => { d.classList.remove("open"); d.firstChild.setAttribute("aria-expanded", "false"); }); }
function closeNav() { closeMenus(); if (topEl) { topEl.classList.remove("open"); topEl.querySelector(".burger").setAttribute("aria-expanded", "false"); } }
document.addEventListener("click", e => { if (!e.target.closest(".drop")) closeMenus(); if (topEl && !topEl.contains(e.target)) closeNav(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeNav(); });
function findMember() {
  modal((box, close) => {
    const q = h("input", { type: "search", placeholder: "Pseudo Discord ou pseudo en jeu", "aria-label": "Chercher un membre", required: true });
    add(box, [h("h2", {}, "Chercher un membre"), h("form", { class: "stack", role: "search", onsubmit: e => { e.preventDefault(); S.find = q.value.trim(); close(); if (location.hash === "#membres") go(); else location.hash = "membres"; } }, q,
      h("div", { class: "row" }, h("button", { class: "btn main-b" }, "Chercher"), btn("Annuler", close)))]);
    setTimeout(() => q.focus());
  });
}
function shell() {
  const count = n => n[3] && h("span", { class: "count", "data-c": n[3], hidden: true });
  const more = MORE.filter(([k]) => allowed(k));
  const nav = h("nav", { class: "nav", id: "menu", "aria-label": "Menu" }, h("i", { class: "glide" }),
    NAV.filter(n => allowed(n[0]) && !MORE.some(([k]) => k === n[0])).map(n => h("a", { href: "#" + n[0], "data-k": n[0] }, icon(n[0]), h("span", {}, n[1]), count(n))),
    more.length > 0 && drop("more-nav", ["Gestion", icon("chevron")], { class: "nav-b" }, more.map(([k, text]) => h("a", { href: "#" + k, "data-k": k }, h("span", { class: "tile" }, icon(k)), h("span", { class: "grow" }, h("b", {}, allowed(k)[1]), h("small", {}, text))))));
  const account = drop("account", [avatar(S.me.user), h("span", { class: "clip" }, S.me.user.name)], { class: "who-b", "aria-label": "Mon compte" },
    h("div", { class: "id" }, h("b", { class: "clip" }, S.me.user.name), h("span", { class: "small muted clip" }, "@" + S.me.user.tag), tag(S.me.grade, "ok")),
    btn([icon("sortir"), "Se déconnecter"], quit));
  const burger = h("button", { type: "button", class: "ib burger", "aria-controls": "menu", "aria-expanded": "false", "aria-label": "Menu", onclick: () => { const on = !topEl.classList.contains("open"); closeMenus(); topEl.classList.toggle("open", on); burger.setAttribute("aria-expanded", String(on)); } }, icon("menu"));
  topEl = h("header", { class: "bar" }, h("a", { class: "brand", href: "#accueil", title: "Accueil" }, medal(), h("b", { class: "clip" }, S.me.server)), nav,
    h("div", { class: "acts" }, h("button", { type: "button", class: "ib", title: "Chercher un membre", "aria-label": "Chercher un membre", onclick: findMember }, icon("cherche")),
      h("button", { type: "button", class: "ib again", title: "Actualiser", "aria-label": "Actualiser", onclick: e => { const b = e.currentTarget; b.classList.remove("spin"); void b.offsetWidth; b.classList.add("spin"); sideAt = 0; go(); } }, icon("actualiser")), modeBtn(), account, burger));
  topEl.addEventListener("click", e => { if (e.target.closest("a")) closeNav(); });
  const seen = new ResizeObserver(glide); nav.querySelectorAll(".nav > a, .nav-b").forEach(a => seen.observe(a)); seen.observe(topEl);
  mainEl = h("main", { class: "main" });
  fill(document.getElementById("app"), topEl, mainEl);
  sideAt = 0; S.side = null; shown = null;
}
/* Pastille qui glisse sous l'onglet actif. */
function glide() {
  const nav = topEl && topEl.querySelector(".nav"), on = nav && nav.querySelector(".nav > a.on, .here > .nav-b"); if (!on) return;
  const g = nav.querySelector(".glide"), r = on.getBoundingClientRect(), n = nav.getBoundingClientRect();
  g.style.setProperty("--x", r.left - n.left + "px"); g.style.setProperty("--w", r.width + "px");
  if (!nav.classList.contains("ready")) requestAnimationFrame(() => nav.classList.add("ready"));
}
const still = matchMedia("(prefers-reduced-motion: reduce)");
/* Chiffre qui monte jusqu'à sa valeur. */
function countUp(el, n) {
  el.textContent = n; if (still.matches || !n) return el;
  const t0 = performance.now(), step = t => { const p = Math.min(1, Math.max(0, t - t0) / 800); el.textContent = Math.round(n * (1 - (1 - p) ** 3)); if (p < 1) requestAnimationFrame(step); };
  el.textContent = 0; requestAnimationFrame(step); return el;
}
const waiting = () => h("div", { class: "ghosts", role: "status", "aria-label": "Chargement" }, h("i"), h("i"), h("i"));
/* Compteurs, staff et activité. Chargés seulement quand on change de page : un rafraîchissement automatique empêcherait la déconnexion après 30 min. */
let sideAt = 0;
function drawSide() {
  const el = document.getElementById("side"), d = S.side; if (!el) return;
  const sec = (title, kids, none) => h("section", { class: "panel" }, h("h2", {}, title), kids.length ? h("div", { class: "list" }, kids) : empty(d ? none : "Chargement…"));
  fill(el, sec(d && !d.presences ? "Staff sur le site" : "Staff en ligne", (d ? d.staff : []).map(s => h("button", { type: "button", class: "item", onclick: () => openMember(s.user.id) }, h("span", { class: "pres" }, avatar(s.user), h("i", { class: s.status })), h("span", { class: "grow" }, h("span", { class: "clip" }, s.user.name), h("small", { class: "small muted" }, plain(s.grade) + (s.site && d.presences ? ", sur le site" : ""))))), "Personne."),
    sec(S.me.level >= 3 ? "Activité récente" : "Mes dernières actions", (d ? d.recent : []).map(r => h("div", { class: "item" }, avatar(r.user), h("span", { class: "grow" }, h("span", { class: "clip" }, r.user ? r.user.name : "Inconnu"), h("small", { class: "small muted" }, `${plain(r.action)}, ${ago(r.at)}`)))), "Aucune action."));
}
async function loadSide() {
  drawSide();
  if (Date.now() - sideAt < 4000) return;
  sideAt = Date.now();
  try {
    const d = await raw("GET", "/api/side");
    if (!S.me) return;
    S.side = d; drawSide(); setCounts(d.counts);
  } catch { /* la page elle-même affichera l'erreur */ }
}
function setCounts(o) { document.querySelectorAll("[data-c]").forEach(c => { const n = o[c.dataset.c] || 0; c.textContent = n; c.hidden = !n; }); }
let turn = 0, shown = null;
async function go() {
  if (!S.me) return;
  const key = location.hash.slice(1).split("/")[0] || "accueil", nav = allowed(key) || NAV[0], my = ++turn;
  current = nav[0];
  document.querySelectorAll(".nav a").forEach(a => { const on = a.dataset.k === current; a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  document.querySelectorAll(".more-nav").forEach(d => d.classList.toggle("here", MORE.some(([k]) => k === current)));
  document.title = nav[1] + " · MoonyBot";
  glide();
  // même page (après une action) : l'ancienne reste affichée jusqu'à l'arrivée de la nouvelle, sans remonter en haut
  const same = shown === current, page = h("div", { class: "page" + (same ? "" : " enter") }, waiting());
  shown = current;
  if (!same) { fill(mainEl, page); scrollTo(0, 0); }
  try { await PAGES[nav[0]](page, () => my === turn); }
  catch (e) { if (my === turn && !(e && e.silent)) { fill(page, h("div", { class: "notice bad" }, e.message), btn("Réessayer", go)); if (!e.status) console.error(e); } }
  if (my !== turn || !S.me) return;
  if (same) fill(mainEl, page);
  loadSide();
}
const refresh = () => go();
function head(title, text, ...right) { return h("div", { class: "head" }, h("div", {}, h("p", { class: "over" }, OVER[current]), h("h1", {}, title), text && h("p", {}, plain(text))), right.length ? h("div", { class: "row" }, right) : null); }
async function meta(force) { if (!S.meta || force) S.meta = await get("/api/meta"); return S.meta; }

async function boot() {
  try { S.me = await raw("GET", "/api/me"); }
  catch (e) { S.me = null; if (e.status === 401) return loginPage(e.body.step); return fill(document.getElementById("app"), h("div", { class: "login" }, h("div", { class: "panel" }, h("p", {}, e.message), btn("Réessayer", boot, "main-b")))); }
  S.meta = null;
  shell();
  go();
}
addEventListener("hashchange", go);
addEventListener("DOMContentLoaded", boot);
