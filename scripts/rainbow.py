#!/usr/bin/env python3
"""Project Rainbow without Home Assistant: preview posters and talk to a printer.

    python scripts/rainbow.py render --out poster.jpg [--date 2026-11-30] [--page letter] [--stats]
    python scripts/rainbow.py render --out test.jpg --type test_page      # or purge_all, purge_cyan, ...
    python scripts/rainbow.py attrs  ipp://printer.local/ipp/print
    python scripts/rainbow.py check  ipp://printer.local/ipp/print poster.jpg   # Validate-Job, no paper
    python scripts/rainbow.py print  ipp://printer.local/ipp/print poster.jpg   # prints one page

Needs Pillow (pip install pillow). The output format follows the file
extension: .jpg, .pwg (PWG raster) or .pdf.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

# Appended, not prepended: the package also holds HA platform files named
# time.py and select.py, which must not shadow the standard library.
sys.path.append(str(Path(__file__).resolve().parents[1] / "custom_components" / "project_rainbow"))

import encoders  # noqa: E402
import ipp  # noqa: E402
import pages  # noqa: E402
import poster  # noqa: E402

FORMATS = {".jpg": encoders.JPEG, ".jpeg": encoders.JPEG, ".pwg": encoders.PWG_RASTER,
           ".pdf": encoders.PDF}


def _format(path: Path) -> str:
    try:
        return FORMATS[path.suffix.lower()]
    except KeyError:
        sys.exit(f"Unknown file type {path.suffix}: use .jpg, .pwg or .pdf")


def cmd_render(args: argparse.Namespace) -> None:
    page = poster.PAGES[args.page]
    out = Path(args.out)
    details = [f"Format: {_format(out)}   Quality: {args.quality}   Media: {page.name}",
               f"Printed {datetime.now():%Y-%m-%d %H:%M}"]
    rendered = pages.render_page(args.type, args.date, page, args.dpi, name=args.name,
                                 message=args.message, include_generated=args.generated,
                                 details=details)
    out.write_bytes(encoders.encode(rendered.image, _format(out), args.dpi, page.name, args.quality))
    print(f"{out}: {rendered.description}")
    if rendered.monochrome:
        print("  print this one with --mono so the printer uses black ink only")
    if args.stats:
        stats = poster.coverage_stats(rendered.image)
        print("approx. ink coverage: " + "  ".join(f"{k} {v:.1%}" for k, v in stats.items()))


def cmd_attrs(args: argparse.Namespace) -> None:
    uri = ipp.normalise_uri(args.uri)
    info = ipp.PrinterInfo.from_response(ipp.send_sync(uri, ipp.get_printer_attributes_request(uri)))
    for key, value in info.__dict__.items():
        print(f"{key}: {value}")
    print(f"format Project Rainbow would use: {encoders.choose_format(info.formats)}")


def cmd_job(args: argparse.Namespace) -> None:
    uri = ipp.normalise_uri(args.uri)
    path = Path(args.file)
    settings = ipp.JobSettings(_format(path), args.media, args.quality,
                               color_mode="monochrome" if args.mono else "color")
    try:
        if args.command == "check":
            resp = ipp.send_sync(uri, ipp.job_request(uri, settings, validate_only=True))
            ipp.check_job_response(resp)
            print(f"Validate-Job OK (status 0x{resp.status:04x})")
        else:
            resp = ipp.send_sync(uri, ipp.job_request(uri, settings, path.read_bytes()),
                                 has_document=True)
            print(f"Print-Job accepted, job id {ipp.check_job_response(resp)}")
    except ipp.IppError as err:
        sys.exit(f"Failed: {err}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("render", help="render a poster to a file")
    render.add_argument("--out", required=True)
    render.add_argument("--date", type=date.fromisoformat, default=date.today())
    render.add_argument("--type", choices=pages.PAGE_TYPES, default=pages.POSTER, help="page type")
    render.add_argument("--page", choices=sorted(poster.PAGES), default="a4", help="paper size")
    render.add_argument("--generated", action="store_true",
                        help="alternate curated messages with generated ones")
    render.add_argument("--name", help="household name for the greeting")
    render.add_argument("--message", help="override the week's message")
    render.add_argument("--dpi", type=int, default=300)
    render.add_argument("--quality", type=int, choices=(3, 4, 5), default=4)
    render.add_argument("--stats", action="store_true", help="show approximate ink coverage")
    render.set_defaults(func=cmd_render)

    attrs = sub.add_parser("attrs", help="show what the printer supports")
    attrs.add_argument("uri")
    attrs.set_defaults(func=cmd_attrs)

    for name, help_text in (("check", "Validate-Job only (no paper)"), ("print", "print one page")):
        job = sub.add_parser(name, help=help_text)
        job.add_argument("uri")
        job.add_argument("file")
        job.add_argument("--media", default="iso_a4_210x297mm")
        job.add_argument("--quality", type=int, choices=(3, 4, 5), default=4)
        job.add_argument("--mono", action="store_true", help="monochrome (black ink only)")
        job.set_defaults(func=cmd_job)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
