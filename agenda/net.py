"""Downloads from sites that aren't ours (owner, 2027-01-02, from a review ChatGPT made of the crawler): an address read on a
web page, in its robots.txt or in a redirect may point at the machine that reads it or its network, or at one of its files
('Sitemap: file:///…', which urllib opens). Only http and https, and only to public addresses, looked at when connecting: so
every redirect is checked too, and a name can't change its address between the check and the connection."""
from __future__ import annotations

import http.client
import ipaddress
import socket
import urllib.error
import urllib.request


class Refused(urllib.error.URLError):
    """Not an address of the public internet. An OSError, like a site that doesn't answer."""


def public(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a  # '::ffff:127.0.0.1'
    return a.is_global and not a.is_multicast


def _connect(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kw):
    host, port = address
    ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    if not ips or not all(public(ip) for ip in ips):
        raise Refused(f"{host} no es una dirección pública")
    for i, ip in enumerate(ips):
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError:
            if i == len(ips) - 1:
                raise


class _HTTP(http.client.HTTPConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _connect


class _HTTPS(http.client.HTTPSConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _connect


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS, req, context=self._context)


def _opener() -> urllib.request.OpenerDirector:
    """build_opener() would add file:, ftp:, data: and the system's proxy."""
    o = urllib.request.OpenerDirector()
    for h in (_HTTPHandler(), _HTTPSHandler(), urllib.request.HTTPRedirectHandler(), urllib.request.HTTPDefaultErrorHandler(),
              urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        o.add_handler(h)
    return o


def urlopen(req, timeout: float = 60):
    """urllib.request.urlopen for an address that comes from somebody else."""
    return _opener().open(req, timeout=timeout)
