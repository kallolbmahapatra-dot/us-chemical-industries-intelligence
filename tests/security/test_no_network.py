"""Proves the autouse guard in tests/conftest.py blocks real connections (N §1)."""

from __future__ import annotations

import socket
import urllib.request

import httpx
import psycopg
import pytest

from tests.conftest import NetworkAccessBlocked


def test_socket_connections_and_dns_are_blocked() -> None:
    with pytest.raises(NetworkAccessBlocked):
        socket.create_connection(("example.com", 443), timeout=1)
    with pytest.raises(NetworkAccessBlocked):
        socket.getaddrinfo("example.com", 443)
    with pytest.raises(NetworkAccessBlocked):
        socket.gethostbyname("example.com")
    with socket.socket() as sock, pytest.raises(NetworkAccessBlocked):
        sock.connect(("127.0.0.1", 9))


def test_http_clients_cannot_reach_the_network() -> None:
    with pytest.raises(NetworkAccessBlocked):
        urllib.request.urlopen("https://example.com/", timeout=1)
    with httpx.Client(trust_env=False) as client, pytest.raises(NetworkAccessBlocked):
        client.get("https://example.com/")


def test_libpq_connections_are_blocked() -> None:
    with pytest.raises(NetworkAccessBlocked):
        psycopg.connect("postgresql://u:p@db.example.com:5432/postgres")
