from __future__ import annotations

from pathlib import Path
import pytest

from lexagent.config import Settings
from lexagent.db import Database


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Settings:
    repo = tmp_path / "target_repo"
    repo.mkdir()
    (repo / "package.json").write_text('{"name":"clpa-test","version":"0.1.0","scripts":{"test":"true"}}', encoding="utf-8")
    (repo / "firebase-applet-config.json").write_text(
        '{"projectId":"intelligent-cosine-kghtt","firestoreDatabaseId":"ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34","authDomain":"intelligent-cosine-kghtt.firebaseapp.com"}',
        encoding="utf-8",
    )
    (repo / "firestore.rules").write_text("rules_version = '2';", encoding="utf-8")
    s = Settings(
        data_dir=tmp_path / "data",
        target_repo_path=repo,
        owner_token="lex_test_owner_token_1234567890abcdef",
        allow_preview=True,
        free_tier_only=True,
        telegram_bot_token="123456789:ABCDEFGHijklmnopqrstuvwxyz_123456",
        telegram_allowed_user_id="99887766",
        telegram_webhook_secret="tg_secret_xyz_123",
    )
    s.ensure_dirs()
    return s


@pytest.fixture
def tmp_db(tmp_settings: Settings) -> Database:
    return Database(tmp_settings.db_path)


@pytest.fixture(autouse=True)
def deny_external_test_network(monkeypatch):
    """Ordinary tests must use mocks; no external services or DNS requests."""
    import ipaddress
    import socket

    def local_host(host):
        if host is None or host in ("localhost", "localhost."):
            return True
        if isinstance(host, bytes):
            host = host.decode("ascii")
        try:
            return ipaddress.ip_address(host.split("%")[0]).is_loopback
        except (ValueError, AttributeError):
            return False

    original_dns = socket.getaddrinfo
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def guarded_dns(host, *args, **kwargs):
        if not local_host(host):
            raise OSError("External DNS disabled in offline tests")
        return original_dns(host, *args, **kwargs)

    def guard_address(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            if not isinstance(address, tuple) or not local_host(address[0]):
                raise OSError("External network disabled in offline tests")

    def guarded_connect(sock, address):
        guard_address(sock, address)
        return original_connect(sock, address)

    def guarded_connect_ex(sock, address):
        guard_address(sock, address)
        return original_connect_ex(sock, address)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_dns)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)

    # Block at HTTP transport entry as well, before any URL with a test token can
    # reach a real connection. Explicit MockTransport is still supported.
    import httpx
    original_send = httpx.Client.send
    original_async_send = httpx.AsyncClient.send

    from starlette.testclient import _TestClientTransport

    def permitted_http(client, request):
        return isinstance(client._transport, (httpx.MockTransport, httpx.ASGITransport, httpx.WSGITransport, _TestClientTransport)) or local_host(request.url.host)

    def guarded_send(client, request, *args, **kwargs):
        if not permitted_http(client, request):
            raise httpx.ConnectError("External HTTP disabled in offline tests")
        return original_send(client, request, *args, **kwargs)

    async def guarded_async_send(client, request, *args, **kwargs):
        if not permitted_http(client, request):
            raise httpx.ConnectError("External HTTP disabled in offline tests")
        return await original_async_send(client, request, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "send", guarded_send)
    monkeypatch.setattr(httpx.AsyncClient, "send", guarded_async_send)
