import http.server
import threading
import time

import pytest

import ipp
from ipp_fixtures import PRINTER_ATTRS, response_bytes


@pytest.fixture
def local_sockets():
    """Allow real sockets for the fake-printer tests (the HA test plugin blocks them)."""
    try:
        import pytest_socket
    except ImportError:
        yield
        return
    pytest_socket.enable_socket()
    yield
    pytest_socket.disable_socket(allow_unix_socket=True)


def _response(status=0x0000, printer=PRINTER_ATTRS, job=None, message=None):
    return response_bytes(status, printer, job, message)


def _with_collection(body: bytes) -> bytes:
    """Insert a media-col-database collection before the end tag."""
    def attr(tag, name, value):
        n, v = name.encode(), value
        return bytes([tag]) + len(n).to_bytes(2, "big") + n + len(v).to_bytes(2, "big") + v
    col = (attr(ipp.BEGIN_COLLECTION, "media-col-database", b"")
           + attr(ipp.MEMBER_NAME, "", b"media-size")
           + attr(ipp.BEGIN_COLLECTION, "", b"")
           + attr(ipp.MEMBER_NAME, "", b"x-dimension")
           + attr(ipp.INTEGER, "", (21000).to_bytes(4, "big"))
           + attr(ipp.END_COLLECTION, "", b"")
           + attr(ipp.MEMBER_NAME, "", b"media-source")
           + attr(ipp.KEYWORD, "", b"main")
           + attr(ipp.END_COLLECTION, "", b""))
    return body[:-1] + col + bytes([ipp.END])


def test_decode_printer_info():
    resp = ipp.decode_response(_with_collection(_response()))
    assert resp.ok
    info = ipp.PrinterInfo.from_response(resp)
    assert info.make_and_model == "Example Inkjet 1000"
    assert info.uuid == "00000000-1111-2222-3333-444444444444"
    assert info.formats == ["image/jpeg", "image/urf", "image/pwg-raster"]
    assert info.quality_supported == [3, 4, 5]
    assert info.media_default == "iso_a4_210x297mm"
    attrs = resp.group(ipp.PRINTER)
    assert attrs["printer-resolution-supported"] == [(300, 300), (600, 600)]
    assert attrs["copies-supported"] == [(1, 99)]
    assert attrs["media-col-database"] == [
        {"media-size": [{"x-dimension": [21000]}], "media-source": ["main"]}]


def test_job_request_layout():
    settings = ipp.JobSettings("image/jpeg", "iso_a4_210x297mm", 4)
    body = ipp.job_request("ipp://p/ipp/print", settings, b"DOC")
    assert body[:4] == bytes([2, 0, 0, ipp.PRINT_JOB])
    assert body.endswith(bytes([ipp.END]) + b"DOC")
    for needle in (b"print-quality", b"iso_a4_210x297mm", b"image/jpeg", b"one-sided"):
        assert needle in body

    validate = ipp.job_request("ipp://p/ipp/print", settings, b"DOC", validate_only=True)
    assert validate[3] == ipp.VALIDATE_JOB and not validate.endswith(b"DOC")


def test_refused_job_raises_with_message():
    resp = ipp.decode_response(_response(0x040A, printer=None, message="document-format not supported"))
    with pytest.raises(ipp.IppError, match="0x040a.*document-format"):
        ipp.check_job_response(resp)


def test_accepted_job_returns_id():
    resp = ipp.decode_response(_response(0x0001, printer=None, job=[(ipp.INTEGER, "job-id", 42)]))
    assert ipp.check_job_response(resp) == 42


@pytest.mark.parametrize("value,expected", [
    ("printer.local", "ipp://printer.local/ipp/print"),
    ("192.0.2.5:8631", "ipp://192.0.2.5:8631/ipp/print"),
    ("ipps://printer.local:631/ipp/print", "ipps://printer.local:631/ipp/print"),
])
def test_normalise_uri(value, expected):
    assert ipp.normalise_uri(value) == expected


def test_http_url():
    assert ipp.http_url("ipp://printer.local/ipp/print") == "http://printer.local:631/ipp/print"
    assert ipp.http_url("ipps://[fe80::1]/ipp/print") == "https://[fe80::1]:631/ipp/print"
    with pytest.raises(ValueError):
        ipp.http_url("ftp://x/")


class _Server:
    """A local HTTP server that answers IPP POSTs with a canned reply."""

    def __init__(self, status=200, body=b"", delay=0.0):
        outer = self
        self.requests: list[bytes] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers["Content-Length"])
                outer.requests.append(self.rfile.read(length))
                time.sleep(delay)
                self.send_response(status)
                self.send_header("Content-Type", "application/ipp")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.uri = f"ipp://127.0.0.1:{self.httpd.server_port}/ipp/print"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_send_sync_success_and_single_request(local_sockets):
    server = _Server(body=_response(job=[(ipp.INTEGER, "job-id", 7)], printer=None))
    try:
        settings = ipp.JobSettings("image/jpeg", "iso_a4_210x297mm")
        resp = ipp.send_sync(server.uri, ipp.job_request(server.uri, settings, b"X"), has_document=True)
        assert ipp.check_job_response(resp) == 7
        assert len(server.requests) == 1
    finally:
        server.close()


def test_send_sync_http_error(local_sockets):
    server = _Server(status=500)
    try:
        with pytest.raises(ipp.IppError, match="HTTP 500"):
            ipp.send_sync(server.uri, ipp.get_printer_attributes_request(server.uri))
    finally:
        server.close()


def test_timeout_after_document_is_may_have_printed_and_not_retried(local_sockets):
    server = _Server(body=_response(), delay=2.0)
    try:
        with pytest.raises(ipp.MayHavePrinted):
            ipp.send_sync(server.uri, b"\x02\x00\x00\x02\x00\x00\x00\x01\x03DOC",
                          timeout=0.5, has_document=True)
        time.sleep(2.0)
        assert len(server.requests) == 1
    finally:
        server.close()


def test_unreachable_printer(local_sockets):
    with pytest.raises(ipp.IppError, match="Could not reach"):
        ipp.send_sync("ipp://127.0.0.1:9/ipp/print", b"x", timeout=2)
