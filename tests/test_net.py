"""Downloads from other people's sites only go to the public internet (net.py; owner, 2027-01-02)."""
import http.server
import socket
import threading
import urllib.error
import urllib.request

import pytest

from agenda import net, venues


@pytest.fixture
def inside():
    """A server of this machine, like the router's page or the one for Instagram."""
    asked = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            if self.path.startswith("/to?"):
                self.send_response(302)
                self.send_header("Location", self.path[4:])
            else:
                self.send_response(200)
            self.end_headers()
            self.wfile.write(b"secret")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port, asked
    srv.shutdown()


@pytest.mark.parametrize("ip,ok", [("93.184.215.14", True), ("2606:4700::1111", True), ("127.0.0.1", False), ("10.0.0.3", False), ("192.168.1.1", False),
                                   ("172.16.0.1", False), ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("::1", False),
                                   ("fe80::1%en0", False), ("fd00::1", False), ("::ffff:127.0.0.1", False), ("224.0.0.1", False)])
def test_public_addresses(ip, ok):
    assert net.public(ip) is ok


def test_this_machine_isnt_read(inside):
    port, asked = inside
    for host in ("127.0.0.1", "localhost", "2130706433"):
        with pytest.raises(urllib.error.URLError):
            net.urlopen(f"http://{host}:{port}/", timeout=5)
    assert asked == []


def test_nor_through_a_redirect(inside, monkeypatch):
    port, asked = inside
    real = net._connect
    # a public site (stood in for by this server) that sends us to an internal address
    monkeypatch.setattr(net, "_connect", lambda a, *k, **kw: socket.create_connection(("127.0.0.1", port)) if a[0] == "sala.es" else real(a, *k, **kw))
    assert net.urlopen("http://sala.es/", timeout=5).read() == b"secret"
    asked.clear()
    for to in (f"http://127.0.0.1:{port}/private", f"http://localhost:{port}/private", "file:///etc/hosts"):
        with pytest.raises(urllib.error.URLError):
            net.urlopen(f"http://sala.es/to?{to}", timeout=5)
    assert [p for p in asked if "to?" not in p] == []


def test_a_sitemap_cant_open_a_file(tmp_path, monkeypatch):
    f = tmp_path / "secret.xml"
    f.write_text("<url><loc>https://sala.es/evento/x</loc></url>")
    assert urllib.request.urlopen(f.as_uri()).read()  # Python's own does
    for u in (f.as_uri(), "ftp://sala.es/x", "data:text/plain,x"):
        with pytest.raises(urllib.error.URLError):
            net.urlopen(u, timeout=5)
    monkeypatch.setattr(venues, "_wait", lambda h: None)
    rp = urllib.robotparser.RobotFileParser()
    rp.parse([f"Sitemap: {f.as_uri()}"])
    monkeypatch.setattr(venues, "_robots", {"https://sala.es": rp})
    assert venues.sitemap_urls("https://sala.es/agenda") == []
