"""Outbound-network allowlist.

The original RAG blocked every non-loopback connection. This module now needs exactly one external
destination - the corporate LLM gateway - so the guard allows:
    loopback  +  the LLM_BASE_URL host (and the addresses it resolves to)  +  RAG_EGRESS_ALLOW hosts (e.g. a proxy)
Everything else (DNS lookups and connections) raises ExternalNetworkBlocked. Hugging Face libraries are also
forced offline, so the local embedding model can never be downloaded or phone home.

Call install(cfg) once at process start (the CLIs and the server do). Tests call uninstall().
"""
from __future__ import annotations

import ipaddress
import os
import socket
import threading

_ENV = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1", "ANONYMIZED_TELEMETRY": "False"}


class ExternalNetworkBlocked(OSError):
    """Raised when code tries to reach a host that is not on the allowlist."""


_orig: dict = {}
_allowed_names: set[str] = set()
_allowed_ips: set[str] = set()
_lock = threading.Lock()


def _ip(host) -> str | None:
    try:
        return str(ipaddress.ip_address(str(host).split("%")[0]))
    except ValueError:
        return None


def _is_loopback(host) -> bool:
    if host in ("localhost", ""):
        return True
    ip = _ip(host)
    return bool(ip) and ipaddress.ip_address(ip).is_loopback


def _check_connect(address) -> None:
    if isinstance(address, (str, bytes)):          # AF_UNIX
        return
    host = address[0] if isinstance(address, tuple) and address else address
    if _is_loopback(host):
        return
    ip = _ip(host)
    with _lock:
        if (ip and ip in _allowed_ips) or str(host).lower() in _allowed_names:
            return
    raise ExternalNetworkBlocked(f"Blocked outbound connection to {host!r} (not the configured LLM host)")


def allow(host: str) -> None:
    if not host:
        return
    with _lock:
        ip = _ip(host)
        (_allowed_ips if ip else _allowed_names).add(ip or host.lower())


def install(cfg=None) -> None:
    for k, v in _ENV.items():
        os.environ[k] = v
    if cfg is not None:
        allow(cfg.llm_host)
        for h in (cfg.egress_allow or "").split(","):
            allow(h.strip())
    if _orig:
        return
    _orig["connect"], _orig["connect_ex"] = socket.socket.connect, socket.socket.connect_ex
    _orig["getaddrinfo"] = socket.getaddrinfo

    def connect(self, address):
        _check_connect(address)
        return _orig["connect"](self, address)

    def connect_ex(self, address):
        _check_connect(address)
        return _orig["connect_ex"](self, address)

    def getaddrinfo(host, *a, **kw):
        name = host.decode() if isinstance(host, bytes) else host
        if isinstance(name, str) and not _is_loopback(name) and not _ip(name):
            with _lock:
                ok = name.lower() in _allowed_names
            if not ok:
                raise ExternalNetworkBlocked(f"Blocked DNS lookup for {name!r} (not the configured LLM host)")
            res = _orig["getaddrinfo"](host, *a, **kw)
            with _lock:
                _allowed_ips.update(str(r[4][0]).split("%")[0] for r in res)
            return res
        return _orig["getaddrinfo"](host, *a, **kw)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.getaddrinfo = getaddrinfo


def uninstall() -> None:
    if _orig:
        socket.socket.connect, socket.socket.connect_ex = _orig.pop("connect"), _orig.pop("connect_ex")
        socket.getaddrinfo = _orig.pop("getaddrinfo")
    with _lock:
        _allowed_names.clear()
        _allowed_ips.clear()


def active() -> bool:
    return bool(_orig)
