import logging
from datetime import date as date_type

from workers.celery_app import app

logger = logging.getLogger(__name__)


@app.task(bind=True, max_retries=3, default_retry_delay=300, time_limit=360, soft_time_limit=300)
def scrape_today(self):
    """Fetch today's DOU editions and persist to the database."""
    try:
        from scraper.fetcher import fetch_dou_today, save_editions

        editions = fetch_dou_today()
        if not editions:
            logger.info("scrape_today: no editions found (holiday or weekend)")
            return {"inserted": 0}

        inserted = save_editions(editions)
        logger.info("scrape_today: inserted %d new editions", inserted)
        return {"inserted": inserted, "total_found": len(editions)}

    except Exception as exc:
        logger.exception("scrape_today failed: %s", exc)
        raise self.retry(exc=exc)


@app.task(bind=True, max_retries=2, default_retry_delay=120, time_limit=240, soft_time_limit=180)
def scrape_date(self, pub_date_str: str):
    """Scrape DOU edition metadata for a specific date — no PDF download, no AI.

    Used by the backfill endpoint to populate the Edition table for historical
    dates without running the full summarization pipeline.
    """
    try:
        from scraper.fetcher import fetch_dou_today, save_editions

        target = date_type.fromisoformat(pub_date_str)
        editions = fetch_dou_today(since=target)
        if not editions:
            logger.info("scrape_date(%s): no editions found (holiday or weekend)", pub_date_str)
            return {"inserted": 0, "date": pub_date_str}

        inserted = save_editions(editions)
        logger.info("scrape_date(%s): inserted %d editions", pub_date_str, inserted)
        return {"inserted": inserted, "date": pub_date_str, "total_found": len(editions)}

    except Exception as exc:
        logger.exception("scrape_date(%s) failed: %s", pub_date_str, exc)
        raise self.retry(exc=exc)


@app.task(bind=True, max_retries=2, default_retry_delay=60, time_limit=180, soft_time_limit=150)
def summarize_edition(self, edition_id: int):
    """Generate and cache an AI summary for the given edition."""
    try:
        from sqlalchemy import select

        from ai.client import GeminiClient, _detect_section
        from database import get_session
        from database.models import AISummary, Edition
        from scraper.indexer import edition_text, index_edition

        with get_session() as session:
            edition = session.get(Edition, edition_id)
            if not edition:
                logger.warning("summarize_edition: edition %d not found", edition_id)
                return {"error": "edition not found"}

            already = session.scalar(
                select(AISummary).where(AISummary.edition_id == edition_id)
            )
            if already:
                logger.info("summarize_edition: cache hit for edition %d", edition_id)
                return {"cached": True}

            if not edition.text_indexed_at:
                index_edition(edition_id)
                session.refresh(edition)
            pdf_text = edition_text(edition_id, 400_000)
            pages_read = edition.text_pages or 0

            client = GeminiClient()
            section = _detect_section(edition.title)
            summary_text = client.summarize(pdf_text, section)

            summary = AISummary(
                edition=edition,
                model=client.model,
                summary=summary_text,
                pages_read=pages_read,
            )
            session.add(summary)

        logger.info("summarize_edition: done for edition %d (%d pages)", edition_id, pages_read)
        return {"edition_id": edition_id, "pages_read": pages_read}

    except Exception as exc:
        logger.exception("summarize_edition failed for edition %d: %s", edition_id, exc)
        raise self.retry(exc=exc)


@app.task(time_limit=60, soft_time_limit=45)
def check_collection():
    """Avisa no Telegram quando passa dia útil sem edição salva (coleta parada de 26/11 a 01/12/2026)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from sqlalchemy import func, select

    from database import get_session
    from database.models import Edition
    from workers.collection_health import check

    with get_session() as session:
        last = session.scalar(select(func.max(Edition.pub_date)))
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    return check(last, today)

