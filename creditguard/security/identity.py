"""Authenticated identities: OIDC-compatible bearer tokens, roles, organisations.

AUTH_MODE:
  * ``oidc``: tokens from an external OpenID Connect provider (Keycloak, Entra ID, Okta, ...). Signed JWTs
    (RS256/ES256/PS256), verified against the provider's JWKS (``OIDC_JWKS_FILE``, or ``OIDC_JWKS_URL`` on the
    issuer's own host). ``iss``, ``aud``, ``exp`` and ``nbf`` are checked; ``sub`` is the identity, ``org`` the
    organisation and ``roles`` the CreditGuard roles (claim names configurable). Required in production.
  * ``demo``: a local demonstration issuer inside CreditGuard (``/oidc/...``) that signs the same kind of RS256
    tokens for a fixed set of synthetic users. Disabled in production. Verification goes through the same code
    path as ``oidc``, so the demo exercises the real checks.
  * ``legacy``: the earlier shared API token and reviewer tokens (development and regression tests only).

A reviewer's identity is always the verified token's subject. A name typed into a request body is never treated
as proof of approval in ``oidc`` or ``demo`` mode.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROLES = ("administrator", "credit_analyst", "underwriter", "risk_reviewer", "policy_administrator", "auditor")

# permission -> roles allowed. Checked on the server for every request; the frontend only hides what it may not do.
PERMISSIONS: dict[str, frozenset[str]] = {
    "case.read": frozenset(ROLES),
    "case.prepare": frozenset({"credit_analyst", "underwriter", "administrator"}),   # run an assessment
    "document.upload": frozenset({"credit_analyst", "underwriter", "administrator"}),
    "report.read": frozenset(ROLES),
    "report.commentary": frozenset({"credit_analyst", "underwriter", "risk_reviewer"}),
    "report.revalidate": frozenset({"credit_analyst", "underwriter", "administrator"}),
    "report.release": frozenset({"risk_reviewer", "underwriter"}),                    # never the preparer
    # standalone approval: human-reviewed decision support, not independently validated; never the preparer
    "report.standalone_approve": frozenset({"risk_reviewer", "underwriter"}),
    "evidence.export": frozenset({"credit_analyst", "underwriter", "risk_reviewer", "auditor", "administrator"}),
    "report.export": frozenset(ROLES),
    "validation.raw": frozenset({"risk_reviewer", "auditor", "administrator"}),
    "policy.read": frozenset(ROLES),
    "policy.register": frozenset({"policy_administrator"}),
    "policy.approve": frozenset({"policy_administrator", "administrator"}),            # never the registrar
    "audit.read": frozenset({"auditor", "administrator", "risk_reviewer"}),
    "evaluation.read": frozenset(ROLES),
    "evaluation.run": frozenset({"administrator"}),
    "stress.run": frozenset({"credit_analyst", "underwriter", "risk_reviewer", "administrator"}),
    "settings.read": frozenset({"administrator"}),
    "fault.inject": frozenset({"administrator", "credit_analyst"}),                   # synthetic demo only
}


@dataclass(frozen=True)
class Principal:
    sub: str
    name: str
    org: str
    roles: frozenset[str]
    method: str                      # oidc | demo | legacy-token | none
    issuer: str | None = None
    email: str | None = None

    def can(self, permission: str) -> bool:
        return bool(self.roles & PERMISSIONS[permission])

    @property
    def authenticated(self) -> bool:
        return self.method in ("oidc", "demo")

    def public(self) -> dict:
        return {"sub": self.sub, "name": self.name, "org": self.org, "roles": sorted(self.roles),
                "method": self.method, "issuer": self.issuer,
                "permissions": sorted(p for p in PERMISSIONS if self.can(p))}


class AuthError(Exception):
    pass


# -- verification ------------------------------------------------------------------------------------------

@dataclass
class OIDCVerifier:
    issuer: str
    audience: str
    jwks: dict | None = None
    jwks_url: str | None = None
    org_claim: str = "org"
    roles_claim: str = "roles"
    leeway_s: int = 30
    algorithms: tuple = ("RS256", "ES256", "PS256")
    _keys: dict = field(default_factory=dict)
    _fetched: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        if self.jwks_url:
            u, iss = urlparse(self.jwks_url), urlparse(self.issuer)
            # SSRF guard: keys come only from the configured issuer's own host, over HTTPS
            if u.scheme != "https" or u.hostname != iss.hostname:
                raise ValueError("OIDC_JWKS_URL must be https on the issuer's host")
        if self.jwks:
            self._load(self.jwks)

    def _load(self, jwks: dict) -> None:
        from jwt import PyJWK

        keys = {}
        for k in jwks.get("keys", []):
            if k.get("use", "sig") == "sig" and k.get("kid"):
                keys[k["kid"]] = PyJWK(k).key
        self._keys = keys

    def _key(self, kid: str):
        if kid in self._keys:
            return self._keys[kid]
        if self.jwks_url and time.time() - self._fetched > 60:  # key rotation: refetch at most once a minute
            import requests

            with self._lock:
                resp = requests.get(self.jwks_url, timeout=5, allow_redirects=False)
                resp.raise_for_status()
                self._load(resp.json())
                self._fetched = time.time()
        if kid not in self._keys:
            raise AuthError("the token was signed with an unknown key")
        return self._keys[kid]

    def verify(self, token: str) -> Principal:
        import jwt

        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") not in self.algorithms:
                raise AuthError("unsupported token algorithm")
            claims = jwt.decode(token, self._key(header.get("kid", "")), algorithms=list(self.algorithms),
                                audience=self.audience, issuer=self.issuer, leeway=self.leeway_s,
                                options={"require": ["exp", "iat", "iss", "aud", "sub"]})
        except AuthError:
            raise
        except Exception as exc:  # noqa: BLE001 - expired, wrong audience, bad signature, malformed...
            raise AuthError(f"the token is not valid ({type(exc).__name__})") from None
        org = claims.get(self.org_claim)
        if not isinstance(org, str) or not org:
            raise AuthError(f"the token has no {self.org_claim} claim")
        raw = claims.get(self.roles_claim) or []
        roles = frozenset(r for r in raw if r in ROLES) if isinstance(raw, list) else frozenset()
        return Principal(sub=claims["sub"], name=str(claims.get("name") or claims["sub"]), org=org, roles=roles,
                         method="demo" if claims.get("cg_demo") else "oidc", issuer=claims["iss"],
                         email=claims.get("email"))


# -- the local demonstration issuer -------------------------------------------------------------------------

DEMO_USERS = {
    # sub: (name, org, roles). Two organisations, so isolation can be shown; synthetic people only.
    "u-admin": ("Ana Admin", "org-demo", ["administrator"]),
    "u-analyst": ("Ari Analyst", "org-demo", ["credit_analyst"]),
    "u-underwriter": ("Uma Underwriter", "org-demo", ["underwriter"]),
    "u-reviewer": ("Rhea Reviewer", "org-demo", ["risk_reviewer"]),
    "u-policy": ("Pia Policy", "org-demo", ["policy_administrator"]),
    "u-policy2": ("Paul Policy", "org-demo", ["policy_administrator"]),
    "u-auditor": ("Avi Auditor", "org-demo", ["auditor"]),
    "u-other-analyst": ("Olu Other", "org-other", ["credit_analyst"]),
    "u-other-reviewer": ("Ola Other", "org-other", ["risk_reviewer"]),
}


class DemoIssuer:
    """Signs RS256 tokens for DEMO_USERS. The key is kept in a 0600 file so tokens survive restarts."""

    def __init__(self, issuer: str, audience: str, key_path: str, ttl_s: int = 3600) -> None:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        self.issuer, self.audience, self.ttl_s = issuer, audience, ttl_s
        p = Path(key_path)
        if p.exists():
            self._key = serialization.load_pem_private_key(p.read_bytes(), password=None)
        else:
            self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            p.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(self._key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()))
        import jwt

        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key()))
        self.kid = "cg-demo-" + jwk["n"][:12]
        self.jwks = {"keys": [{**jwk, "kid": self.kid, "use": "sig", "alg": "RS256"}]}

    def issue(self, sub: str) -> str:
        import jwt

        if sub not in DEMO_USERS:
            raise AuthError("unknown demo user")
        name, org, roles = DEMO_USERS[sub]
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": self.audience, "sub": sub, "name": name, "org": org, "roles": roles,
                  "iat": now, "nbf": now, "exp": now + self.ttl_s, "jti": uuid.uuid4().hex, "cg_demo": True}
        return jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": self.kid})

    def discovery(self) -> dict:
        return {"issuer": self.issuer, "jwks_uri": f"{self.issuer}/jwks.json", "token_endpoint": f"{self.issuer}/token",
                "id_token_signing_alg_values_supported": ["RS256"], "subject_types_supported": ["public"],
                "note": "CreditGuard local demonstration issuer; synthetic users only; disabled in production"}


def build_identity(settings):
    """(verifier, demo_issuer or None) for the configured AUTH_MODE."""
    if settings.auth_mode == "demo":
        issuer = DemoIssuer(settings.oidc_issuer, settings.oidc_audience, settings.demo_key_path)
        return OIDCVerifier(settings.oidc_issuer, settings.oidc_audience, jwks=issuer.jwks), issuer
    if settings.auth_mode == "oidc":
        jwks = json.loads(Path(settings.oidc_jwks_file).read_text()) if settings.oidc_jwks_file else None
        return OIDCVerifier(settings.oidc_issuer, settings.oidc_audience, jwks=jwks, jwks_url=settings.oidc_jwks_url,
                            org_claim=settings.oidc_org_claim, roles_claim=settings.oidc_roles_claim), None
    return None, None
