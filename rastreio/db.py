"""Acesso ao banco SQLite: conexão, criação do esquema e transações."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = Path(__file__).with_name("schema.sql")


# Seção 13: banco relacional (SQLite). RNF-04: chaves estrangeiras ativadas em toda conexão.
def conectar(caminho):
    con = sqlite3.connect(str(caminho), timeout=15, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 15000")
    if str(caminho) != ":memory:":
        con.execute("PRAGMA journal_mode = WAL")
    return con


# RNF-04: o esquema (schema.sql) aplica UNIQUE, FOREIGN KEY, CHECK e gatilhos no próprio banco.
def criar_esquema(con):
    con.executescript(ESQUEMA.read_text(encoding="utf-8"))


@contextmanager
# RNF-03: reserva, pagamento e emissão são transacionais (tudo ou nada). RF-23: concorrência.
def transacao(con):
    """Transação com bloqueio de escrita imediato (RNF-03): tudo ou nada.

    BEGIN IMMEDIATE serializa as escritas concorrentes, o que garante que duas reservas
    simultâneas do mesmo lote não tenham sucesso ao mesmo tempo (RF-23). Transações
    aninhadas são absorvidas pela transação externa.
    """
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def um(con, sql, params=()):
    return con.execute(sql, params).fetchone()


def todos(con, sql, params=()):
    return con.execute(sql, params).fetchall()
