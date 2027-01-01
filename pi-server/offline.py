"""OFFLINE=1 in .env: this program cannot reach anything outside your own network, whatever a page, a setting or a bug asks for.

Every connection and every name lookup Python makes goes through here first. Let through: this computer, and the two addresses you wrote in
.env yourself when they are inside your network (OLLAMA_URL, SEARXNG_URL). People who open the page from a phone are not affected: they come
in, nothing goes out. It cannot be taken back while the server runs."""
import ipaddress, os, socket, sys, urllib.parse

ON = os.environ.get("OFFLINE") == "1"


class Blocked(OSError):
    pass


def _allowed():
    own = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "::", "", socket.gethostname().lower()}
    return own | {(urllib.parse.urlsplit(os.environ.get(k) or "").hostname or "").lower() for k in ("OLLAMA_URL", "SEARXNG_URL")}


def _inside(host):
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip in ipaddress.ip_network("192.0.2.0/24") if ip.version == 4 else ip.is_loopback  # 192.0.2.1: access.py asks for its own address, nothing is sent


def lock():
    """Called once, when the server starts."""
    own = _allowed()
    good = set()  # the addresses behind the allowed names

    def watch(event, args):
        if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            host = args[0].decode("ascii", "replace") if isinstance(args[0], bytes) else str(args[0] or "")
            if host.lower() not in own and not _inside(host):
                raise Blocked("OFFLINE=1: no connection to " + host)
        elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
            host = str(args[1][0]).lower()
            if host not in own | good and not _inside(host):
                raise Blocked("OFFLINE=1: no connection to " + host)
    for name in own - {"", "0.0.0.0", "::"}:
        try:
            found = {i[4][0] for i in socket.getaddrinfo(name, None)}
        except OSError:
            continue
        good |= {ip for ip in found if ipaddress.ip_address(ip.split("%")[0]).is_private}
    sys.addaudithook(watch)
