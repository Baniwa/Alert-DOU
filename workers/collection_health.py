"""Alarme de coleta parada: a coleta falhou de 26/11 a 01/12/2026 e ninguém soube por 5 dias.

Uma vez por dia útil, depois do horário da coleta, confere a data da última edição salva. Se um ou mais dias
úteis passaram sem edição, avisa no Telegram. Feriado nacional gera um aviso falso naquele dia; preferimos
o aviso falso ao silêncio.
"""
import json
import logging
import os
import urllib.request
from datetime import date, timedelta

logger = logging.getLogger(__name__)


def business_days_without_edition(last_pub_date: date | None, today: date) -> int:
    """Dias úteis (seg a sex) depois da última edição, contando hoje."""
    if last_pub_date is None:
        return 1
    missing = 0
    day = last_pub_date + timedelta(days=1)
    while day <= today:
        if day.weekday() < 5:
            missing += 1
        day += timedelta(days=1)
    return missing


def alert_text(last_pub_date: date | None, missing: int) -> str:
    last = last_pub_date.strftime("%d/%m/%Y") if last_pub_date else "nenhuma"
    plural = "dia útil" if missing == 1 else "dias úteis"
    return (f"Alert DOU: coleta parada. {missing} {plural} sem edição salva. "
            f"Última edição no banco: {last}. Conferir o log do worker (alertdou-celery-1).")


def send_telegram(text: str) -> bool:
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.warning("collection_health: TELEGRAM_TOKEN/TELEGRAM_CHAT_ID ausentes; alarme só no log: %s", text)
        return False
    body = json.dumps({"chat_id": chat_id, "text": text}).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status == 200
    except Exception as exc:  # o alarme não pode derrubar o worker
        logger.error("collection_health: envio ao Telegram falhou: %s", type(exc).__name__)
        return False


def check(last_pub_date: date | None, today: date, send=send_telegram) -> dict:
    missing = business_days_without_edition(last_pub_date, today)
    if missing == 0:
        return {"missing": 0, "alerted": False}
    text = alert_text(last_pub_date, missing)
    logger.warning(text)
    return {"missing": missing, "alerted": send(text)}
