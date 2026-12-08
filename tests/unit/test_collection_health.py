from datetime import date

from workers import collection_health as ch


def test_edicao_de_hoje_nao_alarma():
    sent = []
    result = ch.check(date(2026, 12, 7), date(2026, 12, 7), send=sent.append)
    assert result == {"missing": 0, "alerted": False}
    assert sent == []


def test_segunda_com_ultima_na_sexta_conta_so_a_segunda():
    assert ch.business_days_without_edition(date(2026, 12, 4), date(2026, 12, 7)) == 1


def test_caso_real_26_11_a_01_12():
    # última edição em 25/11 (quarta); em 01/12 (terça) faltam 26, 27 e 30/11 e 01/12 (28/11 é sábado)
    assert ch.business_days_without_edition(date(2026, 11, 25), date(2026, 12, 1)) == 4


def test_banco_vazio_alarma():
    assert ch.business_days_without_edition(None, date(2026, 12, 7)) == 1


def test_alarme_envia_texto_com_a_ultima_data():
    sent = []
    result = ch.check(date(2026, 11, 25), date(2026, 12, 1), send=lambda t: sent.append(t) or True)
    assert result == {"missing": 4, "alerted": True}
    assert "4 dias úteis" in sent[0] and "25/11/2026" in sent[0]


def test_sem_token_nao_quebra(monkeypatch):
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert ch.send_telegram("teste") is False
