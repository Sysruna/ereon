"""Pure-stdlib RFC 8032 Ed25519 (EdDSA) & RFC 9449 DPoP proof generator for sender-constrained vestmd evaluation."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import uuid
from typing import Any, Dict, Tuple

_P = (1 << 255) - 19
_L = (1 << 252) + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y: int) -> int:
    xx = ((y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _xrecover(_BY)
_B = (_BX % _P, _BY % _P, 1, (_BX * _BY) % _P)


def _ed_add(p1: Tuple[int, int, int, int], p2: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (2 * t1 * t2 * _D) % _P
    d = (2 * z1 * z2) % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return (e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P


def _ed_mul(pt: Tuple[int, int, int, int], scalar: int) -> Tuple[int, int, int, int]:
    res = (0, 1, 1, 0)
    cur = pt
    k = scalar
    while k > 0:
        if k & 1:
            res = _ed_add(res, cur)
        cur = _ed_add(cur, cur)
        k >>= 1
    return res


def _encode_point(pt: Tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, _P - 2, _P)
    xp = (x * zi) % _P
    yp = (y * zi) % _P
    raw = bytearray(yp.to_bytes(32, "little"))
    raw[31] |= (xp & 1) << 7
    return bytes(raw)


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def jcs_dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class EphemeralDpopKey:
    """Zero-dependency Ed25519 DPoP holder key compatible with Sysruna/vestmd RFC 9449 verifier."""

    def __init__(self, seed: bytes | None = None) -> None:
        self.seed = seed if (seed and len(seed) == 32) else os.urandom(32)
        h = hashlib.sha512(self.seed).digest()
        a = int.from_bytes(h[:32], "little")
        a &= (1 << 254) - 8
        a |= 1 << 254
        self._a = a
        self._prefix = h[32:]
        self.pub = _encode_point(_ed_mul(_B, a))

    def public_jwk(self) -> Dict[str, str]:
        return {"crv": "Ed25519", "kty": "OKP", "x": b64u(self.pub)}

    def thumbprint_rfc7638(self) -> str:
        jwk = self.public_jwk()
        canon = jcs_dumps({"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"]})
        return b64u(hashlib.sha256(canon.encode("utf-8")).digest())

    def sign(self, msg: bytes) -> bytes:
        r = int.from_bytes(hashlib.sha512(self._prefix + msg).digest(), "little") % _L
        r_bytes = _encode_point(_ed_mul(_B, r))
        k = int.from_bytes(hashlib.sha512(r_bytes + self.pub + msg).digest(), "little") % _L
        s = (r + k * self._a) % _L
        return r_bytes + s.to_bytes(32, "little")

    def create_proof(self, htm: str, htu: str, access_token: str | None = None) -> str:
        hdr = {"alg": "EdDSA", "typ": "dpop+jwt", "jwk": self.public_jwk()}
        claims: Dict[str, Any] = {
            "htm": htm.upper(),
            "htu": htu,
            "iat": int(time.time()),
            "jti": f"dpop_{uuid.uuid4().hex}",
        }
        if access_token:
            claims["ath"] = b64u(hashlib.sha256(access_token.encode("ascii")).digest())
        signing_input = f"{b64u(jcs_dumps(hdr).encode('utf-8'))}.{b64u(jcs_dumps(claims).encode('utf-8'))}"
        sig = self.sign(signing_input.encode("ascii"))
        return f"{signing_input}.{b64u(sig)}"
