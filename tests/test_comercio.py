"""Comercialização e certificação: RF-21 a RF-35, RN-02, RN-07 a RN-10, RN-12, RN-14, RNF-03."""
import threading

import pytest

from rastreio.db import conectar, transacao, um
from rastreio.dominio import regras
from rastreio.dominio.erros import AcessoNegado, ErroNegocio
from rastreio.servicos import auditoria, comercio, notificacoes, paineis, parametros, verificacao


def _pagar(cen, rid, empresa=None, valor=None, justificativa=None):
    empresa = empresa or cen.empresa
    r = comercio.obter_reserva(cen.con, rid)
    valor = valor or regras.formatar_brl(r["valor_total_centavos"]).replace("R$ ", "")
    return comercio.informar_pagamento(cen.con, empresa, rid, "2026-06-15", valor, justificativa)


# ------------------------------------------------------------------ RF-21
def test_publicar_exige_preco_positivo_e_despublicar(cen):
    lid = cen.lote_homologado()
    for preco in ("0", "-1", "abc", ""):
        with pytest.raises(ErroNegocio):
            comercio.publicar(cen.con, cen.operador, lid, preco)
    assert cen.estado(lid) == "Homologado"
    comercio.publicar(cen.con, cen.operador, lid, "1,50")
    assert cen.estado(lid) == "Publicado"
    comercio.despublicar(cen.con, cen.operador, lid)
    assert cen.estado(lid) == "Homologado"
    with pytest.raises(AcessoNegado):
        comercio.publicar(cen.con, cen.operador_b, lid, "1")


# ------------------------------------------------------------------ RF-22 / RN-12
def test_vitrine_so_publicados_sem_dados_internos(cen):
    pub = cen.lote_publicado(preco="3,00")
    cen.lote_homologado()
    linhas, total = comercio.vitrine(cen.con, cen.empresa)
    assert total == 1 and linhas[0]["id"] == pub
    for campo in ("nfe", "mtr", "destinatario_id", "rejeito_g", "peso_bruto_g", "observacoes"):
        assert campo not in linhas[0]
    assert linhas[0]["valor_total_centavos"] == 270_000  # 900 kg × R$ 3,00


def test_vitrine_filtros_e_ordenacao(cen):
    a = cen.lote_publicado(preco="1,00")
    b = cen.lote_publicado(preco="5,00", material_id=cen.mat["Papel/papelão"])
    f = lambda **k: [l["id"] for l in comercio.vitrine(cen.con, cen.empresa, k)[0]]
    assert f(ordem="preco") == [a, b] and f(ordem="preco_desc") == [b, a]
    assert f(material_id=cen.mat["Papel/papelão"]) == [b]
    assert f(preco_min="2", preco_max="6") == [b]
    assert set(f(municipio="curitiba")) == {a, b}
    assert f(municipio="Londrina") == []
    assert f(cooperativa_id=cen.coop_b) == []


# ------------------------------------------------------------------ RF-23 / RN-09 / RNF-03
def test_reserva_e_bloqueio_para_outra_empresa(cen):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    assert cen.estado(lid) == "Reservado"
    r = comercio.obter_reserva(cen.con, rid)
    assert r["valor_total_centavos"] == 180_000
    with pytest.raises(ErroNegocio) as e:
        comercio.reservar(cen.con, cen.empresa_b, lid)
    assert "não está mais disponível" in e.value.mensagem


def test_reservas_simultaneas_so_uma_tem_sucesso(cen, app):
    lid = cen.lote_publicado()
    barreira = threading.Barrier(8)
    resultados = []

    def tentar(empresa):
        c = conectar(app.config["BANCO"])
        try:
            barreira.wait()
            comercio.reservar(c, empresa, lid)
            resultados.append("ok")
        except ErroNegocio as e:
            resultados.append(e.mensagem)
        finally:
            c.close()

    threads = [threading.Thread(target=tentar, args=(cen.empresa if i % 2 else cen.empresa_b,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert resultados.count("ok") == 1
    assert all("reservado" in r or "disponível" in r for r in resultados if r != "ok")
    assert um(cen.con, "SELECT COUNT(*) AS n FROM reserva WHERE lote_id = ?", (lid,))["n"] == 1


def test_uma_reserva_ativa_por_lote_no_banco(cen):
    import sqlite3
    lid = cen.lote_publicado()
    comercio.reservar(cen.con, cen.empresa, lid)
    with pytest.raises(sqlite3.IntegrityError):
        with transacao(cen.con):
            cen.con.execute("INSERT INTO reserva (lote_id, empresa_id, criada_em, expira_em, estado, "
                            "valor_total_centavos) VALUES (?, ?, 'x', 'x', 'pendente', 1)", (lid, cen.empresa_org_b))


# ------------------------------------------------------------------ RF-24
def test_recusa_volta_a_publicado_e_notifica(cen):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    with pytest.raises(AcessoNegado):
        comercio.recusar(cen.con, cen.operador_b, rid)
    comercio.recusar(cen.con, cen.operador, rid)
    assert cen.estado(lid) == "Publicado"
    assert any("recusou" in n["mensagem"] for n in notificacoes.listar(cen.con, cen.empresa))
    assert not notificacoes.listar(cen.con, cen.empresa_b)  # RF-39: só o destinatário vê


# ------------------------------------------------------------------ RF-25
def test_expiracao_automatica(cen, tempo):
    lid = cen.lote_publicado()
    comercio.reservar(cen.con, cen.empresa, lid)
    tempo.avancar(hours=47, minutes=59)
    assert comercio.expirar_reservas(cen.con) == 0
    tempo.avancar(minutes=1)  # PAR-03 = 48 h
    assert comercio.expirar_reservas(cen.con) == 1
    assert cen.estado(lid) == "Publicado"
    ev = um(cen.con, "SELECT * FROM evento_auditoria WHERE acao = 'lote.reserva_expirada'")
    assert ev["usuario_id"] is None
    comercio.reservar(cen.con, cen.empresa_b, lid)  # disponível de novo


def test_reserva_aceita_nao_expira(cen, tempo):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    tempo.avancar(hours=100)
    assert comercio.expirar_reservas(cen.con) == 0
    assert cen.estado(lid) == "Reservado"


def test_aceite_apos_prazo_falha(cen, tempo):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    tempo.avancar(hours=49)
    with pytest.raises(ErroNegocio):
        comercio.aceitar(cen.con, cen.operador, rid)
    assert cen.estado(lid) == "Publicado"


def test_tarefa_periodica_expira_em_ate_um_minuto(tmp_path, tempo):
    """RF-25: o servidor verifica as reservas a cada INTERVALO_EXPIRACAO_S segundos (padrão 20 s)."""
    import time
    from rastreio.app import criar_app
    from conftest import Cenario
    app = criar_app({"PASTA_DADOS": str(tmp_path), "EXPIRACAO_AUTOMATICA": True, "INTERVALO_EXPIRACAO_S": 0.2,
                     "SECRET_KEY": "x"})
    c = conectar(app.config["BANCO"])
    cen = Cenario(c)
    lid = cen.lote_publicado()
    comercio.reservar(c, cen.empresa, lid)
    tempo.avancar(hours=48, seconds=1)
    for _ in range(50):
        if cen.estado(lid) == "Publicado":
            break
        time.sleep(0.1)
    app.parar_expiracao()
    assert cen.estado(lid) == "Publicado"
    c.close()


# ------------------------------------------------------------------ RF-26
def test_pagamento_so_depois_do_aceite(cen):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    with pytest.raises(ErroNegocio):
        _pagar(cen, rid)
    comercio.aceitar(cen.con, cen.operador, rid)
    with pytest.raises(AcessoNegado):
        _pagar(cen, rid, empresa=cen.empresa_b)
    with pytest.raises(ErroNegocio):
        comercio.informar_pagamento(cen.con, cen.empresa, rid, "31/02/2026", "1800")  # data inexistente
    with pytest.raises(ErroNegocio):
        comercio.informar_pagamento(cen.con, cen.empresa, rid, "", "1800")  # data obrigatória (RF-26)
    assert _pagar(cen, rid) is True


def test_pagamento_divergente_exige_justificativa_e_nao_gera_comprovante(cen):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    with pytest.raises(ErroNegocio):
        _pagar(cen, rid, valor="1.000,00")
    assert _pagar(cen, rid, valor="1.000,00", justificativa="pagamento parcial") is False
    with pytest.raises(ErroNegocio) as e:
        comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert e.value.regra == "RF-26"
    assert cen.estado(lid) == "Reservado"
    assert um(cen.con, "SELECT COUNT(*) AS n FROM comprovante")["n"] == 0
    _pagar(cen, rid)  # a empresa corrige o valor
    comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert cen.estado(lid) == "Certificado"


def test_confirmar_sem_pagamento_informado(cen):
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    with pytest.raises(ErroNegocio):
        comercio.confirmar_pagamento(cen.con, cen.operador, rid)


# ------------------------------------------------------------------ RF-27 / RN-10
def test_emissao_do_comprovante(cen):
    lid, rid, cid = cen.lote_certificado()
    assert cen.estado(lid) == "Certificado"
    cp = comercio.obter_comprovante(cen.con, cen.empresa, cid)
    assert cp["empresa_id"] == cen.empresa_org and cp["lote_id"] == lid and cp["material_nome"] == "Plástico PET"
    assert cp["massa_liquida_g"] == 900_000 and cp["periodo"] == 2026 and cp["valor_centavos"] == 180_000
    assert len(cp["hash"]) == 64 and comercio.hash_confere(cp)
    assert cp["emitido_em"]
    acoes = [r["acao"] for r in cen.con.execute(
        "SELECT acao FROM evento_auditoria WHERE entidade = 'lote' AND entidade_id = ? ORDER BY id", (str(lid),))]
    assert acoes[-2:] == ["lote.pago", "lote.certificar"]  # passou por Pago (Seção 6.1)
    assert "SIMULAÇÃO" in comercio.AVISO_SIMULACAO


def test_comprovante_cobre_peso_homologado(cen):
    lid = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, lid)
    verificacao.homologar(cen.con, cen.verificador, lid, "700", "pesagem divergente")
    comercio.publicar(cen.con, cen.operador, lid, "1")
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    _pagar(cen, rid)
    cid = comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert um(cen.con, "SELECT massa_liquida_g FROM comprovante WHERE id = ?", (cid,))["massa_liquida_g"] == 700_000


def test_hash_detecta_adulteracao(cen):
    _, _, cid = cen.lote_certificado()
    with transacao(cen.con):
        cen.con.execute("UPDATE comprovante SET massa_liquida_g = 1 WHERE id = ?", (cid,))
    assert not comercio.hash_confere(comercio.obter_comprovante(cen.con, cen.gestora, cid))


# ------------------------------------------------------------------ RF-28 / RN-02 / RNF-03
def test_impede_segundo_comprovante(cen):
    lid, rid, cid = cen.lote_certificado()
    antes = um(cen.con, "SELECT COUNT(*) AS n FROM comprovante")["n"]
    with pytest.raises(ErroNegocio) as e:
        comercio.tentar_emitir_comprovante(cen.con, lid, rid)
    assert e.value.regra == "RN-02"
    assert um(cen.con, "SELECT COUNT(*) AS n FROM comprovante")["n"] == antes
    assert cen.estado(lid) == "Certificado"
    assert um(cen.con, "SELECT 1 FROM evento_auditoria WHERE acao = 'comprovante.dupla_contagem_bloqueada'")
    assert auditoria.verificar_cadeia(cen.con)["ok"]


def test_transacao_desfaz_tudo_em_falha(cen, monkeypatch):
    """RNF-03: se a emissão falhar no meio, nem o pagamento nem o estado do lote mudam."""
    lid = cen.lote_publicado()
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    _pagar(cen, rid)
    eventos_antes = um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria")["n"]

    def falha(*a, **k):
        raise RuntimeError("falha simulada")
    monkeypatch.setattr(comercio, "calcular_hash_comprovante", falha)
    with pytest.raises(RuntimeError):
        comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert cen.estado(lid) == "Reservado"
    assert comercio.obter_reserva(cen.con, rid)["estado"] == "aceita"
    assert um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria")["n"] == eventos_antes
    monkeypatch.undo()
    comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert cen.estado(lid) == "Certificado"


# ------------------------------------------------------------------ RF-29
def test_consulta_publica_sem_valor_nem_contato(cen):
    _, _, cid = cen.lote_certificado()
    r = comercio.consulta_publica(cen.con, cid.lower())
    assert r["status"] == "valido" and r["material_nome"] == "Plástico PET" and r["periodo"] == 2026
    for campo in ("valor_centavos", "empresa_id", "email", "empresa_cnpj"):
        assert campo not in r
    assert comercio.consulta_publica(cen.con, "RR-INEXISTENTE") is None


# ------------------------------------------------------------------ RF-31 / RN-14 / RF-32
def test_cancelamento_pela_gestora(cen):
    cadastros_meta(cen)
    lid, _, cid = cen.lote_certificado()
    painel = paineis.painel_empresa(cen.con, cen.empresa)
    assert painel[0]["massa_certificada_g"] == 900_000
    for u in (cen.admin, cen.empresa, cen.operador):
        with pytest.raises(AcessoNegado):
            comercio.cancelar_comprovante(cen.con, u, cid, "motivo")
    with pytest.raises(ErroNegocio):
        comercio.cancelar_comprovante(cen.con, cen.gestora, cid, "  ")
    comercio.cancelar_comprovante(cen.con, cen.gestora, cid, "NF-e cancelada na origem")
    assert cen.estado(lid) == "Homologado"
    assert comercio.consulta_publica(cen.con, cid)["status"] == "cancelado"
    assert paineis.painel_empresa(cen.con, cen.empresa)[0]["massa_certificada_g"] == 0  # sai da soma
    with pytest.raises(ErroNegocio):
        comercio.cancelar_comprovante(cen.con, cen.gestora, cid, "de novo")
    # publicável de novo e pode gerar novo comprovante (um válido por vez)
    comercio.publicar(cen.con, cen.operador, lid, "2")
    rid = comercio.reservar(cen.con, cen.empresa_b, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    _pagar(cen, rid, empresa=cen.empresa_b)
    novo = comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    assert novo != cid
    assert um(cen.con, "SELECT COUNT(*) AS n FROM comprovante WHERE lote_id = ? AND status = 'valido'", (lid,))["n"] == 1


def cadastros_meta(cen, kg="1.000", material="Plástico PET", ano=2026, empresa=None):
    from rastreio.servicos import cadastros
    cadastros.definir_meta(cen.con, empresa or cen.empresa, ano, cen.mat[material], kg)


# ------------------------------------------------------------------ RF-32 / RN-07 / RN-10
def test_painel_empresa_meta_e_periodo(cen):
    cadastros_meta(cen, "1.500")
    cadastros_meta(cen, "100", ano=2025)
    cen.lote_certificado()  # venda 10/03/2026, 900 kg
    p = {(l["ano"], l["material_nome"]): l for l in paineis.painel_empresa(cen.con, cen.empresa)}
    assert p[(2026, "Plástico PET")]["massa_certificada_g"] == 900_000
    assert p[(2026, "Plástico PET")]["percentual"] == 60 and not p[(2026, "Plástico PET")]["cumprida"]
    assert p[(2025, "Plástico PET")]["massa_certificada_g"] == 0  # RN-07: não conta para outro ano
    cen.lote_certificado()
    linha = {(l["ano"], l["material_nome"]): l for l in paineis.painel_empresa(cen.con, cen.empresa)}[
        (2026, "Plástico PET")]
    assert linha["cumprida"] and linha["excedente_g"] == 300_000 and linha["saldo_g"] == 0
    # comprovante de venda de 2025 conta só para 2025
    cen.lote_certificado(data_venda="2025-12-31")
    p = {(l["ano"], l["material_nome"]): l for l in paineis.painel_empresa(cen.con, cen.empresa)}
    assert p[(2025, "Plástico PET")]["massa_certificada_g"] == 900_000
    assert p[(2026, "Plástico PET")]["massa_certificada_g"] == 1_800_000
    # RN-12: outra empresa não vê
    assert all(l["massa_certificada_g"] == 0 for l in paineis.painel_empresa(cen.con, cen.empresa_b))


# ------------------------------------------------------------------ RF-33
def test_painel_cooperativa(cen):
    cen.lote()
    cen.lote_submetido()
    _, _, _ = cen.lote_certificado()
    pub = cen.lote_publicado()
    comercio.reservar(cen.con, cen.empresa, pub)
    p = paineis.painel_cooperativa(cen.con, cen.operador)
    assert p["por_estado"]["Rascunho"]["quantidade"] == 1
    assert p["por_estado"]["Certificado"]["massa_g"] == 900_000
    assert p["a_receber"]["total"] == 180_000
    assert p["recebidos"][0]["total_centavos"] == 180_000 and p["recebidos"][0]["mes"] == "06/2026"
    total_lotes = um(cen.con, "SELECT COUNT(*) AS n FROM lote WHERE cooperativa_id = ?", (cen.coop,))["n"]
    assert sum(v["quantidade"] for v in p["por_estado"].values()) == total_lotes
    with pytest.raises(AcessoNegado):
        paineis.painel_cooperativa(cen.con, cen.empresa)


# ------------------------------------------------------------------ RF-34 / RF-35 / RF-36
def test_painel_gestora(cen, tempo):
    lid = cen.lote()
    from rastreio.servicos import lotes
    lotes.submeter(cen.con, cen.operador, lid)
    tempo.avancar(hours=2)
    verificacao.abrir(cen.con, cen.verificador, lid)
    verificacao.homologar(cen.con, cen.verificador, lid, "900")
    comercio.publicar(cen.con, cen.operador, lid, "2")
    rid = comercio.reservar(cen.con, cen.empresa, lid)
    comercio.aceitar(cen.con, cen.operador, rid)
    _pagar(cen, rid)
    comercio.confirmar_pagamento(cen.con, cen.operador, rid)
    p = paineis.painel_gestora(cen.con, cen.gestora)
    assert p["totais"]["material"][0]["chave"] == "Plástico PET" and p["totais"]["material"][0]["massa_g"] == 900_000
    assert p["totais"]["municipio"][0]["chave"] == "Curitiba/PR"
    assert p["tempo_medio_verificacao_horas"] == 2
    assert paineis.painel_gestora(cen.con, cen.gestora, de="01/04/2026")["totais"]["material"] == []
    with pytest.raises(AcessoNegado):
        paineis.painel_gestora(cen.con, cen.operador)


def test_emissoes_evitadas_ilustrativas(cen):
    cen.lote_certificado()
    e = paineis.emissoes_evitadas(cen.con, cen.empresa)
    assert e[0]["material"] == "Plástico PET" and e[0]["kg_co2e"] == 1350  # 900 kg × 1,5 (fator ilustrativo)
    assert paineis.emissoes_evitadas(cen.con, cen.empresa_b) == []


def test_csv_utf8_separador_e_rn12(cen):
    cen.lote(observacoes="ação")
    lotes_b = cen.dados_lote()
    from rastreio.servicos import lotes
    lotes.criar_rascunho(cen.con, cen.operador_b, lotes_b)
    texto = paineis.csv_lotes(cen.con, cen.operador, {}, ",")
    linhas = texto.lstrip("﻿").strip().splitlines()
    assert linhas[0].startswith("ID,Estado") and len(linhas) == 2  # só a própria cooperativa
    assert texto.encode("utf-8").decode("utf-8") == texto
    texto = paineis.csv_lotes(cen.con, cen.gestora, {}, "\t")
    assert len(texto.strip().splitlines()) == 3 and "\t" in texto
    cen.lote_certificado()
    assert len(paineis.csv_comprovantes(cen.con, cen.empresa_b, ";").strip().splitlines()) == 1
    assert len(paineis.csv_comprovantes(cen.con, cen.empresa, ";").strip().splitlines()) == 2
    assert "Plástico PET" in paineis.csv_painel_gestora(cen.con, cen.gestora, None, None, ";")
