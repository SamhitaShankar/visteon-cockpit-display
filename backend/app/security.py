"""Lightweight origin and access-control helpers for local-network cockpit serving."""

from __future__ import annotations

import ipaddress
import os
import secrets
from urllib.parse import urlparse


def is_localhost_client(host: str | None) -> bool:
    if not host:
        return False
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def _is_local_or_lan_origin(origin: str) -> bool:
    try:
        parsed = urlparse(origin)
    except Exception:
        return False
    hostname = parsed.hostname
    if not hostname:
        return False
    if hostname in ("localhost", "127.0.0.1", "::1") or hostname.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(hostname)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def is_origin_allowed(origin: str | None, allowed_origins_env: str | None = None) -> bool:
    if not origin:
        return True
    env_val = (
        allowed_origins_env
        if allowed_origins_env is not None
        else os.getenv("VISTEON_ALLOWED_ORIGINS", "")
    ).strip()
    if env_val:
        allowed = {o.strip().rstrip("/") for o in env_val.split(",") if o.strip()}
        return origin.rstrip("/") in allowed
    return _is_local_or_lan_origin(origin)


def extract_token(headers: dict[str, str]) -> str | None:
    lowered = {k.lower(): v for k, v in headers.items()}
    auth = lowered.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    x_token = lowered.get("x-visteon-token", "").strip()
    if x_token:
        return x_token
    cookie_header = lowered.get("cookie", "")
    if cookie_header:
        for part in cookie_header.split(";"):
            name, _, val = part.strip().partition("=")
            if name.strip() == "visteon_session" and val.strip():
                return val.strip()
    return None


def is_read_authorized(headers: dict[str, str], access_token: str | None = None) -> bool:
    expected = (
        access_token
        if access_token is not None
        else os.getenv("VISTEON_ACCESS_TOKEN", "")
    ).strip()
    if not expected:
        return True
    provided = extract_token(headers)
    if not provided:
        return False
    return secrets.compare_digest(provided, expected)


def _is_trusted_host(client_host: str | None, trusted_hosts_env: str | None = None) -> bool:
    if not client_host:
        return False
    raw = (
        trusted_hosts_env
        if trusted_hosts_env is not None
        else os.getenv("VISTEON_TRUSTED_CONTROL_HOSTS", "")
    ).strip()
    if not raw:
        return False
    entries = [item.strip() for item in raw.split(",") if item.strip()]
    if client_host in entries:
        return True
    try:
        client_ip = ipaddress.ip_address(client_host)
    except ValueError:
        return False
    for entry in entries:
        try:
            if "/" in entry:
                if client_ip in ipaddress.ip_network(entry, strict=False):
                    return True
            elif client_ip == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def is_control_authorized(
    client_host: str | None,
    headers: dict[str, str],
    access_token: str | None = None,
    allow_lan_control: bool | None = None,
    trusted_hosts: str | None = None,
) -> bool:
    if is_localhost_client(client_host):
        return True

    expected = (
        access_token
        if access_token is not None
        else os.getenv("VISTEON_ACCESS_TOKEN", "")
    ).strip()
    if expected:
        provided = extract_token(headers)
        return bool(provided and secrets.compare_digest(provided, expected))

    if _is_trusted_host(client_host, trusted_hosts):
        return True

    if allow_lan_control is None:
        allow_lan_control = os.getenv("VISTEON_ALLOW_LAN_CONTROL", "false").lower() == "true"
    return allow_lan_control
