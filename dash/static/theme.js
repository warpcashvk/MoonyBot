"use strict";
/* Mode clair ou sombre : suit l'appareil, sauf si on a choisi avec le bouton. Chargé en premier pour éviter un flash. */
const THEME = (() => {
  const root = document.documentElement, KEY = "mb_mode", system = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => { try { return localStorage.getItem(KEY); } catch { return null; } };
  const dark = () => { const m = saved(); return m === "clair" ? false : m === "sombre" ? true : system.matches; };
  const apply = () => { root.dataset.mode = dark() ? "sombre" : "clair"; };
  apply();
  system.addEventListener("change", apply);
  addEventListener("storage", e => { if (e.key === KEY) apply(); });
  return { toggle() {
    const want = !dark();
    try { if (want === system.matches) localStorage.removeItem(KEY); else localStorage.setItem(KEY, want ? "sombre" : "clair"); } catch { /* stockage indisponible */ }
    // fondu de toute la page d'un coup ; les transitions propres aux boutons et aux cartes sont coupées pendant ce temps
    const swap = () => { root.classList.add("swap"); apply(); void root.offsetWidth; requestAnimationFrame(() => root.classList.remove("swap")); };
    if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) document.startViewTransition(swap); else swap();
  } };
})();
