"""RF-37, RF-38, RNF-09: trilha de auditoria somente de inclusão e encadeada por hash."""
import sqlite3

import pytest

from rastreio.db import transacao, um
from rastreio.servicos import auditoria


def test_toda_acao_gera_evento_com_antes_e_depois(cen):
    n0 = um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria")["n"]
    lid = cen.lote_submetido()
    eventos = cen.con.execute("SELECT * FROM evento_auditoria WHERE id > ? ORDER BY id", (n0,)).fetchall()
    assert [e["acao"] for e in eventos] == ["lote.criar", "lote.submeter"]
    sub = eventos[1]
    assert sub["usuario_id"] == cen.operador["id"] and sub["entidade"] == "lote" and sub["entidade_id"] == str(lid)
    assert '"Rascunho"' in sub["antes"] and '"Submetido"' in sub["depois"] and sub["data_hora"]


def test_cadeia_integra_e_encadeada(cen):
    cen.lote_certificado()
    r = auditoria.verificar_cadeia(cen.con)
    assert r["ok"] and r["total"] > 10
    eventos = cen.con.execute("SELECT * FROM evento_auditoria ORDER BY id").fetchall()
    assert eventos[0]["hash_anterior"] == auditoria.HASH_INICIAL
    for anterior, atual in zip(eventos, eventos[1:]):
        assert atual["hash_anterior"] == anterior["hash"]


def test_eventos_nao_podem_ser_editados_nem_excluidos(cen):
    with pytest.raises(sqlite3.IntegrityError, match="não podem ser alterados"):
        with transacao(cen.con):
            cen.con.execute("UPDATE evento_auditoria SET acao = 'x' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="não podem ser excluídos"):
        with transacao(cen.con):
            cen.con.execute("DELETE FROM evento_auditoria WHERE id = 1")


def _adulterar(con, sql):
    """Simula um ataque direto ao arquivo do banco, removendo o gatilho de proteção."""
    with transacao(con):
        con.execute("DROP TRIGGER tg_auditoria_sem_update")
        con.execute(sql)


def test_verificacao_aponta_primeiro_evento_adulterado(cen):
    cen.lote_submetido()
    alvo = um(cen.con, "SELECT id FROM evento_auditoria ORDER BY id LIMIT 1 OFFSET 5")["id"]
    _adulterar(cen.con, f"UPDATE evento_auditoria SET depois = '{{\"forjado\": 1}}' WHERE id = {alvo}")
    r = auditoria.verificar_cadeia(cen.con)
    assert not r["ok"] and r["primeiro_inconsistente"] == alvo and "hash" in r["motivo"]


def test_verificacao_detecta_quebra_do_encadeamento(cen):
    cen.lote_submetido()
    alvo = um(cen.con, "SELECT id FROM evento_auditoria ORDER BY id DESC LIMIT 1")["id"]
    _adulterar(cen.con, f"UPDATE evento_auditoria SET hash_anterior = '{'f' * 64}' WHERE id = {alvo}")
    r = auditoria.verificar_cadeia(cen.con)
    assert not r["ok"] and r["primeiro_inconsistente"] == alvo


def test_listagem_filtrada(cen):
    lid = cen.lote()
    eventos, total = auditoria.listar(cen.con, entidade="lote", entidade_id=lid)
    assert total == 1 and eventos[0]["acao"] == "lote.criar"
    _, total = auditoria.listar(cen.con, acao="organizacao")
    assert total >= 5


def test_registrar_isolado_fora_de_transacao(cen):
    auditoria.registrar_isolado(cen.con, None, "teste", "x")
    with pytest.raises(RuntimeError):
        with transacao(cen.con):
            auditoria.registrar_isolado(cen.con, None, "teste", "x")
