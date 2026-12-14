"""A tiny stand-in for Supabase Auth, for running the whole stack locally (and in CI) without a
Supabase project. Speaks the three REST calls the clients use plus the JWKS the API verifies
against. DEVELOPMENT ONLY: any 6+ character password is accepted.

    python scripts/dev_auth.py            # then run the API with SUPABASE_URL=http://localhost:54330
"""

import base64
import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from jose import jwk, jwt

PORT = int(os.environ.get("DEV_AUTH_PORT", "54330"))
KEY_FILE = Path(__file__).resolve().parent.parent / ".dev-auth-key.pem"


def load_key() -> str:
    # Persisted so tokens stay valid across restarts (the API fetches the JWKS once, at startup).
    if not KEY_FILE.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        KEY_FILE.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    return KEY_FILE.read_text()


PRIVATE = load_key()
PUBLIC = jwk.construct(PRIVATE, "ES256").public_key().to_dict()


def session(email: str) -> dict:
    now = int(time.time())
    user = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, email)), "email": email}
    token = jwt.encode(
        {"sub": user["id"], "email": email, "aud": "authenticated", "exp": now + 3600},
        PRIVATE,
        algorithm="ES256",
    )
    refresh = base64.urlsafe_b64encode(email.encode()).decode()
    return {"access_token": token, "refresh_token": refresh, "expires_in": 3600, "user": user}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, body: dict | None = None) -> None:
        payload = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-headers", "apikey, authorization, content-type")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self):
        self.reply(204)

    def do_GET(self):
        if self.path.endswith("/.well-known/jwks.json"):
            return self.reply(200, {"keys": [{**PUBLIC, "use": "sig", "alg": "ES256"}]})
        self.reply(404, {"msg": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if url.path.endswith("/signup") or parse_qs(url.query).get("grant_type") == ["password"]:
            email, password = str(body.get("email", "")), str(body.get("password", ""))
            if "@" not in email or len(password) < 6:
                return self.reply(400, {"error_description": "Invalid login credentials"})
            return self.reply(200, session(email.lower()))
        if parse_qs(url.query).get("grant_type") == ["refresh_token"]:
            email = base64.urlsafe_b64decode(body["refresh_token"]).decode()
            return self.reply(200, session(email))
        self.reply(404, {"msg": "not found"})


if __name__ == "__main__":
    print(f"dev auth on http://localhost:{PORT} (development only)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
