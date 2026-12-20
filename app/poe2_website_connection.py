"""Connections to buildschmiede.de that also work where Python's usual way fails.

Sadred's Runbook (20.12.2026) never reached the website while PowerShell did: every request from Python failed, the
lexicon stayed on its bundled data and the market prices on "nicht verfügbar". The website's certificate comes from
Let's Encrypt (YE1 → Root YE → ISRG Root X2 → ISRG Root X1); Python trusts only the roots already in the Windows
store, and Windows fetches ISRG roots only on demand (never, with AutoRoot turned off). GGG's Trade, with a GlobalSign
root every Windows has, kept working. So every request to the website here:

- trusts the ISRG roots shipped below as well as the system's own (website_context);
- after a rejected certificate tries once more without Python's strict X.509 rules (VERIFY_X509_STRICT, set since
  Python 3.13), still checking the chain and the host name: some antivirus roots break those rules;
- after a timeout or a broken connection tries once more over IPv4 alone: the website has IPv6, GGG has not.

A way that worked is kept for the next requests of this run and named once in the log (overlay_fehler.txt)."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
import errno
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
import logging
import socket
import ssl
import sys
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, build_opener

WEBSITE_HOSTS = frozenset({"buildschmiede.de", "www.buildschmiede.de"})
LOG = logging.getLogger("poe2.website")

# ISRG Root X1, ISRG Root X2 and Root YE from https://letsencrypt.org/certificates/ (self-signed). Their SHA-256
# fingerprints were checked on 20.12.2026 against the DER files there, X1 also against crt.sh (id 9314791).
ISRG_ROOTS = """\
-----BEGIN CERTIFICATE-----
MIIFazCCA1OgAwIBAgIRAIIQz7DSQONZRGPgu2OCiwAwDQYJKoZIhvcNAQELBQAw
TzELMAkGA1UEBhMCVVMxKTAnBgNVBAoTIEludGVybmV0IFNlY3VyaXR5IFJlc2Vh
cmNoIEdyb3VwMRUwEwYDVQQDEwxJU1JHIFJvb3QgWDEwHhcNMTUwNjA0MTEwNDM4
WhcNMzUwNjA0MTEwNDM4WjBPMQswCQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJu
ZXQgU2VjdXJpdHkgUmVzZWFyY2ggR3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBY
MTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAK3oJHP0FDfzm54rVygc
h77ct984kIxuPOZXoHj3dcKi/vVqbvYATyjb3miGbESTtrFj/RQSa78f0uoxmyF+
0TM8ukj13Xnfs7j/EvEhmkvBioZxaUpmZmyPfjxwv60pIgbz5MDmgK7iS4+3mX6U
A5/TR5d8mUgjU+g4rk8Kb4Mu0UlXjIB0ttov0DiNewNwIRt18jA8+o+u3dpjq+sW
T8KOEUt+zwvo/7V3LvSye0rgTBIlDHCNAymg4VMk7BPZ7hm/ELNKjD+Jo2FR3qyH
B5T0Y3HsLuJvW5iB4YlcNHlsdu87kGJ55tukmi8mxdAQ4Q7e2RCOFvu396j3x+UC
B5iPNgiV5+I3lg02dZ77DnKxHZu8A/lJBdiB3QW0KtZB6awBdpUKD9jf1b0SHzUv
KBds0pjBqAlkd25HN7rOrFleaJ1/ctaJxQZBKT5ZPt0m9STJEadao0xAH0ahmbWn
OlFuhjuefXKnEgV4We0+UXgVCwOPjdAvBbI+e0ocS3MFEvzG6uBQE3xDk3SzynTn
jh8BCNAw1FtxNrQHusEwMFxIt4I7mKZ9YIqioymCzLq9gwQbooMDQaHWBfEbwrbw
qHyGO0aoSCqI3Haadr8faqU9GY/rOPNk3sgrDQoo//fb4hVC1CLQJ13hef4Y53CI
rU7m2Ys6xt0nUW7/vGT1M0NPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNV
HRMBAf8EBTADAQH/MB0GA1UdDgQWBBR5tFnme7bl5AFzgAiIyBpY9umbbjANBgkq
hkiG9w0BAQsFAAOCAgEAVR9YqbyyqFDQDLHYGmkgJykIrGF1XIpu+ILlaS/V9lZL
ubhzEFnTIZd+50xx+7LSYK05qAvqFyFWhfFQDlnrzuBZ6brJFe+GnY+EgPbk6ZGQ
3BebYhtF8GaV0nxvwuo77x/Py9auJ/GpsMiu/X1+mvoiBOv/2X/qkSsisRcOj/KK
NFtY2PwByVS5uCbMiogziUwthDyC3+6WVwW6LLv3xLfHTjuCvjHIInNzktHCgKQ5
ORAzI4JMPJ+GslWYHb4phowim57iaztXOoJwTdwJx4nLCgdNbOhdjsnvzqvHu7Ur
TkXWStAmzOVyyghqpZXjFaH3pO3JLF+l+/+sKAIuvtd7u+Nxe5AW0wdeRlN8NwdC
jNPElpzVmbUq4JUagEiuTDkHzsxHpFKVK7q4+63SM1N95R1NbdWhscdCb+ZAJzVc
oyi3B43njTOQ5yOf+1CceWxG1bQVs5ZufpsMljq4Ui0/1lvh+wjChP4kqKOJ2qxq
4RgqsahDYVvTH9w7jXbyLeiNdd8XM2w9U/t7y0Ff/9yi0GE44Za4rF2LN9d11TPA
mRGunUHBcnWEvgJBQl9nJEiU0Zsnvgc/ubhPgXRR4Xq37Z0j4r7g1SgEEzwxA57d
emyPxgcYxn/eR44/KJ4EBs+lVDR3veyJm+kXQ99b21/+jh5Xos1AnX5iItreGCc=
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIICGzCCAaGgAwIBAgIQQdKd0XLq7qeAwSxs6S+HUjAKBggqhkjOPQQDAzBPMQsw
CQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJuZXQgU2VjdXJpdHkgUmVzZWFyY2gg
R3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBYMjAeFw0yMDA5MDQwMDAwMDBaFw00
MDA5MTcxNjAwMDBaME8xCzAJBgNVBAYTAlVTMSkwJwYDVQQKEyBJbnRlcm5ldCBT
ZWN1cml0eSBSZXNlYXJjaCBHcm91cDEVMBMGA1UEAxMMSVNSRyBSb290IFgyMHYw
EAYHKoZIzj0CAQYFK4EEACIDYgAEzZvVn4CDCuwJSvMWSj5cz3es3mcFDR0HttwW
+1qLFNvicWDEukWVEYmO6gbf9yoWHKS5xcUy4APgHoIYOIvXRdgKam7mAHf7AlF9
ItgKbppbd9/w+kHsOdx1ymgHDB/qo0IwQDAOBgNVHQ8BAf8EBAMCAQYwDwYDVR0T
AQH/BAUwAwEB/zAdBgNVHQ4EFgQUfEKWrt5LSDv6kviejM9ti6lyN5UwCgYIKoZI
zj0EAwMDaAAwZQIwe3lORlCEwkSHRhtFcP9Ymd70/aTSVaYgLXTWNLxBo1BfASdW
tL4ndQavEi51mI38AjEAi/V3bNTIZargCyzuFJ0nN6T5U6VR5CmD1/iQMVtCnwr1
/q4AaOeMSQ+2b1tbFfLn
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIB2TCCAWCgAwIBAgIRAKQCa6LvbHwg1AR+XmWmk4AwCgYIKoZIzj0EAwMwLjEL
MAkGA1UEBhMCVVMxDTALBgNVBAoTBElTUkcxEDAOBgNVBAMTB1Jvb3QgWUUwHhcN
MjUwOTAzMDAwMDAwWhcNNDUwOTAyMjM1OTU5WjAuMQswCQYDVQQGEwJVUzENMAsG
A1UEChMESVNSRzEQMA4GA1UEAxMHUm9vdCBZRTB2MBAGByqGSM49AgEGBSuBBAAi
A2IABDwS/6vhrcVqcbBo+wgdI3fwn9x7DNJJOY/lTOti0vkwuRN87RhEhTH17E7X
yFjWsPYhIPt/wzOqxTd2b+4ZJNy9ID04YywF9U5zasDVyGSNErVNtz8uSGh5izW8
7j77GaNCMEAwDgYDVR0PAQH/BAQDAgEGMA8GA1UdEwEB/wQFMAMBAf8wHQYDVR0O
BBYEFKPIJlqOoUzQNWP8myPIOq5W809WMAoGCCqGSM49BAMDA2cAMGQCMHhMr8N9
LdL1VQKs9BdV81r76eXRB6mtjuNjzk6/lBsPNToWLTDzGYgtQKO1jl63uAIwGV7m
onyF377c+MM1oqVNs17sgu7F9YKZwgLmVbeOMDbKAXHtKMDLbiGllCcs8f47
-----END CERTIFICATE-----"""
ISRG_ROOT_SHA256 = {
    "ISRG Root X1": "96BCEC06264976F37460779ACF28C5A7CFE8A3C0AAE11A8FFCEE05C0BDDF08C6",
    "ISRG Root X2": "69729B8E15A86EFC177A57AFB7171DFC64ADD28C2FCA8CF1507E34453CCB1470",
    "Root YE": "E14FFCAD5B0025731006CAA43A121A22D8E9700F4FB9CF852F02A708AA5D5666",
}
# Network errors after which IPv4 alone may still get through (no route over IPv6, address not available).
UNREACHABLE = frozenset({errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL, 10049, 10051, 10065})


@dataclass(frozen=True)
class Route:
    """One way to the website: with Python's strict X.509 rules or without, over any address or IPv4 alone."""

    strict: bool = True
    ipv4: bool = False

    def describe(self):
        parts = ([] if self.strict else ["ohne strenge X.509-Regeln"]) + (["nur IPv4"] if self.ipv4 else [])
        return ", ".join(parts) or "normal"


DIRECT = Route()
_lock = Lock()
_preferred = DIRECT
_announced = set()


def _system_context():
    return ssl.create_default_context()


@lru_cache(maxsize=2)
def website_context(strict=True):
    """The system's trusted roots plus the shipped ISRG roots; `strict=False` without VERIFY_X509_STRICT. The chain
    and the host name are always checked."""
    context = _system_context()
    _note_missing_roots(context)
    context.load_verify_locations(cadata=ISRG_ROOTS)
    if not strict:
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def _note_missing_roots(context):
    """Logs once when the Windows store lacks the website's roots: then only the shipped ones let it through."""
    if sys.platform != "win32" or "roots" in _announced:
        return
    _announced.add("roots")
    known = {sha256(der).hexdigest().upper() for der in context.get_ca_certs(binary_form=True)}
    missing = [name for name, fingerprint in ISRG_ROOT_SHA256.items() if fingerprint not in known]
    if {"ISRG Root X1", "ISRG Root X2"} <= set(missing):
        LOG.info("Windows-Zertifikatsspeicher ohne %s: Abrufe an buildschmiede.de nutzen die mitgelieferten "
                 "Wurzeln des Runbooks.", ", ".join(missing))


def _cause(error):
    """The error behind urllib's URLError, which wraps connection and certificate errors."""
    if isinstance(error, URLError) and not isinstance(error, HTTPError) and isinstance(error.reason, BaseException):
        return error.reason
    return error


def connection_problem(error):
    """A request that got no usable answer in a few plain words (German, English), for the HUD, the price check and
    the settings; None when the website answered and only its content was wrong. Sadred's Runbook (20.12.2026)
    said only "nicht verfügbar" while every request failed."""
    error = _cause(error)
    if isinstance(error, ssl.SSLCertVerificationError):
        return "Zertifikat der Website abgelehnt", "the website's certificate was rejected"
    if isinstance(error, ssl.SSLError):
        return "verschlüsselte Verbindung gescheitert", "the secure connection failed"
    if isinstance(error, TimeoutError):
        return "Zeitüberschreitung", "timed out"
    if isinstance(error, socket.gaierror):
        return "Adresse buildschmiede.de nicht gefunden", "address buildschmiede.de not found"
    if isinstance(error, ConnectionError):
        return "Verbindung abgewiesen oder abgebrochen", "connection refused or dropped"
    text = f"HTTP {error.code}" if isinstance(error, HTTPError) else str(error)
    if text in ("HTTP 401", "HTTP 403"):
        # Cloudflare in front of the website refuses some callers, e.g. the user agent Python-urllib (20.12.2026).
        code = text[5:]
        return f"Website lehnt die Anfrage ab ({code})", f"the website refused the request ({code})"
    if text.startswith("HTTP ") and text[5:].isdigit():
        return f"Website antwortet mit Fehler {text[5:]}", f"the website answered with error {text[5:]}"
    if isinstance(error, (OSError, HTTPException)):
        return "Website nicht erreichbar", "website not reachable"
    return None


def next_route(route, error):
    """The way to try after `error` on `route`, or None when no other way can help."""
    cause = _cause(error)
    if isinstance(cause, ssl.SSLCertVerificationError):
        return replace(route, strict=False) if route.strict else None
    if route.ipv4 or isinstance(cause, (HTTPError, socket.gaierror)):
        return None
    if isinstance(cause, (TimeoutError, ConnectionError, ssl.SSLEOFError)) or (
            type(cause) is OSError and (cause.errno in UNREACHABLE or getattr(cause, "winerror", None) in UNREACHABLE)):
        return replace(route, ipv4=True)
    return None


def through_routes(host, attempt):
    """attempt(route) for a request to `host`. For buildschmiede.de another way follows a failed one (next_route),
    starting with the way that worked last; the error of the last way tried names every way in `website_routes`.
    Other hosts get attempt(None): their usual connection, as before."""
    global _preferred
    if host not in WEBSITE_HOSTS:
        return attempt(None)
    with _lock:
        route = _preferred
    tried, first = [], None
    while True:
        tried.append(route)
        try:
            result = attempt(route)
        except HTTPError:
            _worked(route, first)  # an answer, if not the one hoped for: the way itself works
            raise
        except Exception as error:
            following = next_route(route, error)
            first = first or error
            if following is None or following in tried:
                with _lock:
                    _preferred = DIRECT  # the next request starts over: the network may have changed
                try:
                    error.website_routes = tuple(way.describe() for way in tried)
                except AttributeError:
                    pass
                raise
            route = following
            continue
        _worked(route, first)
        return result


def _worked(route, first):
    global _preferred
    with _lock:
        _preferred = route
        new = route != DIRECT and route not in _announced
        if new:
            _announced.add(route)
    if new:
        LOG.warning("Abruf an buildschmiede.de klappt über einen Ausweichweg (%s); der erste Versuch scheiterte: "
                    "%s: %s", route.describe(), type(_cause(first)).__name__ if first else "-", _cause(first))


def ipv4_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *args, **kwargs):
    """socket.create_connection over the IPv4 addresses of the host alone."""
    host, port = address
    error = None
    for *_, sockaddr in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
        try:
            return socket.create_connection(sockaddr[:2], timeout, source_address)
        except OSError as failed:
            error = failed
    raise error or OSError(f"Keine IPv4-Adresse für {host}")


def _connection(connection_class, host, port, timeout, route):
    if route is None:
        return connection_class(host, port, timeout=timeout)
    connection = connection_class(host, port, timeout=timeout, context=website_context(route.strict))
    if route.ipv4:
        connection._create_connection = ipv4_connection
    return connection


@contextmanager
def website_response(connection_class, host, port, method, path, *, timeout, headers=None, body=None,
                     secure=True):
    """The response to one request, over the way that works (through_routes); the connection closes after the
    block. `connection_class` is the caller's HTTPSConnection (or HTTPConnection with secure=False, then without
    other ways), so tests can replace it there."""

    def attempt(route):
        connection = _connection(connection_class, host, port, timeout, route)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            return connection, connection.getresponse()
        except BaseException:
            connection.close()
            raise

    connection, response = through_routes(host if secure else None, attempt)
    with closing(connection):
        yield response


class _IPv4HTTPSConnection(HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = ipv4_connection


class _WebsiteHTTPSHandler(HTTPSHandler):
    def __init__(self, route):
        super().__init__(context=website_context(route.strict))
        self.route = route

    def https_open(self, request):
        return self.do_open(_IPv4HTTPSConnection if self.route.ipv4 else HTTPSConnection, request,
                            context=self._context)


class WebsiteOpener:
    """Like build_opener(*handlers), with the ways of through_routes for buildschmiede.de."""

    def __init__(self, *handlers):
        self.handlers = handlers

    def open(self, request, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
        url = urlsplit(request if isinstance(request, str) else request.full_url)

        def attempt(route):
            extra = () if route is None else (_WebsiteHTTPSHandler(route),)
            return build_opener(*self.handlers, *extra).open(request, data, timeout)

        return through_routes(url.hostname if url.scheme == "https" else None, attempt)


def website_opener(*handlers):
    """An opener for urllib requests (update feed, problem reports) that reaches buildschmiede.de the same way."""
    return WebsiteOpener(*handlers)
