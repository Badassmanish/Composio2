"""URL policy: the pre-execution gateway from Phase 3, without a microVM.

Two jobs, both deterministic and both applied before a socket is opened:

1. **SSRF protection.** Pasted URLs (S7) are attacker-controlled input. Only
   http/https is allowed, and the resolved address must be public: RFC1918,
   loopback, link-local, CGNAT, IPv6 unique-local and the cloud metadata
   addresses are refused. Hostnames are resolved with ``socket.getaddrinfo`` and
   every returned address is checked, so a DNS name pointing at 127.0.0.1 does
   not slip through.

2. **Docs-host allowlist.** Evidence may only come from the provider's own
   documentation host. This is the rule that stopped a marketing page being cited
   as a requirement in the previous build, and it is enforced here rather than in
   the extractor so nothing downstream can widen it.

The guide puts this in a Docker/microVM policy gateway. This is the same
enforcement at the application edge, which is what a free serverless deployment
can actually run; the deviation is recorded in docs/DEVIATIONS.md.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

# Multi-label public suffixes we care about for registrable-domain comparison.
_TWO_LABEL_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "co.in", "net.in", "org.in", "co.jp",
    "or.jp", "ne.jp", "com.au", "net.au", "org.au", "co.nz", "com.br", "com.mx",
    "co.za", "com.sg", "com.hk", "co.kr", "com.tr", "com.cn", "com.tw",
}

BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

DOCS_HOST_PREFIXES = (
    "developer.",
    "developers.",
    "developerhub.",
    "docs.",
    "api.",
    "platform.",
    "learn.",
    "help.",
    "dev.",
    "develop.",
    "documentation.",
    "auth.",
    "login.",  # allowed as a fetch target, never as evidence (see is_docs_host)
)

DOCS_PATH_MARKERS = (
    "/docs/",
    "/doc/",
    "/documentation",
    "/api/",
    "/developer",
    "/developers",
    "/guides/",
    "/reference",
    "/oauth",
    "/authentication",
    "/auth/",
)


class PolicyViolation(Exception):
    """Raised when a URL fails the gateway. Never swallowed silently."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"{reason}: {url}")
        self.url = url
        self.reason = reason


def registrable_domain(host: str) -> str:
    """Best-effort eTLD+1 without shipping a public-suffix list."""
    host = (host or "").lower().strip(".")
    if not host:
        return ""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    if ".".join(labels[-2:]) in _TWO_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _is_public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast:
        return False
    if ip.is_reserved or ip.is_unspecified:
        return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip in ipaddress.ip_network("fc00::/7"):
        return False
    return True


def check_url(url: str, allow_private: bool = False) -> str:
    """Return the URL if it is safe to fetch, else raise PolicyViolation."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise PolicyViolation(url, "non-HTTP(S) scheme refused")
    if not parsed.hostname:
        raise PolicyViolation(url, "URL has no host")
    host = parsed.hostname.lower()
    if host in BLOCKED_HOSTS:
        raise PolicyViolation(url, "cloud metadata host refused")
    if allow_private:
        return url
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        # gaierror is the normal shape; some sandboxes (Vercel's included) answer a
        # missing name with EBUSY. Both mean the same thing: this host does not
        # resolve, so nothing is fetched.
        raise PolicyViolation(url, f"DNS resolution failed ({exc.__class__.__name__}: {exc})") from exc
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise PolicyViolation(url, "host did not resolve")
    for address in addresses:
        if not _is_public_ip(address):
            raise PolicyViolation(url, f"resolves to a non-public address ({address})")
    return url


def is_docs_host(url: str, provider_domains: Sequence[str] = (), extra_domains: Sequence[str] = ()) -> bool:
    """Is this the provider's own documentation surface?

    True only when the host belongs to the provider (same registrable domain, or
    an explicitly allowed corporate docs domain such as developer.atlassian.com
    for Trello) AND it looks like a docs surface rather than a marketing page.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    allowed_roots = {registrable_domain(d) for d in provider_domains if d}
    allowed_roots |= {registrable_domain(d) for d in extra_domains if d}
    if allowed_roots and registrable_domain(host) not in allowed_roots:
        return False
    path = parsed.path.lower()
    if any(host.startswith(prefix) for prefix in DOCS_HOST_PREFIXES if prefix != "login."):
        return True
    if any(marker in path for marker in DOCS_PATH_MARKERS):
        return True
    return False


def is_marketing_page(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if host.startswith(("www.", "marketing.")) and not any(m in path for m in DOCS_PATH_MARKERS):
        return True
    return path in ("", "/")


def hosts_from(urls: Iterable[str]) -> List[str]:
    out: List[str] = []
    for url in urls:
        host = (urlparse(url).hostname or "").lower()
        if host and host not in out:
            out.append(host)
    return out


def split_host(url: str) -> Tuple[str, str]:
    parsed = urlparse(url)
    return (parsed.hostname or "").lower(), parsed.path
