"""Synthetic IPP responses shaped like a real IPP Everywhere inkjet's (no real device data)."""

import ipp

PRINTER_UUID = "00000000-1111-2222-3333-444444444444"
MODEL = "Example Inkjet 1000"

PRINTER_ATTRS = [
    (ipp.TEXT, "printer-make-and-model", MODEL),
    (ipp.URI, "printer-uuid", f"urn:uuid:{PRINTER_UUID}"),
    (ipp.MIME, "document-format-supported", ["image/jpeg", "image/urf", "image/pwg-raster"]),
    (ipp.KEYWORD, "media-default", "iso_a4_210x297mm"),
    (ipp.KEYWORD, "media-supported", ["na_letter_8.5x11in", "iso_a4_210x297mm"]),
    (ipp.ENUM, "print-quality-supported", [3, 4, 5]),
    (ipp.BOOLEAN, "color-supported", True),
    (ipp.ENUM, "printer-state", 3),
    (ipp.KEYWORD, "printer-state-reasons", "none"),
    (ipp.RESOLUTION, "printer-resolution-supported", [(300, 300), (600, 600)]),
    (ipp.RANGE, "copies-supported", (1, 99)),
]


def response_bytes(status=0x0000, printer=None, job=None, message=None) -> bytes:
    ops = [(ipp.CHARSET, "attributes-charset", "utf-8"),
           (ipp.LANGUAGE, "attributes-natural-language", "en")]
    if message:
        ops.append((ipp.TEXT, "status-message", message))
    groups = [(ipp.OPERATION, ops)]
    if printer:
        groups.append((ipp.PRINTER, printer))
    if job:
        groups.append((ipp.JOB, job))
    return ipp.encode_request(status, 1, groups)  # same wire layout as a request


def printer_response(formats=None) -> bytes:
    attrs = list(PRINTER_ATTRS)
    if formats is not None:
        attrs = [a for a in attrs if a[1] != "document-format-supported"]
        attrs.append((ipp.MIME, "document-format-supported", formats))
    return response_bytes(printer=attrs)


def job_accepted(job_id: int = 42) -> bytes:
    return response_bytes(job=[(ipp.INTEGER, "job-id", job_id)])
