"""Who may use the server: this computer always; other devices only when BIND opens the network, and then
with ACCESS_TOKEN when one is set. Every request must also name this server in its Host header, which stops
DNS rebinding (a web page that points its own domain at 127.0.0.1 to read the answers)."""
import hmac, ipaddress, os, socket, urllib.parse

BIND = os.environ.get("BIND", "127.0.0.1")              # 0.0.0.0 = other devices on your network too
ACCESS_TOKEN = os.environ.get("ACCESS_TOKEN", "")       # other devices must send it (login page / X-Token header)
ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = int(os.environ.get("MAX_BODY_BYTES", str(1_000_000)))
# Behind a proxy that forwards from localhost (GitHub Codespaces, a tunnel, nginx): nobody is "this computer",
# and the address people typed comes in X-Forwarded-Host. Requests with forwarding headers are never local anyway.
BEHIND_PROXY = os.environ.get("BEHIND_PROXY") == "1"
# Inside GitHub Codespaces (CODESPACE_NAME is set there): always behind its proxy, and its own public address
# is this server, whatever .env says.
_CS = os.environ.get("CODESPACE_NAME")
if _CS:
    BEHIND_PROXY = True
    ALLOWED_HOSTS.add(f"{_CS}-8080.{os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN', 'app.github.dev')}".lower())
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Real-Ip", "Forwarded", "Cf-Connecting-Ip", "True-Client-Ip")
COOKIE = "edge_token"
LOCAL_IPS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
_names = set()


def is_local(ip, headers=None):
    """This computer itself: a loopback address that did not come through a proxy."""
    if BEHIND_PROXY or ip not in LOCAL_IPS:
        return False
    return not (headers and any(headers.get(h) for h in PROXY_HEADERS))


def client_ip(ip, headers):
    """Who is asking, for slowing down password guessing: behind a proxy, the address the proxy itself saw (the last one:
    the ones before it can be made up by the visitor)."""
    if BEHIND_PROXY and headers.get("X-Forwarded-For"):
        return headers.get("X-Forwarded-For").split(",")[-1].strip()[:60]
    return ip


def request_host(headers):
    """The address the visitor opened: behind a proxy its X-Forwarded-Host, else the Host header."""
    if BEHIND_PROXY and headers.get("X-Forwarded-Host"):
        return headers.get("X-Forwarded-Host").split(",")[0].strip()
    return headers.get("Host")


def https(headers):
    return BEHIND_PROXY and (headers.get("X-Forwarded-Proto") or "").split(",")[0].strip() == "https"


def own_names(refresh=False):
    """Names and addresses this computer answers to (looked up again when one is missing: the IP may change)."""
    global _names
    if _names and not refresh:
        return _names
    names = {"localhost", "127.0.0.1", "::1"}
    try:
        hn = socket.gethostname().lower()
        names |= {hn, hn + ".local"}
        names |= {i[4][0] for i in socket.getaddrinfo(hn, None)}
    except OSError:
        pass
    try:  # the address other devices use: the one the default route leaves from (no packet is sent)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            names.add(s.getsockname()[0])
    except OSError:
        pass
    _names = names
    return names


def host_name(host):
    """'192.168.1.5:8080' / '[::1]:8080' / 'Localhost' → '192.168.1.5' / '::1' / 'localhost'."""
    if not host:
        return ""
    return (urllib.parse.urlsplit("//" + host.strip()).hostname or "").lower()


def host_ok(host):
    """Is the Host header this server? localhost, any IP address (DNS rebinding needs a domain name the attacker
    owns, so a plain IP is always safe: also behind Docker or when the Wi-Fi gives a new address), this computer's
    own name, or a name in ALLOWED_HOSTS (Tailscale, a local DNS name). '*' turns the check off."""
    if "*" in ALLOWED_HOSTS:
        return True
    name = host_name(host)
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    if any(h.startswith(".") and name.endswith(h) for h in ALLOWED_HOSTS):  # ".example.org": any name under it
        return True
    return name in ALLOWED_HOSTS or name in own_names() or name in own_names(refresh=True)


def _site(netloc, scheme):
    """'host:443' / 'host' / '[::1]:8080' with its scheme -> ('host', port), the default port filled in."""
    try:
        u = urllib.parse.urlsplit("//" + (netloc or "").strip())
        port = u.port
    except ValueError:
        return None
    if not u.hostname:
        return None
    return u.hostname.lower(), port or (443 if scheme == "https" else 80)


def same_site(headers):
    """Only the chat page itself may post: the browser's Origin must be the address the page was opened at.
    Blocks other websites open in your browser. No Origin = not a browser (curl, scripts, ESP32).
    Behind a proxy the forwarded host may carry its port (':443') or be missing: the Origin then also counts
    when its name is one of this server's own ALLOWED_HOSTS."""
    origin = headers.get("Origin")
    if origin is None:
        return True
    if "application/json" not in (headers.get("Content-Type") or ""):
        return False
    o = urllib.parse.urlsplit(origin)
    if o.scheme not in ("http", "https"):
        return False
    want = _site(o.netloc, o.scheme)
    if not want:
        return False
    host = request_host(headers) or ""
    scheme = "https" if https(headers) else "http"
    if host_ok(host) and _site(host, scheme) == want:
        return True
    if not BEHIND_PROXY or (headers.get("Sec-Fetch-Site") or "same-origin") != "same-origin":
        return False
    # GitHub Codespaces' proxy rewrites the page's own Origin to the forwarded port on localhost
    # (other sites' Origins pass unchanged, so they still fail here)
    if o.scheme == "http" and want in {("localhost", PORT), ("127.0.0.1", PORT)}:
        return True
    return o.scheme == "https" and want[0] in ALLOWED_HOSTS and "*" not in ALLOWED_HOSTS


def seen(headers):
    """What the origin check compared, for the refusal message (no secrets: names only)."""
    return (f"page {headers.get('Origin')}, server {request_host(headers)}, "
            f"proxy {'on' if BEHIND_PROXY else 'off'}")


def _cookie(headers, name):
    for part in (headers.get("Cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return urllib.parse.unquote(v)
    return ""


def token_ok(given):
    return bool(ACCESS_TOKEN) and bool(given) and hmac.compare_digest(given.encode(), ACCESS_TOKEN.encode())


def authorized(ip, headers):
    """This computer: always. Others: when no ACCESS_TOKEN is set, or they send it."""
    if is_local(ip, headers) or not ACCESS_TOKEN:
        return True
    auth = headers.get("Authorization") or ""
    given = headers.get("X-Token") or (auth[7:] if auth.lower().startswith("bearer ") else "") or _cookie(headers, COOKIE)
    return token_ok(given)


def body_length(headers, limit=None):
    """Content-Length as a number, or None when it is missing-bad / too big (then: 413)."""
    try:
        n = int(headers.get("Content-Length") or 0)
    except ValueError:
        return None
    return n if 0 <= n <= (limit or MAX_BODY) else None


def public_bind():
    try:
        return not ipaddress.ip_address(BIND).is_loopback
    except ValueError:
        return BIND not in ("localhost",)


LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AI Edge Lab: sign in</title>
<style>body{font:16px system-ui,sans-serif;max-width:360px;margin:12vh auto;padding:0 16px;color:#222}
input,button{font:inherit;width:100%;padding:10px;margin:6px 0;box-sizing:border-box}p{color:#666}</style></head>
<body><h1>AI Edge Lab</h1><p>This device needs the access token (ACCESS_TOKEN in the server's .env).</p>
<form method="post" action="/login"><input type="password" name="token" autocomplete="current-password"
placeholder="Access token" autofocus required><button>Open the chat</button></form>{msg}</body></html>"""
