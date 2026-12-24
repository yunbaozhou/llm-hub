import ipaddress
import socket
from urllib.parse import urlparse


class UnsafeSourceUrl(ValueError):
    pass


def validate_official_url(url: str, allowed_domains: list[str]) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UnsafeSourceUrl("Only HTTPS source URLs are allowed.")
    hostname = parsed.hostname.rstrip(".").lower()
    normalized_domains = [domain.rstrip(".").lower() for domain in allowed_domains]
    if not any(hostname == domain or hostname.endswith(f".{domain}") for domain in normalized_domains):
        raise UnsafeSourceUrl("Source hostname is not registered for this provider.")
    for result in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM):
        address = ipaddress.ip_address(result[4][0])
        if not address.is_global:
            raise UnsafeSourceUrl("Source resolves to a non-public address.")
    return url

