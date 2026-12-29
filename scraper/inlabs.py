"""DOU editions from INLABS, the Imprensa Nacional service for automated downloads (free account).

Request format taken from the official example: github.com/Imprensa-Nacional/inlabs, public/python.
INLABS keeps the last four months.
"""
import logging
import os
import re
from datetime import date
from urllib.parse import urlparse

import pypdfium2 as pdfium
from curl_cffi import requests

logger = logging.getLogger(__name__)

HOST = "inlabs.in.gov.br"
LOGIN_URL = f"https://{HOST}/logar.php"
SESSION_COOKIE = "inlabs_session_cookie"
SECTIONS = (1, 2, 3)
_TIMEOUT = 180
_EDITION_NUMBER = re.compile(r"\bAno\s+[IVXLCDM]+\s+N[ºo°]\s*(\d+(?:-[A-Z])?)")


def enabled() -> bool:
    return bool(os.environ.get("INLABS_EMAIL") and os.environ.get("INLABS_PASSWORD"))


def is_inlabs_url(url: str) -> bool:
    return urlparse(url).hostname == HOST


def pdf_url(day: date, section: int) -> str:
    return f"https://{HOST}/index.php?p={day:%Y-%m-%d}&dl={day:%Y_%m_%d}_ASSINADO_do{section}.pdf"


def _login(client) -> None:
    client.post(
        LOGIN_URL,
        data={"email": os.environ["INLABS_EMAIL"], "password": os.environ["INLABS_PASSWORD"]},
    )
    if not client.cookies.get(SESSION_COOKIE):
        raise RuntimeError("INLABS login failed: check INLABS_EMAIL and INLABS_PASSWORD")


def _get_pdf(client, url: str) -> bytes | None:
    """PDF bytes, or None when the section was not published that day."""
    response = client.get(url, headers={"origem": "736372697074"})
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise RuntimeError(f"INLABS download failed. HTTP {response.status_code}")
    if not response.content.startswith(b"%PDF"):
        raise RuntimeError("INLABS returned something that is not a PDF")
    return response.content


def download_pdf(url: str) -> bytes:
    with requests.Session(timeout=_TIMEOUT) as client:
        _login(client)
        content = _get_pdf(client, url)
    if content is None:
        raise RuntimeError("INLABS has no file at this address")
    return content


def _describe(content: bytes) -> tuple[str, int]:
    """(edition number, page count), read from the PDF itself."""
    document = pdfium.PdfDocument(content)
    try:
        page = document[0]
        textpage = page.get_textpage()
        try:
            header = " ".join(textpage.get_text_bounded().split())
        finally:
            textpage.close()
            page.close()
        found = _EDITION_NUMBER.search(header)
        if not found:
            raise RuntimeError("Edition number not found on the first page")
        return found.group(1), len(document)
    finally:
        document.close()


def fetch_editions(day: date) -> list[dict]:
    """Same format as the search page collector, with the same titles, so an edition saved by one
    is recognised by the other. The PDF of each section already includes its extra editions."""
    editions = []
    with requests.Session(timeout=_TIMEOUT) as client:
        _login(client)
        for section in SECTIONS:
            url = pdf_url(day, section)
            content = _get_pdf(client, url)
            if content is None:
                continue
            number, pages = _describe(content)
            editions.append({
                "title": f"Diário Oficial da União - Seção {section}",
                "edition": number,
                "date": f"{day:%d/%m/%Y}",
                "pages": str(pages),
                "pdf_url": url,
            })
    logger.info("INLABS: %d editions for %s", len(editions), day.isoformat())
    return editions
