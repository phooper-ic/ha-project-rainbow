"""Minimal IPP/2.0 client: Get-Printer-Attributes, Validate-Job and Print-Job.

Message encoding and decoding are transport-free. ``send_sync`` (urllib) is
used by the CLI and tests; ``async_send`` (aiohttp) by Home Assistant.

This module does not import Home Assistant. For command line use without HA,
see scripts/rainbow.py in the repository root.
"""

from __future__ import annotations

import ssl
import struct
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

# Operations
PRINT_JOB = 0x0002
VALIDATE_JOB = 0x0004
GET_PRINTER_ATTRIBUTES = 0x000B

# Delimiter tags
OPERATION = 0x01
JOB = 0x02
END = 0x03
PRINTER = 0x04
UNSUPPORTED = 0x05

# Value tags
INTEGER = 0x21
BOOLEAN = 0x22
ENUM = 0x23
OCTET_STRING = 0x30
DATETIME = 0x31
RESOLUTION = 0x32
RANGE = 0x33
BEGIN_COLLECTION = 0x34
TEXT_WITH_LANGUAGE = 0x35
NAME_WITH_LANGUAGE = 0x36
END_COLLECTION = 0x37
TEXT = 0x41
NAME = 0x42
KEYWORD = 0x44
URI = 0x45
CHARSET = 0x47
LANGUAGE = 0x48
MIME = 0x49
MEMBER_NAME = 0x4A

_INT_TAGS = (INTEGER, ENUM)
_STR_TAGS = range(0x40, 0x60)

USER_AGENT = "ProjectRainbow/1.0"
DEFAULT_TIMEOUT = 40


class IppError(Exception):
    """The printer could not be reached, or refused the request."""


class MayHavePrinted(IppError):
    """The document was sent but no reply came back: do not retry."""


@dataclass
class IppResponse:
    """A decoded IPP response."""

    status: int
    request_id: int
    groups: list[tuple[int, dict[str, list[Any]]]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status < 0x0100

    def group(self, tag: int) -> dict[str, list[Any]]:
        """Attributes of the first group with ``tag`` (empty if none)."""
        for gtag, attrs in self.groups:
            if gtag == tag:
                return attrs
        return {}

    def first(self, tag: int, name: str, default: Any = None) -> Any:
        values = self.group(tag).get(name)
        return values[0] if values else default

    @property
    def status_message(self) -> str:
        return str(self.first(OPERATION, "status-message", "") or "")


# --- Encoding ----------------------------------------------------------------------


def _value_bytes(tag: int, value: Any) -> bytes:
    if tag in _INT_TAGS:
        return struct.pack(">i", int(value))
    if tag == BOOLEAN:
        return b"\x01" if value else b"\x00"
    if tag == RESOLUTION:
        x, y = value
        return struct.pack(">iib", x, y, 3)  # dots per inch
    if tag == RANGE:
        return struct.pack(">ii", *value)
    if isinstance(value, bytes):
        return value
    return str(value).encode("utf-8")


def _attribute(tag: int, name: str, value: Any) -> bytes:
    raw_name = name.encode("ascii")
    raw_value = _value_bytes(tag, value)
    return struct.pack(">BH", tag, len(raw_name)) + raw_name + struct.pack(">H", len(raw_value)) + raw_value


def encode_request(
    operation: int,
    request_id: int,
    groups: list[tuple[int, list[tuple[int, str, Any]]]],
    document: bytes = b"",
) -> bytes:
    """Build an IPP request. Values that are lists become multi-valued attributes."""
    out = bytearray(struct.pack(">BBHI", 2, 0, operation, request_id))
    for group_tag, attributes in groups:
        out.append(group_tag)
        for tag, name, value in attributes:
            values = value if isinstance(value, list) else [value]
            for i, item in enumerate(values):
                out += _attribute(tag, name if i == 0 else "", item)
    out.append(END)
    return bytes(out) + document


def _operation_attributes(printer_uri: str) -> list[tuple[int, str, Any]]:
    return [
        (CHARSET, "attributes-charset", "utf-8"),
        (LANGUAGE, "attributes-natural-language", "en"),
        (URI, "printer-uri", printer_uri),
        (NAME, "requesting-user-name", "project-rainbow"),
    ]


def get_printer_attributes_request(printer_uri: str, request_id: int = 1) -> bytes:
    ops = _operation_attributes(printer_uri) + [(KEYWORD, "requested-attributes", ["all"])]
    return encode_request(GET_PRINTER_ATTRIBUTES, request_id, [(OPERATION, ops)])


@dataclass(frozen=True)
class JobSettings:
    """What a poster job asks the printer for."""

    document_format: str
    media: str
    print_quality: int = 4  # 3 draft, 4 normal, 5 high
    job_name: str = "Monday Motivation"
    color_mode: str = "color"  # "monochrome" makes most inkjets use black ink only


def job_request(printer_uri: str, settings: JobSettings, document: bytes = b"",
                validate_only: bool = False, request_id: int = 1) -> bytes:
    """Print-Job (with the document) or Validate-Job (without)."""
    ops = _operation_attributes(printer_uri) + [
        (NAME, "job-name", settings.job_name),
        (BOOLEAN, "ipp-attribute-fidelity", False),
        (MIME, "document-format", settings.document_format),
    ]
    job = [
        (INTEGER, "copies", 1),
        (KEYWORD, "media", settings.media),
        (ENUM, "print-quality", settings.print_quality),
        (KEYWORD, "print-color-mode", settings.color_mode),
        (KEYWORD, "sides", "one-sided"),
        (KEYWORD, "print-scaling", "fit"),
    ]
    op = VALIDATE_JOB if validate_only else PRINT_JOB
    return encode_request(op, request_id, [(OPERATION, ops), (JOB, job)],
                          b"" if validate_only else document)


# --- Decoding ----------------------------------------------------------------------


def _decode_value(tag: int, raw: bytes) -> Any:
    if tag in _INT_TAGS and len(raw) == 4:
        return struct.unpack(">i", raw)[0]
    if tag == BOOLEAN and raw:
        return bool(raw[0])
    if tag == RESOLUTION and len(raw) == 9:
        return struct.unpack(">ii", raw[:8])
    if tag == RANGE and len(raw) == 8:
        return struct.unpack(">ii", raw)
    if tag in (TEXT_WITH_LANGUAGE, NAME_WITH_LANGUAGE) and len(raw) >= 4:
        lang_len = struct.unpack(">H", raw[:2])[0]
        text_len = struct.unpack(">H", raw[2 + lang_len : 4 + lang_len])[0]
        return raw[4 + lang_len : 4 + lang_len + text_len].decode("utf-8", "replace")
    if tag in _STR_TAGS:
        return raw.decode("utf-8", "replace")
    return raw


class _Reader:
    def __init__(self, data: bytes, pos: int) -> None:
        self.data = data
        self.pos = pos

    def byte(self) -> int:
        if self.pos >= len(self.data):
            raise IppError("Truncated IPP response")
        value = self.data[self.pos]
        self.pos += 1
        return value

    def chunk(self) -> bytes:
        if self.pos + 2 > len(self.data):
            raise IppError("Truncated IPP response")
        size = struct.unpack(">H", self.data[self.pos : self.pos + 2])[0]
        self.pos += 2
        value = self.data[self.pos : self.pos + size]
        if len(value) != size:
            raise IppError("Truncated IPP response")
        self.pos += size
        return value

    def peek(self) -> int:
        return self.data[self.pos] if self.pos < len(self.data) else END


def _read_collection(r: _Reader) -> dict[str, list[Any]]:
    result: dict[str, list[Any]] = {}
    member: str | None = None
    while True:
        tag = r.byte()
        r.chunk()  # name is always empty inside a collection
        raw = r.chunk()
        if tag == END_COLLECTION:
            return result
        if tag == MEMBER_NAME:
            member = raw.decode("utf-8", "replace")
            continue
        value = _read_collection(r) if tag == BEGIN_COLLECTION else _decode_value(tag, raw)
        if member is not None:
            result.setdefault(member, []).append(value)


def decode_response(data: bytes) -> IppResponse:
    """Decode an IPP response body."""
    if len(data) < 9:
        raise IppError("Not an IPP response")
    _major, _minor, status, request_id = struct.unpack(">BBHI", data[:8])
    resp = IppResponse(status=status, request_id=request_id)
    r = _Reader(data, 8)
    current: dict[str, list[Any]] | None = None
    last_name = ""
    while True:
        tag = r.byte()
        if tag == END:
            break
        if tag < 0x10:  # start of a new attribute group
            current = {}
            resp.groups.append((tag, current))
            continue
        name = r.chunk().decode("utf-8", "replace")
        raw = r.chunk()
        value = _read_collection(r) if tag == BEGIN_COLLECTION else _decode_value(tag, raw)
        if name:
            last_name = name
        if current is None:
            raise IppError("Attribute outside a group")
        current.setdefault(last_name, []).append(value)
    return resp


# --- Printer description -----------------------------------------------------------


@dataclass(frozen=True)
class PrinterInfo:
    """The printer attributes Project Rainbow cares about."""

    make_and_model: str
    uuid: str | None
    formats: list[str]
    media_default: str | None
    media_supported: list[str]
    quality_supported: list[int]
    color_supported: bool
    state: int | None
    state_reasons: list[str]

    @classmethod
    def from_response(cls, resp: IppResponse) -> PrinterInfo:
        attrs = resp.group(PRINTER)

        def first(name: str, default: Any = None) -> Any:
            values = attrs.get(name)
            return values[0] if values else default

        uuid = first("printer-uuid")
        if isinstance(uuid, str) and uuid.startswith("urn:uuid:"):
            uuid = uuid[len("urn:uuid:") :]
        return cls(
            make_and_model=str(first("printer-make-and-model", "") or first("printer-name", "Printer")),
            uuid=str(uuid).lower() if uuid else None,
            formats=[str(v) for v in attrs.get("document-format-supported", [])],
            media_default=first("media-default"),
            media_supported=[str(v) for v in attrs.get("media-supported", [])],
            quality_supported=[int(v) for v in attrs.get("print-quality-supported", [])],
            color_supported=bool(first("color-supported", True)),
            state=first("printer-state"),
            state_reasons=[str(v) for v in attrs.get("printer-state-reasons", [])],
        )


# --- Transport ---------------------------------------------------------------------


def http_url(printer_uri: str) -> str:
    """ipp://host/path -> http://host:631/path (ipps -> https)."""
    parts = urlsplit(printer_uri)
    scheme = {"ipp": "http", "ipps": "https", "http": "http", "https": "https"}.get(parts.scheme)
    if scheme is None or not parts.hostname:
        raise ValueError(f"Not an IPP URI: {printer_uri}")
    host = parts.hostname
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    port = parts.port or 631
    return urlunsplit((scheme, f"{host}:{port}", parts.path or "/ipp/print", parts.query, ""))


def normalise_uri(value: str) -> str:
    """Accept a bare host, host:port or full URI; return an ipp(s):// URI."""
    value = value.strip()
    if "://" not in value:
        value = f"ipp://{value}"
    parts = urlsplit(value)
    if parts.scheme not in ("ipp", "ipps") or not parts.hostname:
        raise ValueError(f"Not an IPP URI: {value}")
    path = parts.path if parts.path not in ("", "/") else "/ipp/print"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _ssl_context() -> ssl.SSLContext:
    # Printers use self-signed certificates on the local network.
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def send_sync(printer_uri: str, body: bytes, timeout: float = DEFAULT_TIMEOUT,
              has_document: bool = False) -> IppResponse:
    """Send one request with urllib. Never retries."""
    import socket
    import urllib.error
    import urllib.request

    url = http_url(printer_uri)
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/ipp", "User-Agent": USER_AGENT})
    ctx = _ssl_context() if url.startswith("https") else None
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read()
    except urllib.error.HTTPError as err:
        raise IppError(f"Printer returned HTTP {err.code} {err.reason}") from err
    except (TimeoutError, socket.timeout) as err:
        if has_document:
            raise MayHavePrinted("No reply from the printer after sending the job; it may have printed") from err
        raise IppError("Timed out waiting for the printer") from err
    except (urllib.error.URLError, OSError) as err:
        reason = getattr(err, "reason", err)
        raise IppError(f"Could not reach the printer: {reason}") from err
    return decode_response(data)


async def async_send(session: Any, printer_uri: str, body: bytes, timeout: float = DEFAULT_TIMEOUT,
                     has_document: bool = False) -> IppResponse:
    """Send one request with an aiohttp session. Never retries."""
    import asyncio

    import aiohttp

    url = http_url(printer_uri)
    try:
        async with session.post(
            url, data=body,
            headers={"Content-Type": "application/ipp", "User-Agent": USER_AGENT},
            timeout=aiohttp.ClientTimeout(total=timeout),
            ssl=False if url.startswith("https") else None,
        ) as resp:
            if resp.status != 200:
                raise IppError(f"Printer returned HTTP {resp.status} {resp.reason}")
            data = await resp.read()
    except asyncio.TimeoutError as err:
        if has_document:
            raise MayHavePrinted("No reply from the printer after sending the job; it may have printed") from err
        raise IppError("Timed out waiting for the printer") from err
    except aiohttp.ClientError as err:
        raise IppError(f"Could not reach the printer: {err}") from err
    return decode_response(data)


def check_job_response(resp: IppResponse) -> int | None:
    """Raise IppError unless the job was accepted; return the job id if any."""
    if not resp.ok:
        detail = f": {resp.status_message}" if resp.status_message else ""
        raise IppError(f"Printer refused the job (IPP status 0x{resp.status:04x}){detail}")
    return resp.first(JOB, "job-id")
