"use strict";
/* Icônes au trait, dessinées en SVG (aucune image ni police externe). Grille de 24 points. */
const SVGNS = "http://www.w3.org/2000/svg";
const ICONS = {
  accueil: "M4 11 12 4l8 7M6 9.5V20h12V9.5M10 20v-5.5h4V20",
  membres: "M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M2.5 20c0-3.6 2.8-6 6.5-6s6.5 2.4 6.5 6M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.6c2.2.8 3.5 2.7 3.5 5.4",
  guilde: "M6 21V3.5M6 4.5h12.5L16 9l2.5 4.5H6",
  candidatures: "M14 3H6v18h12V7zM14 3v4h4M9 12h6M9 16h4",
  moderation: "M12 3l7.5 2.8V11c0 4.8-3 8.2-7.5 10-4.5-1.8-7.5-5.2-7.5-10V5.8zM9 11.8l2.2 2.2 4-4.2",
  tickets: "M3 6.5h18V10a2 2 0 0 0 0 4v3.5H3V14a2 2 0 0 0 0-4zM14.5 6.5v2M14.5 11v2M14.5 15.5v2",
  messages: "M4 5h16v11.5h-8.5L7 20.5v-4H4zM8 9.3h8M8 12.5h5",
  programme: "M4 5.5h16V20H4zM4 10h16M8.5 3v4M15.5 3v4M12 13v2.5l1.8 1.2",
  warpcash: "M4.5 9 6 4h12l1.5 5M4.5 9a2.5 2.5 0 0 0 5 0 2.5 2.5 0 0 0 5 0 2.5 2.5 0 0 0 5 0M6 11.5V20h12v-8.5M10 20v-4.5h4V20",
  reglages: "M4 7h9M17 7h3M4 17h3M11 17h9M15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4M9 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4",
  acces: "M8 15.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8M12 11.5h9M18 11.5V15M15 11.5v2.5",
  cherche: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14M16 16l4.5 4.5",
  actualiser: "M19.5 12a7.5 7.5 0 1 1-2.2-5.3L20 9.4M20 4.5v4.9h-4.9",
  sortir: "M10 4H5v16h5M14.5 8l4 4-4 4M18.5 12H10",
  menu: "M4 8h16M4 16h16",
  fermer: "M6 6l12 12M18 6 6 18",
  chevron: "M7 10l5 5 5-5",
  alerte: "M12 4 2.8 20h18.4zM12 10v4.5M12 17.2v.1",
  fichier: "M14 3H6v18h12V7zM14 3v4h4",
  lien: "M10 14a4 4 0 0 0 5.7 0l3.1-3.1a4 4 0 0 0-5.7-5.7L12 6.3M14 10a4 4 0 0 0-5.7 0l-3.1 3.1a4 4 0 0 0 5.7 5.7l1.1-1.1",
  liste: "M9 6h11M9 12h11M9 18h11M4.5 6v.1M4.5 12v.1M4.5 18v.1",
  citation: "M10 7H4.5v6H10zM10 13c0 2.5-1.5 4-4 4.5M19.5 7H14v6h5.5zM19.5 13c0 2.5-1.5 4-4 4.5",
  code: "M8.5 7 3.5 12l5 5M15.5 7l5 5-5 5",
  cache: "M4 4l16 16M9.8 5.5A9.5 9.5 0 0 1 12 5.2c5 0 8.3 3.8 9.5 6.8a12 12 0 0 1-2.8 4M6.3 7.3A12.5 12.5 0 0 0 2.5 12c1.2 3 4.5 6.8 9.5 6.8 1.7 0 3.2-.4 4.5-1.1M10 10a2.8 2.8 0 0 0 4 4",
  salon: "M9.5 4 7.5 20M16.5 4l-2 16M4.5 9h16M3.5 15h16",
  horloge: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17M12 7.5V12l3 2",
  visage: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17M8.5 14c.8 1.3 2 2 3.5 2s2.7-.7 3.5-2M9 9.5v.1M15 9.5v.1",
  lune: "M20 14.3A8.3 8.3 0 1 1 9.7 4a6.7 6.7 0 0 0 10.3 10.3",
  soleil: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
};
function icon(name, cls) {
  const el = document.createElementNS(SVGNS, "svg"), p = document.createElementNS(SVGNS, "path");
  p.setAttribute("d", ICONS[name]);
  el.setAttribute("viewBox", "0 0 24 24"); el.setAttribute("aria-hidden", "true"); el.setAttribute("class", "ic " + (cls || ""));
  el.append(p);
  return el;
}
