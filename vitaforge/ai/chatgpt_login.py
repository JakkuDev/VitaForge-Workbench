"""Sign in with ChatGPT: the browser asks the user, and hands the answer to a page on this PC that only VitaForge sees.

It follows developers.openai.com/siwc/token-sharing-open-source/sign-in. No password passes through VitaForge.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import re
import secrets
import time
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from threading import Event

from .service import AiError, Refused, Stopped, read_json, send

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
REVOKE = ISSUER + "/api/accounts/oauth/revoke"
SIGNING_KEYS = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
USE_PLAN = "chatgpt.tokens.use.direct"
SCOPE = f"openid profile email offline_access resource.invoke {USE_PLAN}"
NEW_CLIENT = "dynamic_agent_client"
CALLBACK = "/auth/callback"
SIGN_IN_SECONDS = 600
CLIENT = re.compile(r"[A-Za-z0-9_.\-]{1,200}")
_ENDED = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired", "refresh_token_invalidated",
          "refresh_token_reused"}
_PAGE = ("<!doctype html><meta charset=utf-8><title>VitaForge</title><body style='font:18px sans-serif;margin:15vh auto;"
         "max-width:30em;text-align:center'><p>{}</p>")
_CONFUSED = "OpenAI's reply made no sense, so VitaForge could not sign you in. Try again."


class SignedOut(Exception):
    """The saved sign-in no longer works."""


def _coded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decoded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class _Listener(TCPServer):
    """Waits on this PC for the browser to come back. Only an answer that carries `state` counts."""

    allow_reuse_address = False
    timeout = .2

    def __init__(self, state: str):
        super().__init__(("127.0.0.1", 0), _Callback)
        self.state, self.answer, self.port = state, None, self.server_address[1]

    def handle_error(self, *_args):
        pass  # a browser that hangs up is no reason to stop waiting


class _Callback(BaseHTTPRequestHandler):
    timeout = 5
    server: _Listener

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        given = urllib.parse.parse_qs(url.query)
        if url.path != CALLBACK or self.headers.get("Host") != f"127.0.0.1:{self.server.port}":
            self._say(404, "There is nothing here.")
        elif len(given.get("state", [])) != 1 or not hmac.compare_digest(given["state"][0].encode(), self.server.state.encode()):
            self._say(400, "This sign-in did not come from VitaForge, so it was ignored.")
        else:
            self.server.answer = {name: values[0] for name, values in given.items() if len(values) == 1}
            self._say(200, "You can close this page and go back to VitaForge.")

    def _say(self, status: int, words: str) -> None:
        page = _PAGE.format(words).encode("utf-8")
        self.send_response(status)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(page))),
                            ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                            ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *_args):
        pass  # the address holds the code


def sign_in(record: dict, stop: Event) -> dict:
    """Open the browser and wait for the user. Returns the new record, with the tokens under "tokens"."""
    client, host = record["client"], record["host"] or f"urn:uuid:{uuid.uuid4()}"
    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    try:
        listener = _Listener(state)
    except OSError:
        raise AiError("This PC did not let VitaForge wait for the browser. A security program may be blocking it.") from None
    with listener:
        back = f"http://127.0.0.1:{listener.port}{CALLBACK}"
        asked = {"client_id": client or NEW_CLIENT, "ext_agent_host_id": host, "response_type": "code", "redirect_uri": back,
                 "scope": SCOPE, "resource": RESOURCE, "state": state, "nonce": nonce, "code_challenge_method": "S256",
                 "code_challenge": _coded(hashlib.sha256(verifier.encode("ascii")).digest())}
        if not client:
            asked["agent_name_hint"] = "VitaForge"
        if not webbrowser.open(f"{AUTHORIZE}?{urllib.parse.urlencode(asked)}"):
            raise AiError("VitaForge could not open your browser.")
        until = time.monotonic() + SIGN_IN_SECONDS
        while listener.answer is None:
            if stop.is_set():
                raise Stopped
            if time.monotonic() > until:
                raise AiError("The sign-in was not finished in time. Try again.")
            listener.handle_request()
    answer = listener.answer
    if answer.get("error") == "access_denied":
        raise AiError("The sign-in was cancelled in the browser. Nothing was connected.")
    issued = answer.get("client_id") or client
    if "error" in answer or not answer.get("code") or not CLIENT.fullmatch(issued) or issued == NEW_CLIENT:
        raise AiError("ChatGPT did not finish the sign-in. Try again.")
    if client and issued != client:
        raise AiError("ChatGPT answered for a different app, so VitaForge ignored it. Try again.")
    tokens = _tokens({"grant_type": "authorization_code", "client_id": issued, "code": answer["code"],
                      "code_verifier": verifier, "redirect_uri": back, "resource": RESOURCE})
    person = _who(tokens.get("id_token"), issued, nonce)
    if client and record["user"] not in ("", person["sub"]):
        raise AiError("That is a different ChatGPT account from last time. Try again to connect it as a new one.")
    if USE_PLAN not in str(tokens.get("scope", answer.get("scope", ""))).split():
        raise AiError("You signed in, but ChatGPT did not let VitaForge use your plan. This needs ChatGPT Plus or Pro, "
                      "and the permission it asks for left on.")
    return {"host": host, "client": issued, "user": person["sub"], "email": str(person.get("email") or ""),
            "refresh": tokens["refresh_token"], "tokens": tokens}


def _tokens(form: dict) -> dict:
    """Swap a code or a refresh token for a new set. Raises SignedOut if what was sent no longer works."""
    try:
        tokens = read_json(send(TOKEN, form=form))
        tokens["expires_in"] = int(tokens["expires_in"])
        if not all(isinstance(tokens[name], str) and tokens[name].isprintable() and tokens[name]
                   for name in ("access_token", "refresh_token")):
            raise ValueError("no tokens")
        return tokens
    except Refused as exc:
        if form["grant_type"] == "refresh_token" and exc.code in _ENDED:
            raise SignedOut from None
        raise AiError("OpenAI has a problem at its end. Try again in a few minutes." if exc.status >= 500 else
                      "ChatGPT did not accept the sign-in. Try again.") from None
    except (OSError, http.client.HTTPException):
        raise AiError("Could not reach OpenAI. Check your internet connection, then try again.") from None
    except (ValueError, KeyError, TypeError):
        raise AiError(_CONFUSED) from None


def renew(record: dict) -> dict:
    return _tokens({"grant_type": "refresh_token", "client_id": record["client"], "refresh_token": record["refresh"],
                    "resource": RESOURCE})


def revoke(record: dict) -> bool:
    """Tell OpenAI that the sign-in is over. False if it could not be told."""
    if not record["refresh"]:
        return True
    try:
        send(REVOKE, form={"token": record["refresh"], "token_type_hint": "refresh_token", "client_id": record["client"]},
             timeout=10).close()
        return True
    except (Refused, OSError, http.client.HTTPException):
        return False


# What comes before the hash in an RS256 signature: RFC 8017, section 9.2.
_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def _signed(message: bytes, signature: bytes, key: dict) -> bool:
    """Check an RS256 signature. Python has no ready-made way, and checking needs no secret."""
    modulus, power = (int.from_bytes(_decoded(key[name]), "big") for name in ("n", "e"))
    size = (modulus.bit_length() + 7) // 8
    ending = _SHA256 + hashlib.sha256(message).digest()
    if size < 256 or len(signature) != size:
        return False
    wanted = b"\0\1" + b"\xff" * (size - len(ending) - 3) + b"\0" + ending
    return pow(int.from_bytes(signature, "big"), power, modulus).to_bytes(size, "big") == wanted


def _who(token: object, client: str, nonce: str) -> dict:
    """Who signed in, once it is certain that OpenAI says so, to VitaForge, and about this sign-in."""
    try:
        head, claims, signature = str(token).split(".")
        about, person = json.loads(_decoded(head)), json.loads(_decoded(claims))
        published = read_json(send(SIGNING_KEYS))["keys"]
        key = next(key for key in published if key.get("kid") == about["kid"] and key.get("kty") == "RSA")
        audience, now = person["aud"], time.time()
        good = (about["alg"] == "RS256" and _signed(f"{head}.{claims}".encode("ascii"), _decoded(signature), key)
                and person["iss"] == ISSUER and client in (audience if isinstance(audience, list) else [audience])
                and person.get("azp", client) == client and person["exp"] > now - 60
                and hmac.compare_digest(str(person["nonce"]).encode(), nonce.encode())
                and isinstance(person["sub"], str) and person["sub"])
    except (Refused, OSError, http.client.HTTPException):
        raise AiError("VitaForge could not check the sign-in with OpenAI. Try again.") from None
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        good = False
    if not good:
        raise AiError(_CONFUSED)
    return person
