"""Relógio do sistema. Centralizado para permitir testes com tempo controlado.

Horários são armazenados em UTC (ISO 8601) e exibidos em America/Sao_Paulo (Seção 5.2).
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Seção 5.2: fuso America/Sao_Paulo para exibição e para "hoje" (data da venda não futura).
FUSO = ZoneInfo("America/Sao_Paulo")

_deslocamento = None  # usado em testes: função que devolve o "agora" simulado


def agora():
    if _deslocamento is not None:
        return _deslocamento()
    return datetime.now(timezone.utc).replace(microsecond=0)


def agora_iso():
    return agora().isoformat()


def hoje_local():
    return agora().astimezone(FUSO).date()


def de_iso(texto):
    if not texto:
        return None
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def para_local(texto):
    dt = de_iso(texto)
    return dt.astimezone(FUSO) if dt else None


def formatar_data_hora(texto):
    dt = para_local(texto)
    return dt.strftime("%d/%m/%Y %H:%M") if dt else "—"


# Usado pelos testes e pela carga de demonstração para simular a passagem do tempo (RF-25, RF-01, RNF-02).
def fixar(funcao):
    global _deslocamento
    _deslocamento = funcao


def liberar():
    fixar(None)
