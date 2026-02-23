#!/usr/bin/env python3
"""Download official LEGO instruction PDFs for one or more set numbers.

Examples:
  python lego_instructions_downloader.py 11019 40528
  python lego_instructions_downloader.py --sets 11019,40528 --output ./instructions
  python lego_instructions_downloader.py --set-file sets.txt
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Iterable

USER_AGENT = "Mozilla/5.0 (compatible; LegoInstructionsDownloader/1.0)"


class LinkExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.links.append(value)


def clean_set_number(raw: str) -> str | None:
    digits = re.sub(r"[^0-9]", "", raw.strip())
    return digits or None


def parse_set_file(path: pathlib.Path) -> list[str]:
    items: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in re.split(r"[,\s]+", line) if p.strip()]
        items.extend(parts)
    return items


def normalize_set_numbers(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = clean_set_number(value)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def fetch_html(url: str, timeout: int) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def extract_pdf_links(html: str, locale: str) -> list[str]:
    parser = LinkExtractor()
    parser.feed(html)

    pdf_links: list[str] = []
    seen: set[str] = set()
    for href in parser.links:
        absolute = urllib.parse.urljoin(f"https://www.lego.com/{locale}/", href)
        lowered = absolute.lower()
        if not lowered.endswith(".pdf"):
            continue
        if "lego.com" not in lowered:
            continue
        if "cdn/product-assets" not in lowered and "product.bi." not in lowered:
            continue
        if absolute not in seen:
            seen.add(absolute)
            pdf_links.append(absolute)

    return pdf_links


def download_file(url: str, destination: pathlib.Path, timeout: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response, destination.open("wb") as out_file:
        while True:
            chunk = response.read(1024 * 128)
            if not chunk:
                break
            out_file.write(chunk)


def download_for_set(set_number: str, locale: str, output_dir: pathlib.Path, timeout: int) -> tuple[int, int]:
    page_url = f"https://www.lego.com/{locale}/service/building-instructions/{set_number}"
    try:
        html = fetch_html(page_url, timeout=timeout)
    except urllib.error.URLError as exc:
        print(f"[{set_number}] failed to open instructions page: {exc}")
        return 0, 1

    pdf_links = extract_pdf_links(html, locale=locale)
    if not pdf_links:
        print(f"[{set_number}] no downloadable PDF links found")
        return 0, 1

    output_dir.mkdir(parents=True, exist_ok=True)
    success = 0
    failures = 0

    for index, pdf_url in enumerate(pdf_links, start=1):
        pdf_name = pathlib.PurePosixPath(urllib.parse.urlparse(pdf_url).path).name
        destination = output_dir / f"{set_number}_{index:02d}_{pdf_name}"
        try:
            download_file(pdf_url, destination, timeout=timeout)
            success += 1
            print(f"[{set_number}] downloaded {destination.name}")
        except urllib.error.URLError as exc:
            failures += 1
            print(f"[{set_number}] failed to download {pdf_url}: {exc}")

    return success, failures


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Download LEGO set instruction PDFs by set number")
    parser.add_argument("set_numbers", nargs="*", help="Set numbers (e.g. 11019 40528)")
    parser.add_argument("--sets", help="Comma-separated set numbers")
    parser.add_argument("--set-file", type=pathlib.Path, help="Text file with set numbers")
    parser.add_argument("--output", type=pathlib.Path, default=pathlib.Path("lego_instructions"), help="Output directory")
    parser.add_argument("--locale", default="en-us", help="LEGO locale (default: en-us)")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds")
    return parser


def collect_requested_sets(args: argparse.Namespace) -> list[str]:
    raw_values: list[str] = []
    raw_values.extend(args.set_numbers)

    if args.sets:
        raw_values.extend([part.strip() for part in args.sets.split(",") if part.strip()])

    if args.set_file:
        if not args.set_file.exists():
            raise FileNotFoundError(f"Set file not found: {args.set_file}")
        raw_values.extend(parse_set_file(args.set_file))

    return normalize_set_numbers(raw_values)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        set_numbers = collect_requested_sets(args)
    except FileNotFoundError as exc:
        print(exc)
        return 2

    if not set_numbers:
        parser.print_help()
        return 2

    print(f"Processing {len(set_numbers)} set(s) into {args.output.resolve()}")

    total_ok = 0
    total_fail = 0
    for set_number in set_numbers:
        ok, fail = download_for_set(set_number, args.locale, args.output, args.timeout)
        total_ok += ok
        total_fail += fail

    print(f"Done. Downloaded {total_ok} file(s), {total_fail} failure(s).")
    return 0 if total_ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
