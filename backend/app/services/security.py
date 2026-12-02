import ipaddress
import socket
from urllib.parse import urlparse
from fastapi import HTTPException


def validate_remote_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(400, "Only HTTP(S) video URLs are allowed")
    if parsed.username or parsed.password:
        raise HTTPException(400, "URLs containing credentials are not allowed")

    host = parsed.hostname
    if not host:
        raise HTTPException(400, "Invalid URL")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))}
    except socket.gaierror:
        raise HTTPException(400, "Remote host could not be resolved")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise HTTPException(400, "Private and local network URLs are not allowed")
    return raw_url
