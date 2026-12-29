"""Sécurité du tableau de bord : codes 2FA (TOTP), sessions, limites d'essais, droits.

Principes :
  • aucun mot de passe : connexion par Discord (OAuth2 + PKCE), le code intercepté est inutilisable seul ;
  • le secret 2FA n'est jamais affiché par le site, il est remis par Discord avec /2fa ;
  • chaque code 2FA ne sert qu'une fois, et il est redemandé pour les actions graves ;
  • la session est liée à l'adresse IP et au navigateur, expire vite et disparaît au redémarrage du bot.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

import discord

from core import config

STEP = 30


# ---------------------------------------------------------------- 2FA
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp(secret: str, counter: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def match_totp(secret: str, code: str, last: int) -> int | None:
    """Renvoie le compteur utilisé si le code est bon et n'a pas déjà servi."""
    code = "".join(c for c in str(code) if c in "0123456789")
    if len(code) != 6:
        return None
    current = int(time.time()) // STEP
    for c in (current, current - 1, current + 1):
        if c > last and hmac.compare_digest(totp(secret, c), code):
            return c
    return None


def otpauth(secret: str, account: str) -> str:
    from urllib.parse import quote
    return f"otpauth://totp/MoonyBot:{quote(account)}?secret={secret}&issuer=MoonyBot"


# ---------------------------------------------------------------- droits
def dash_level(member) -> int:
    """Niveau d'accès : 1 Support, 2 Modérateur, 3 Administrateur, 4 Fondateur, 5 propriétaire.

    Seuls les grades officiels comptent : une permission « Administrateur » donnée par un autre rôle ne suffit pas.
    """
    if not isinstance(member, discord.Member) or member.bot:
        return 0
    if member.guild.owner_id == member.id:
        return 5
    names = {r.name for r in member.roles}
    return max([lvl for key, lvl in config.STAFF_LEVELS.items() if config.ROLES[key] in names], default=0)


# ---------------------------------------------------------------- limites d'essais
class Limiter:
    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def _clean(self, key):
        q, t = self.hits.get(key), time.monotonic()
        if q is None:
            return 0
        while q and t - q[0] > self.window:
            q.popleft()
        if not q:
            self.hits.pop(key, None)
        return len(q)

    def blocked(self, key) -> bool:
        return self._clean(key) >= self.limit

    def hit(self, key):
        if len(self.hits) > 5000:                 # évite de remplir la mémoire sous une attaque
            for k in list(self.hits):
                self._clean(k)
        if len(self.hits) < 20000:
            self.hits[key].append(time.monotonic())

    def reset(self, key):
        self.hits.pop(key, None)


# ---------------------------------------------------------------- sessions
@dataclass
class Session:
    user_id: int
    ip: str
    agent: str
    full: bool = False                            # True une fois le code 2FA validé
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    created: float = field(default_factory=time.monotonic)
    seen: float = field(default_factory=time.monotonic)


class Sessions:
    def __init__(self):
        self.items: dict[str, Session] = {}

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _expired(self, s: Session) -> bool:
        t = time.monotonic()
        if not s.full:
            return t - s.created > 600
        return t - s.seen > config.DASH_IDLE_MINUTES * 60 or t - s.created > config.DASH_SESSION_HOURS * 3600

    def create(self, user_id: int, ip: str, agent: str, full: bool) -> tuple[str, Session]:
        for k in [k for k, s in self.items.items() if self._expired(s)]:
            del self.items[k]
        token, s = secrets.token_urlsafe(32), Session(user_id, ip, agent, full)
        self.items[self._key(token)] = s
        return token, s

    def get(self, token: str | None, ip: str, agent: str) -> Session | None:
        if not token:
            return None
        s = self.items.get(self._key(token))
        if s is None:
            return None
        if self._expired(s):
            self.drop(token)
            return None
        if s.ip != ip or s.agent != agent:        # volée ou autre réseau : refusée, sans couper le vrai propriétaire
            return None
        return s

    def drop(self, token: str | None):
        if token:
            self.items.pop(self._key(token), None)

    def drop_user(self, user_id: int) -> int:
        keys = [k for k, s in self.items.items() if s.user_id == user_id]
        for k in keys:
            del self.items[k]
        return len(keys)

    def online(self) -> set[int]:
        return {s.user_id for s in self.items.values() if s.full and not self._expired(s)}


class PendingLogins:
    """Connexions Discord en cours : état anti-CSRF et secret PKCE gardés côté serveur."""

    def __init__(self):
        self.items: dict[str, tuple[str, float]] = {}

    def start(self) -> tuple[str, str]:
        t = time.monotonic()
        for k in [k for k, (_v, at) in self.items.items() if t - at > 600]:
            del self.items[k]
        while len(self.items) > 2000:
            self.items.pop(next(iter(self.items)))
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        self.items[state] = (verifier, t)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return state, challenge

    def finish(self, state: str) -> str | None:
        item = self.items.pop(state, None)
        return item[0] if item and time.monotonic() - item[1] <= 600 else None
