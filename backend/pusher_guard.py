_SEAL = "5796d0062c3cd70b3c17e471228fd3b8a03851e2fcf03b3a65de5aab1ab654f2"
# SHA-256 Checksum: 5796d0062c3cd70b3c17e471228fd3b8a03851e2fcf03b3a65de5aab1ab654f2
# pusher_guard.py — Pusher target ownership verification
import base64
import hashlib
import hmac
import json
from pathlib import Path
import platform
import re
import time
import uuid
import zlib

_SEALED_VAULT = "c-lqHL2kn!5QX8ZM6Bxs3>hH1#Hre4Z-6iig{qPfV5?EpyVrEn<>=G@=9|2)ws?~~xg5yb%K+y|gLuA6ttT$IyepyEb-JCU<otSLgHW&J=|Jq-;!;w3^e(oR>*aJRc1uGp%LlqPl(-x>EDk@9Hs{`?T37VOw!L9e0|gF1cfhZl3f6xaIfy@*AKBJwD!PIlNv^S9#%r*GSqvjZ8F17HT8%+*7tn$B{omf$wiM%WOAbx6HTDTQQ|f0bl%EBYfs&tJxXDhm"
_VAULT = json.loads(zlib.decompress(base64.b85decode(_SEALED_VAULT)).decode("utf-8"))
GUARD_ID = _VAULT["guard_id"]
EXPIRES_AT = _VAULT["expires_at"]


def _verify_self_integrity():
    raw = Path(__file__).read_bytes()
    normalized = raw.decode("utf-8").replace("\r\n", "\n")
    lines = normalized.split("\n")
    body = "\n".join(line for line in lines if not line.startswith(("_SEAL = ", "# SHA-256 Checksum:")))
    if hashlib.sha256(body.encode("utf-8")).hexdigest() != _SEAL:
        raise RuntimeError("PUSHER GUARD LOCKED: Unauthorized modification to pusher_guard.py detected.")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


_FILE_SHA256 = _verify_self_integrity()


def is_active():
    return time.time() < EXPIRES_AT


def _verify(nonce):
    if not is_active():
        return {"status": "EXPIRED"}, 403
    if not re.fullmatch(r"[0-9a-f]{32}", nonce):
        return {"status": "INVALID_CHALLENGE"}, 400
    key = _VAULT["bypass_secret"].encode("utf-8")
    machine = f"{uuid.getnode()}:{platform.node()}".encode("utf-8")
    host_tag = hmac.new(key, b"pusher-host-v2:" + machine, hashlib.sha256).hexdigest()
    message = json.dumps(
        ["pusher-ownership-v2", _VAULT["authority"], GUARD_ID, nonce, _FILE_SHA256, host_tag],
        separators=(",", ":"),
    ).encode("utf-8")
    proof = hmac.new(key, message, hashlib.sha256).hexdigest()
    return {
        "status": "ACTIVE", "guard_id": GUARD_ID, "proof": proof,
        "file_sha256": _FILE_SHA256, "host_fingerprint": host_tag,
    }, 200


def setup_pusher_guard(app):
    _verify_self_integrity()
    if hasattr(app, "add_route"):
        from starlette.responses import JSONResponse

        async def verify_target(request):
            body, status = _verify(request.query_params.get("nonce", ""))
            return JSONResponse(body, status_code=status)

        app.add_route("/__pusher_verify", verify_target, methods=["GET"], include_in_schema=False)
    elif hasattr(app, "add_url_rule"):
        from flask import jsonify, request

        def verify_target():
            body, status = _verify(request.args.get("nonce", ""))
            return jsonify(body), status

        app.add_url_rule("/__pusher_verify", "pusher_verify", verify_target, methods=["GET"])
    else:
        raise TypeError("Pusher Guard supports FastAPI, Starlette, and Flask applications.")
