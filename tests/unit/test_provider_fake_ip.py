import socket

import pytest

from xdsh.core.providers import ProviderError, check_endpoint_dns


@pytest.mark.parametrize("enabled,host,address,allowed", [
    ("", "api.example.com", "198.18.0.18", False),
    ("api.example.com", "api.example.com", "198.18.0.18", True),
    ("api.example.com", "api.example.com", "198.19.255.254", True),
    ("api.example.com", "evil.example.com", "198.18.0.18", False),
    ("*.example.com", "api.example.com", "198.18.0.18", False),
    ("api.example.com", "api.example.com", "127.0.0.1", False),
    ("api.example.com", "api.example.com", "10.0.0.1", False),
    ("api.example.com", "api.example.com", "169.254.169.254", False),
    ("api.example.com", "api.example.com", "::1", False),
    ("", "api.example.com", "8.8.8.8", True),
])
def test_operator_scoped_fake_ip(
    monkeypatch: pytest.MonkeyPatch, enabled: str, host: str, address: str, allowed: bool,
) -> None:
    monkeypatch.setenv("XDSH_PROVIDER_FAKE_IP_HOSTS", enabled)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)),
    ])
    if allowed:
        check_endpoint_dns(f"https://{host}/v1")
    else:
        with pytest.raises(ProviderError):
            check_endpoint_dns(f"https://{host}/v1")


def test_fake_ip_opt_in_still_rejects_mixed_private_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDSH_PROVIDER_FAKE_IP_HOSTS", "api.example.com")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))
        for address in ("198.18.0.18", "10.0.0.1")
    ])
    with pytest.raises(ProviderError):
        check_endpoint_dns("https://api.example.com/v1")
