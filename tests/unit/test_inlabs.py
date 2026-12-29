from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from scraper import fetcher, inlabs, pdf_extractor

DAY = date(2026, 12, 28)
HEADER = "REPÚBLICA FEDERATIVA DO BRASIL • IMPRENSA NACIONAL Ano CLXIV Nº 243 Brasília - DF, segunda-feira"


@pytest.fixture
def account(monkeypatch):
    monkeypatch.setenv("INLABS_EMAIL", "test@example.com")
    monkeypatch.setenv("INLABS_PASSWORD", "test")


def _response(status=200, content=b"%PDF fake"):
    return MagicMock(status_code=status, content=content)


@pytest.fixture
def client():
    session = MagicMock()
    session.__enter__.return_value = session
    session.cookies.get.return_value = "cookie"
    with patch("scraper.inlabs.requests.Session", return_value=session):
        yield session


def _pdf(text=HEADER, pages=114):
    document = MagicMock()
    document.__len__.return_value = pages
    document.__getitem__.return_value.get_textpage.return_value.get_text_bounded.return_value = text
    return patch("scraper.inlabs.pdfium.PdfDocument", return_value=document)


def test_editions_match_the_format_already_saved(account, client):
    client.get.side_effect = [_response(), _response(404), _response()]
    with _pdf():
        editions = inlabs.fetch_editions(DAY)

    assert [e["title"] for e in editions] == ["Diário Oficial da União - Seção 1", "Diário Oficial da União - Seção 3"]
    assert editions[0] == {
        "title": "Diário Oficial da União - Seção 1", "edition": "243", "date": "28/12/2026", "pages": "114",
        "pdf_url": "https://inlabs.in.gov.br/index.php?p=2026-12-28&dl=2026_12_28_ASSINADO_do1.pdf",
    }


@pytest.mark.parametrize("header, number", [
    ("Ano LXVII Nº 242 Brasília", "242"), ("Ano CLXIV No 196-A Brasília", "196-A"), ("Ano CLXIV\nNº 9\nBrasília", "9")])
def test_edition_number(header, number):
    with _pdf(header):
        assert inlabs._describe(b"%PDF")[0] == number


def test_wrong_password_is_an_error(account, client):
    client.cookies.get.return_value = None
    with pytest.raises(RuntimeError, match="login failed"):
        inlabs.fetch_editions(DAY)
    client.get.assert_not_called()


@pytest.mark.parametrize("response", [_response(500), _response(content=b"<html>login</html>")])
def test_bad_download_is_an_error(account, client, response):
    client.get.return_value = response
    with pytest.raises(RuntimeError):
        inlabs.fetch_editions(DAY)


def test_without_account_uses_the_search_page(monkeypatch):
    monkeypatch.delenv("INLABS_EMAIL", raising=False)
    with patch.object(fetcher, "_fetch_from_search_page", return_value=["page"]) as page, \
            patch.object(inlabs, "fetch_editions") as official:
        assert fetcher.fetch_dou_today(DAY) == ["page"]
    page.assert_called_once_with(DAY, False)
    official.assert_not_called()


def test_holiday_in_inlabs_does_not_fall_back(account):
    with patch.object(fetcher, "_fetch_from_search_page") as page, patch.object(inlabs, "fetch_editions", return_value=[]):
        assert fetcher.fetch_dou_today(DAY) == []
    page.assert_not_called()


def test_inlabs_failure_falls_back(account):
    with patch.object(fetcher, "_fetch_from_search_page", return_value=["page"]), \
            patch.object(inlabs, "fetch_editions", side_effect=RuntimeError("down")):
        assert fetcher.fetch_dou_today(DAY) == ["page"]


def test_index_download_goes_through_the_account():
    url = inlabs.pdf_url(DAY, 1)
    with patch.object(inlabs, "download_pdf", return_value=b"%PDF") as download:
        assert pdf_extractor._download_pdf(url) == b"%PDF"
    download.assert_called_once_with(url)
