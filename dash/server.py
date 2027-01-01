"""Serveur web du tableau de bord : connexion, contrôle d'accès, routes."""
import json
import logging
import ssl
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import aiohttp
import discord
from aiohttp import web

from core import config
from core.utils import now, safe_dm, send_log
from core.visuals import card, log_card

from . import auth

log = logging.getLogger("moonybot.dash")
STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"app.js": "text/javascript", "pages.js": "text/javascript", "editor.js": "text/javascript",
                "icons.js": "text/javascript", "style.css": "text/css",
                "theme.js": "text/javascript", "moonybot.png": "image/png",
                **{f"{n}.woff2": "font/woff2" for n in ("titan-one", "inter-latin", "inter-latin-ext")}}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; "
       "font-src 'self'; form-action 'self'; base-uri 'none'; frame-src 'self'; frame-ancestors 'none'")
ROUTES = []          # remplie par dash/api.py


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def route(method: str, path: str, level: int = 1, code: bool = False, raw: bool = False):
    """level : grade minimum · code : redemande un code 2FA · raw : le corps n'est pas du JSON."""
    def deco(func):
        ROUTES.append((method, path, level, code, raw, func))
        return func
    return deco


class Dash:
    def __init__(self, bot):
        self.bot = bot
        self.sessions = auth.Sessions()
        self.pending = auth.PendingLogins()
        self.by_ip = auth.Limiter(40, 600)           # tentatives de connexion par adresse
        self.by_user = auth.Limiter(5, 900)          # mauvais codes 2FA par personne
        self.actions = auth.Limiter(60, 60)          # actions (hors lecture) par personne
        self.runner: web.AppRunner | None = None
        self.started = now()
        self.origin = config.DASH_URL
        self.host = urlsplit(config.DASH_URL).netloc.lower()
        self.secure = config.DASH_URL.startswith("https://")

    @property
    def db(self):
        return self.bot.db

    @property
    def guild(self) -> discord.Guild:
        g = self.bot.guild
        if g is None:
            raise ApiError(503, "Le bot n'est pas encore connecté à Discord, réessaie dans un instant.")
        return g

    # -------------------------------------------------------------- démarrage
    @staticmethod
    def missing() -> list[str]:
        out = []
        if not config.DASH_CLIENT_SECRET:
            out.append("DISCORD_CLIENT_SECRET")
        if not config.DASH_URL.startswith(("http://", "https://")):
            out.append("DASH_URL")
        if not config.DASH_PORT:
            out.append("DASH_PORT")
        return out

    def make_app(self) -> web.Application:
        from . import api  # noqa: F401  (remplit ROUTES)
        app = web.Application(middlewares=[self.guard], client_max_size=9 * 1024 * 1024)
        app.on_response_prepare.append(self._headers)
        app.router.add_get("/", self.index)
        for name in STATIC_FILES:
            app.router.add_get(f"/{name}", self.static)
        app.router.add_get("/auth/login", self.login)
        app.router.add_get("/auth/callback", self.callback)
        app.router.add_post("/auth/2fa", self.second_factor)
        app.router.add_post("/auth/logout", self.logout)
        for method, path, level, code, raw, func in ROUTES:
            app.router.add_route(method, path, self._wrap(level, code, raw, func))
        return app

    async def start(self):
        ctx = None
        if config.DASH_CERT and config.DASH_KEY:
            ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            ctx.load_cert_chain(config.DASH_CERT, config.DASH_KEY)
        # pas de journal d'accès : les adresses de connexion contiennent des codes Discord
        self.runner = web.AppRunner(self.make_app(), access_log=None, keepalive_timeout=30)
        await self.runner.setup()
        await web.TCPSite(self.runner, "0.0.0.0", config.DASH_PORT, ssl_context=ctx).start()
        log.info("Tableau de bord ouvert : %s (port %s)", config.DASH_URL, config.DASH_PORT)
        if not self.secure:
            log.warning("Tableau de bord sans HTTPS : évite les Wi-Fi publics pour t'y connecter.")

    async def stop(self):
        if self.runner:
            await self.runner.cleanup()

    # -------------------------------------------------------------- garde
    async def _headers(self, request, response):
        h = response.headers
        h["Server"] = "MoonyBot"
        h.setdefault("Content-Security-Policy", CSP)
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "SAMEORIGIN"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h.setdefault("Cache-Control", "no-store")
        if self.secure:
            h["Strict-Transport-Security"] = "max-age=15552000"

    @web.middleware
    async def guard(self, request, handler):
        # le site ne répond qu'à son adresse officielle (contre le détournement DNS)
        if request.host.lower() != self.host:
            return web.Response(status=421, text="Adresse inconnue")
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("Origin")
            if origin != self.origin or request.headers.get("X-Moony") != "1":
                return web.json_response({"error": "Requête refusée."}, status=403)
        try:
            return await handler(request)
        except ApiError as exc:
            return web.json_response({"error": exc.message, **exc.extra}, status=exc.status)
        except web.HTTPException:
            raise
        except discord.Forbidden:
            return web.json_response({"error": "Discord refuse : le bot n'a pas la permission, ou ce membre a un rôle "
                                               "au-dessus du sien."}, status=400)
        except discord.NotFound:
            return web.json_response({"error": "Introuvable sur Discord (supprimé entre-temps ?)."}, status=404)
        except discord.HTTPException as exc:
            return web.json_response({"error": f"Discord a refusé : {exc.text or exc.status}"}, status=400)
        except Exception:
            log.exception("Tableau de bord : erreur sur %s", request.path)
            return web.json_response({"error": "Erreur interne, détails dans les logs du bot."}, status=500)

    def _session(self, request) -> auth.Session | None:
        return self.sessions.get(request.cookies.get("mb_session"), request.remote or "",
                                 request.headers.get("User-Agent", "")[:300])

    async def access(self, user_id: int) -> tuple[discord.Member | None, int, object]:
        """Vérifié à chaque requête : présent sur le serveur, encore staff, autorisé par /access."""
        row = await self.db.fetchone("SELECT * FROM dash_access WHERE user_id=?", user_id)
        member = self.guild.get_member(user_id)
        level = auth.dash_level(member) if member else 0
        return (member, level, row) if row and level else (None, 0, row)

    def _wrap(self, min_level, code, raw, func):
        async def handler(request):
            s = self._session(request)
            if s is None or not s.full:
                raise ApiError(401, "Connecte-toi.", step="2fa" if s else "login")
            if request.method not in ("GET", "HEAD") and \
                    not auth.hmac.compare_digest(request.headers.get("X-CSRF", "").encode(), s.csrf.encode()):
                raise ApiError(403, "Session invalide, recharge la page.")
            member, level, _row = await self.access(s.user_id)
            if member is None:
                self.sessions.drop_user(s.user_id)
                raise ApiError(401, "Ton accès a été retiré.", step="login")
            if level < min_level:
                raise ApiError(403, "Ton grade ne permet pas cette action.")
            s.seen = auth.time.monotonic()
            data = {}
            if request.method not in ("GET", "HEAD"):
                if self.actions.blocked(str(s.user_id)):
                    raise ApiError(429, "Trop d'actions d'affilée, attends une minute.")
                self.actions.hit(str(s.user_id))
                if not raw:
                    if (request.content_length or 0) > 200_000:
                        raise ApiError(413, "Requête trop grosse.")
                    try:
                        data = await request.json()
                    except (ValueError, UnicodeDecodeError):
                        data = None
                    if not isinstance(data, dict):
                        raise ApiError(400, "Requête illisible.")
            me = Me(self, member, level, s)
            if code:
                await me.need_code(data)
            res = await func(me, request, data)
            return res if isinstance(res, web.StreamResponse) else web.json_response(
                res if res is not None else {"ok": True}, dumps=lambda o: json.dumps(o, ensure_ascii=False))
        return handler

    # -------------------------------------------------------------- 2FA
    async def check_code(self, user_id: int, code) -> bool:
        row = await self.db.fetchone("SELECT * FROM dash_access WHERE user_id=?", user_id)
        if row is None or not row["totp"]:
            return False
        used = auth.match_totp(row["totp"], str(code or ""), row["totp_last"])
        # la mise à jour conditionnelle garantit qu'un code ne sert qu'une fois, même envoyé deux fois en même temps
        return used is not None and bool(await self.db.change(
            "UPDATE dash_access SET totp_last=?, totp_ok=1 WHERE user_id=? AND totp_last<?", used, user_id, used))

    async def audit(self, user_id: int, action: str, detail: str = ""):
        await self.db.execute("INSERT INTO dash_audit(user_id, action, detail, created_at) VALUES(?,?,?,?)",
                              user_id, action, detail[:1000], now())

    # -------------------------------------------------------------- pages
    async def index(self, request):
        return web.FileResponse(STATIC / "index.html", headers={"Content-Type": "text/html; charset=utf-8"})

    async def static(self, request):
        name = request.path[1:]
        font = name.endswith(".woff2")
        return web.FileResponse(STATIC / name, headers={
            "Content-Type": STATIC_FILES[name] + ("" if font or name.endswith(".png") else "; charset=utf-8"),
            "Cache-Control": "max-age=604800" if font else "no-cache"})

    # -------------------------------------------------------------- connexion
    def _back(self, error: str = ""):
        resp = web.Response(status=302, headers={"Location": f"/#erreur={error}" if error else "/"})
        resp.del_cookie("mb_state", path="/auth")
        return resp

    async def login(self, request):
        ip = request.remote or ""
        if self.by_ip.blocked(ip):
            return self._back("trop")
        self.by_ip.hit(ip)
        state, challenge = self.pending.start()
        q = urlencode({"client_id": self.bot.application_id, "response_type": "code", "scope": "identify",
                       "redirect_uri": f"{self.origin}/auth/callback", "state": state,
                       "code_challenge": challenge, "code_challenge_method": "S256"})
        resp = web.Response(status=302, headers={"Location": f"https://discord.com/oauth2/authorize?{q}"})
        resp.set_cookie("mb_state", state, max_age=600, httponly=True, samesite="Lax", secure=self.secure, path="/auth")
        return resp

    async def callback(self, request):
        ip, state = request.remote or "", request.query.get("state", "")
        if self.by_ip.blocked(ip):
            return self._back("trop")
        self.by_ip.hit(ip)
        cookie = request.cookies.get("mb_state", "")
        if not state or not auth.hmac.compare_digest(state.encode(), cookie.encode()):
            return self._back("session")
        verifier = self.pending.finish(state)
        if verifier is None:
            return self._back("session")
        code = request.query.get("code")
        if not code:
            return self._back("annule")
        try:
            user_id = await self.discord_user(code, verifier)
        except (aiohttp.ClientError, TimeoutError, KeyError, ValueError) as exc:
            log.warning("Connexion Discord impossible : %s", type(exc).__name__)
            return self._back("discord")
        member, level, _row = await self.access(user_id)
        if member is None:
            await self.audit(user_id, "connexion refusée", f"pas d'accès · {ip}")
            return self._back("acces")
        self.sessions.drop(request.cookies.get("mb_session"))
        token, _s = self.sessions.create(user_id, ip, request.headers.get("User-Agent", "")[:300], False)
        resp = self._back()
        self._cookie(resp, token)
        return resp

    def _cookie(self, resp, token):
        resp.set_cookie("mb_session", token, httponly=True, samesite="Lax", secure=self.secure, path="/",
                        max_age=config.DASH_SESSION_HOURS * 3600)

    async def discord_user(self, code: str, verifier: str) -> int:
        """Échange le code Discord contre l'identité de la personne. Le jeton est révoqué aussitôt."""
        api = "https://discord.com/api/v10"
        basic = aiohttp.BasicAuth(str(self.bot.application_id), config.DASH_CLIENT_SECRET)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
            async with http.post(f"{api}/oauth2/token", auth=basic, data={
                    "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                    "redirect_uri": f"{self.origin}/auth/callback"}) as r:
                r.raise_for_status()
                token = (await r.json())["access_token"]
            async with http.get(f"{api}/users/@me", headers={"Authorization": f"Bearer {token}"}) as r:
                r.raise_for_status()
                user_id = int((await r.json())["id"])
            try:
                async with http.post(f"{api}/oauth2/token/revoke", auth=basic, data={"token": token}):
                    pass
            except aiohttp.ClientError:
                pass
        return user_id

    async def second_factor(self, request):
        s, ip = self._session(request), request.remote or ""
        if s is None or s.full:
            raise ApiError(401, "Reconnecte-toi avec Discord.", step="login")
        if (request.content_length or 0) > 2000:
            raise ApiError(413, "Requête trop grosse.")
        key = str(s.user_id)
        if self.by_user.blocked(key) or self.by_ip.blocked(ip):
            raise ApiError(429, "Trop d'essais. Attends 15 minutes.")
        member, _level, row = await self.access(s.user_id)
        if member is None:
            self.sessions.drop_user(s.user_id)
            raise ApiError(401, "Ton accès a été retiré.", step="login")
        if not row["totp"]:
            raise ApiError(409, "Aucun code n'est configuré : tape /2fa sur le serveur Discord, puis reviens ici.")
        try:
            data = await request.json()
            code = data.get("code", "") if isinstance(data, dict) else ""
        except (ValueError, UnicodeDecodeError):
            code = ""
        self.by_user.hit(key)                        # compté avant la vérification : pas d'essais en parallèle
        if not await self.check_code(s.user_id, code):
            await self.audit(s.user_id, "code 2FA refusé", ip)
            raise ApiError(403, "Code incorrect ou déjà utilisé. Attends le prochain code.")
        self.by_user.reset(key)
        self.sessions.drop(request.cookies.get("mb_session"))     # nouveau jeton après l'authentification
        token, _s = self.sessions.create(s.user_id, ip, s.agent, True)
        await self.audit(s.user_id, "connexion", ip)
        if row["last_ip"] and row["last_ip"] != ip:
            await safe_dm(member, embed=card(
                "🔐 Nouvelle connexion au tableau de bord",
                f"Une connexion à ton compte vient d'être faite depuis une nouvelle adresse : `{ip}`.\n\n"
                "Ce n'est pas toi ? Préviens un Fondateur tout de suite : `/access remove` coupe l'accès.",
                config.COLOR_WARN))
        await self.db.execute("UPDATE dash_access SET last_ip=?, last_login=? WHERE user_id=?", ip, now(), s.user_id)
        resp = web.json_response({"ok": True})
        self._cookie(resp, token)
        return resp

    async def logout(self, request):
        if self._session(request):
            self.sessions.drop(request.cookies.get("mb_session"))
        resp = web.json_response({"ok": True})
        resp.del_cookie("mb_session", path="/")
        return resp


class Me:
    """La personne connectée, pendant une requête."""

    def __init__(self, dash: Dash, member: discord.Member, level: int, session: auth.Session):
        self.dash, self.member, self.level, self.session = dash, member, level, session
        self.bot, self.db, self.guild = dash.bot, dash.db, member.guild

    def need_level(self, level: int):
        if self.level < level:
            raise ApiError(403, "Ton grade ne permet pas cette action.")

    async def need_code(self, data: dict):
        if not data.get("code"):
            raise ApiError(428, "Confirme avec un code 2FA.", need_code=True)
        key = str(self.member.id)
        if self.dash.by_user.blocked(key):
            raise ApiError(429, "Trop de mauvais codes. Attends 15 minutes.")
        self.dash.by_user.hit(key)
        if not await self.dash.check_code(self.member.id, data["code"]):
            raise ApiError(428, "Code incorrect ou déjà utilisé. Attends le prochain code.", need_code=True)
        self.dash.by_user.reset(key)

    async def log(self, action: str, detail: str = "", discord_log: bool = False):
        await self.dash.audit(self.member.id, action, detail)
        if discord_log:
            await send_log(self.guild, "rapports", log_card(
                f"🖥️ Tableau de bord · {action}", config.COLOR_INFO, self.member,
                f"Par {self.member.mention}\n{discord.utils.escape_mentions(detail)[:1500]}"))
