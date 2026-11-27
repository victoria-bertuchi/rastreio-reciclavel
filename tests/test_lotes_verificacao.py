"""Lotes e verificação: RF-09 a RF-20, RN-01 a RN-06, RN-11, RN-13."""
import sqlite3

import pytest

from rastreio.db import transacao, um
from rastreio.dominio.erros import AcessoNegado, ErroNegocio, ErroValidacao
from rastreio.servicos import cadastros, importacao, lotes, parametros, verificacao


# ------------------------------------------------------------------ RN-01
def test_cooperativa_nao_ativa_nao_cria_nem_submete(cen):
    lid = cen.lote()
    for status in ("pendente", "suspenso"):
        cadastros.alterar_status_cooperativa(cen.con, cen.gestora, cen.coop, status)
        op = cen.recarregar(cen.operador)
        with pytest.raises(ErroNegocio) as e:
            lotes.criar_rascunho(cen.con, op, cen.dados_lote())
        assert e.value.regra == "RN-01"
        with pytest.raises(ErroNegocio) as e:
            lotes.submeter(cen.con, op, lid)
        assert e.value.regra == "RN-01"
    cadastros.alterar_status_cooperativa(cen.con, cen.gestora, cen.coop, "ativo")
    lotes.submeter(cen.con, cen.operador, lid)


def test_outros_perfis_nao_criam_lote(cen):
    for u in (cen.empresa, cen.verificador, cen.gestora, cen.admin):
        with pytest.raises(AcessoNegado):
            lotes.criar_rascunho(cen.con, u, cen.dados_lote())


# ------------------------------------------------------------------ RF-09
def test_rascunho_valida_campos_obrigatorios(cen):
    with pytest.raises(ErroValidacao) as e:
        lotes.criar_rascunho(cen.con, cen.operador, {})
    for campo in ("data_venda", "material_id", "peso_bruto", "rejeito", "destinatario_id", "nfe", "mtr", "origem"):
        assert campo in e.value.erros, campo


def test_data_venda_futura_recusada(cen):
    with pytest.raises(ErroValidacao) as e:
        cen.lote(data_venda="16/06/2026")  # relógio de teste: 15/06/2026
    assert "futura" in e.value.erros["data_venda"]
    cen.lote(data_venda="15/06/2026")


def test_rascunho_editavel(cen):
    lid = cen.lote()
    lotes.editar_rascunho(cen.con, cen.operador, lid, cen.dados_lote(peso_bruto="2.000"))
    assert lotes.obter_lote(cen.con, lid)["peso_bruto_g"] == 2_000_000


def test_outra_cooperativa_nao_edita(cen):
    lid = cen.lote()
    with pytest.raises(AcessoNegado):
        lotes.editar_rascunho(cen.con, cen.operador_b, lid, cen.dados_lote())
    with pytest.raises(AcessoNegado):
        lotes.obter_lote_detalhe(cen.con, cen.operador_b, lid)


# ------------------------------------------------------------------ RF-05 / RF-06
def test_destinatario_deve_aceitar_material(cen):
    with pytest.raises(ErroValidacao) as e:
        cen.lote(material_id=cen.mat["Vidro"])
    assert "não aceita" in e.value.erros["destinatario_id"]


def test_material_inativo_nao_entra_em_novo_lote(cen):
    cadastros.alterar_ativo_material(cen.con, cen.admin, cen.mat["Alumínio"], False)
    with pytest.raises(ErroValidacao) as e:
        cen.lote(material_id=cen.mat["Alumínio"])
    assert "inativo" in e.value.erros["material_id"]


# ------------------------------------------------------------------ RF-10 / RN-04
def test_peso_liquido_calculado(cen):
    lid = cen.lote(peso_bruto="1.000,500", rejeito="0,500")
    assert lotes.obter_lote(cen.con, lid)["peso_liquido_g"] == 1_000_000


def test_rejeito_acima_do_limite_bloqueia_submissao(cen):
    lid = cen.lote(peso_bruto="1000", rejeito="301")
    with pytest.raises(ErroNegocio) as e:
        lotes.submeter(cen.con, cen.operador, lid)
    assert e.value.regra == "RN-04"
    assert cen.estado(lid) == "Rascunho"
    lid2 = cen.lote(peso_bruto="1000", rejeito="300")  # exatamente 30%
    lotes.submeter(cen.con, cen.operador, lid2)


def test_rejeito_respeita_par01(cen):
    parametros.alterar(cen.con, cen.admin, "PAR-01", "10", True)
    lid = cen.lote(peso_bruto="1000", rejeito="150")
    with pytest.raises(ErroNegocio):
        lotes.submeter(cen.con, cen.operador, lid)


# ------------------------------------------------------------------ RF-11 / RN-02
def test_nfe_repetida_mesma_organizacao_indica_lote(cen):
    a = cen.lote_submetido()
    nfe = lotes.obter_lote(cen.con, a)["nfe"]
    b = cen.lote(nfe=nfe)
    with pytest.raises(ErroValidacao) as e:
        lotes.submeter(cen.con, cen.operador, b)
    assert e.value.regra == "RN-02"
    assert f"lote nº {a}" in e.value.erros["nfe"]
    assert "mtr" not in e.value.erros
    assert cen.estado(b) == "Rascunho"


def test_mtr_repetido_outra_organizacao_nao_indica_lote(cen):
    a = cen.lote_submetido()
    mtr = lotes.obter_lote(cen.con, a)["mtr"]
    b = lotes.criar_rascunho(cen.con, cen.operador_b, cen.dados_lote(mtr=mtr))
    with pytest.raises(ErroValidacao) as e:
        lotes.submeter(cen.con, cen.operador_b, b)
    assert "mtr" in e.value.erros and f"nº {a}" not in e.value.erros["mtr"]
    assert e.value.conflitos[0]["lote_id"] is None


def test_unicidade_aplicada_no_banco(cen):
    a = cen.lote_submetido()
    b = cen.lote(nfe=lotes.obter_lote(cen.con, a)["nfe"])
    with pytest.raises(sqlite3.IntegrityError):
        with transacao(cen.con):
            cen.con.execute("UPDATE lote SET estado = 'Submetido' WHERE id = ?", (b,))


def test_nfe_de_lote_rejeitado_continua_reservada(cen):
    """RN-02: NF-e é única no sistema; o clone de lote rejeitado precisa de NF-e nova (RF-17)."""
    a = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, a)
    verificacao.rejeitar(cen.con, cen.verificador, a, "documentação ilegível")
    b = cen.lote(nfe=lotes.obter_lote(cen.con, a)["nfe"])
    with pytest.raises(ErroValidacao):
        lotes.submeter(cen.con, cen.operador, b)


# ------------------------------------------------------------------ RF-12
def test_submissao_trava_edicao(cen):
    lid = cen.lote_submetido()
    assert cen.estado(lid) == "Submetido"
    with pytest.raises(ErroNegocio):
        lotes.editar_rascunho(cen.con, cen.operador, lid, cen.dados_lote())
    with pytest.raises(ErroNegocio):
        lotes.submeter(cen.con, cen.operador, lid)


# ------------------------------------------------------------------ RF-13 / RN-03
def test_origem_importada_rejeitada_automaticamente(cen):
    lid = cen.lote_submetido(origem="importada")
    assert cen.estado(lid) == "Submetido"
    lote = verificacao.abrir(cen.con, cen.verificador, lid)
    assert lote["estado"] == "Rejeitado" and lote["motivo_rejeicao"] == "origem importada"
    eventos = [r["acao"] for r in cen.con.execute(
        "SELECT acao FROM evento_auditoria WHERE entidade = 'lote' AND entidade_id = ? ORDER BY id", (str(lid),))]
    assert eventos[-2:] == ["lote.abrir_verificacao", "lote.rejeicao_automatica"]
    ev = um(cen.con, "SELECT usuario_id FROM evento_auditoria WHERE acao = 'lote.rejeicao_automatica'")
    assert ev["usuario_id"] is None  # ator: sistema


# ------------------------------------------------------------------ RF-14
def test_importacao_csv_linha_a_linha(cen):
    cnpj = um(cen.con, "SELECT cnpj FROM organizacao WHERE id = ?", (cen.dest,))["cnpj"]
    csv = ("﻿data_venda;material;peso_bruto_kg;rejeito_kg;destinatario_cnpj;nfe;mtr;origem;observacoes\n"
           f"10/03/2026;Plástico PET;1.000,000;10,000;{cnpj};{'1' * 44};MTR-A;nacional;ok\n"
           f"10/03/2026;Inexistente;1000;10;{cnpj};{'2' * 44};MTR-B;nacional;\n"
           f"99/99/2026;Plástico PET;1000;10;{cnpj};{'3' * 43};MTR-C;nacional;\n"
           "\n"
           f"10/03/2026;plástico pet;500;0;{cnpj};{'4' * 44};MTR-D;importada;\n").encode("utf-8")
    r = importacao.importar(cen.con, cen.operador, csv)
    assert len(r["criados"]) == 2
    assert [linha for linha, _ in r["erros"]] == [3, 4]
    assert "não encontrado" in r["erros"][0][1]
    assert all(cen.estado(i) == "Rascunho" for i in r["criados"])


def test_importacao_cabecalho_invalido_e_modelo(cen):
    with pytest.raises(ErroNegocio):
        importacao.importar(cen.con, cen.operador, b"a;b;c\n1;2;3\n")
    modelo = importacao.modelo_csv()
    assert modelo.startswith("﻿data_venda;material")


# ------------------------------------------------------------------ RF-15 / RN-12
def test_listagem_filtra_pagina_e_respeita_organizacao(cen):
    for _ in range(25):
        cen.lote()
    lotes.criar_rascunho(cen.con, cen.operador_b, cen.dados_lote())
    linhas, total = lotes.listar(cen.con, cen.operador, {}, pagina=1)
    assert total == 25 and len(linhas) == 20  # PAR-07
    linhas, _ = lotes.listar(cen.con, cen.operador, {}, pagina=2)
    assert len(linhas) == 5
    _, total = lotes.listar(cen.con, cen.gestora, {})
    assert total == 26
    _, total = lotes.listar(cen.con, cen.operador, {"estado": "Submetido"})
    assert total == 0
    _, total = lotes.listar(cen.con, cen.operador, {"material_id": cen.mat["Plástico PET"], "de": "01/03/2026",
                                                    "ate": "31/03/2026", "destinatario_id": cen.dest})
    assert total == 25
    _, total = lotes.listar(cen.con, cen.verificador, {})
    assert total == 0  # Verificador não vê rascunhos
    with pytest.raises(AcessoNegado):
        lotes.listar(cen.con, cen.empresa, {})


# ------------------------------------------------------------------ RF-16
def test_anexos(cen, tmp_path):
    lid = cen.lote()
    aid = lotes.anexar(cen.con, cen.operador, lid, "nfe", "nota.pdf", b"%PDF-1.4 teste", str(tmp_path))
    assert lotes.listar_anexos(cen.con, lid)[0]["id"] == aid
    with pytest.raises(ErroNegocio):
        lotes.anexar(cen.con, cen.operador, lid, "nfe", "nota.exe", b"MZ", str(tmp_path))
    with pytest.raises(ErroNegocio):
        lotes.anexar(cen.con, cen.operador, lid, "mtr", "falso.png", b"%PDF-", str(tmp_path))
    with pytest.raises(ErroNegocio):
        lotes.anexar(cen.con, cen.operador, lid, "mtr", "grande.jpg", b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024),
                     str(tmp_path))


# ------------------------------------------------------------------ RF-17
def test_clonar_rejeitado(cen):
    lid = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, lid)
    verificacao.rejeitar(cen.con, cen.verificador, lid, "MTR sem assinatura do destinatário")
    dados = lotes.dados_para_clone(lotes.obter_lote(cen.con, lid))
    assert dados["nfe"] == "" and dados["mtr"] == ""
    with pytest.raises(ErroValidacao):
        lotes.clonar_rejeitado(cen.con, cen.operador, lid, dados)  # sem NF-e/MTR não salva
    dados.update(nfe="9" * 44, mtr="MTR-NOVO")
    novo = lotes.clonar_rejeitado(cen.con, cen.operador, lid, dados)
    clone = lotes.obter_lote(cen.con, novo)
    assert clone["lote_origem_id"] == lid and clone["estado"] == "Rascunho"
    with pytest.raises(ErroNegocio):
        lotes.clonar_rejeitado(cen.con, cen.operador, novo, dados)


# ------------------------------------------------------------------ RF-18 / RF-19 / RF-20 / RN-05
def test_fila_ordenada_por_submissao(cen, tempo):
    a = cen.lote()
    b = cen.lote()
    lotes.submeter(cen.con, cen.operador, b)
    tempo.avancar(minutes=5)
    lotes.submeter(cen.con, cen.operador, a)
    cen.lote()  # rascunho fora da fila
    fila = verificacao.fila(cen.con, cen.verificador)
    assert [l["id"] for l in fila] == [b, a]
    c = cen.lote_homologado()
    assert c not in [l["id"] for l in verificacao.fila(cen.con, cen.verificador)]


def test_abrir_registra_quem_abriu_e_bloqueia_outro(cen):
    lid = cen.lote_submetido()
    lote = verificacao.abrir(cen.con, cen.verificador, lid)
    assert lote["estado"] == "Em verificação" and lote["verificador_id"] == cen.verificador["id"]
    assert verificacao.abrir(cen.con, cen.verificador2, lid)["verificador_id"] == cen.verificador["id"]
    with pytest.raises(ErroNegocio) as e:
        verificacao.homologar(cen.con, cen.verificador2, lid, "900")
    assert "em análise por" in e.value.mensagem
    with pytest.raises(AcessoNegado):
        verificacao.abrir(cen.con, cen.gestora, lid)


def test_homologar_dentro_da_tolerancia(cen):
    lid = cen.lote_submetido()  # líquido 900 kg
    verificacao.abrir(cen.con, cen.verificador, lid)
    lote = verificacao.homologar(cen.con, cen.verificador, lid, "940")  # +4,4%
    assert lote["estado"] == "Homologado" and lote["peso_homologado_g"] == 900_000
    assert lote["peso_confirmado_g"] == 940_000


def test_homologar_com_divergencia_usa_menor_peso(cen):
    lid = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, lid)
    with pytest.raises(ErroNegocio) as e:
        verificacao.homologar(cen.con, cen.verificador, lid, "800")
    assert e.value.regra == "RN-05"
    assert cen.estado(lid) == "Em verificação"
    lote = verificacao.homologar(cen.con, cen.verificador, lid, "800", "pesagem do destinatário")
    assert lote["peso_homologado_g"] == 800_000 and lote["justificativa_divergencia"]


def test_rejeitar_exige_motivo(cen):
    lid = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, lid)
    with pytest.raises(ErroNegocio):
        verificacao.rejeitar(cen.con, cen.verificador, lid, "curto")
    lote = verificacao.rejeitar(cen.con, cen.verificador, lid, "Documento fiscal divergente")
    assert lote["estado"] == "Rejeitado"


def test_nao_decide_sem_abrir(cen):
    lid = cen.lote_submetido()
    with pytest.raises(ErroNegocio):
        verificacao.homologar(cen.con, cen.verificador, lid, "900")


def test_importado_nao_pode_ser_homologado_mesmo_forcando_estado(cen):
    lid = cen.lote_submetido(origem="importada")
    with transacao(cen.con):  # simula lote importado em verificação sem passar pela rejeição automática
        cen.con.execute("UPDATE lote SET estado = 'Em verificação', verificador_id = ? WHERE id = ?",
                        (cen.verificador["id"], lid))
    with pytest.raises(ErroNegocio) as e:
        verificacao.homologar(cen.con, cen.verificador, lid, "900")
    assert e.value.regra == "RN-03"


# ------------------------------------------------------------------ RN-06 (através dos serviços)
def test_transicoes_invalidas_pelos_servicos(cen):
    from rastreio.servicos import comercio
    lid = cen.lote()
    with pytest.raises(ErroNegocio):
        comercio.publicar(cen.con, cen.operador, lid, "2")  # Rascunho -> Publicado
    with pytest.raises(ErroNegocio):
        verificacao.abrir(cen.con, cen.verificador, lid)  # Rascunho -> Em verificação
    lid = cen.lote_submetido()
    with pytest.raises(ErroNegocio):
        comercio.publicar(cen.con, cen.operador, lid, "2")
    rej = cen.lote_submetido()
    verificacao.abrir(cen.con, cen.verificador, rej)
    verificacao.rejeitar(cen.con, cen.verificador, rej, "motivo de teste suficiente")
    with pytest.raises(ErroNegocio):
        comercio.publicar(cen.con, cen.operador, rej, "2")  # Rejeitado é final
    with pytest.raises(ErroNegocio):
        verificacao.abrir(cen.con, cen.verificador, rej)


# ------------------------------------------------------------------ RN-11 / RN-13
def test_lote_homologado_imutavel_no_banco(cen):
    lid = cen.lote_homologado()
    for campo, valor in (("peso_bruto_g", 1), ("nfe", "8" * 44), ("mtr", "X"), ("material_id", cen.mat["Vidro"]),
                         ("destinatario_id", cen.coop), ("peso_homologado_g", 1)):
        with pytest.raises(sqlite3.IntegrityError, match="imutáveis"):
            with transacao(cen.con):
                cen.con.execute(f"UPDATE lote SET {campo} = ? WHERE id = ?", (valor, lid))


def test_registros_nunca_apagados(cen):
    lid, _, cid = cen.lote_certificado()
    for sql, params in (("DELETE FROM lote WHERE id = ?", (lid,)), ("DELETE FROM comprovante WHERE id = ?", (cid,)),
                        ("DELETE FROM evento_auditoria", ())):
        with pytest.raises(sqlite3.IntegrityError):
            with transacao(cen.con):
                cen.con.execute(sql, params)


def test_anexo_permitido_em_qualquer_estado(cen, tmp_path):
    """Revisão: o documento não restringe anexos por estado (RF-16); a restrição anterior foi removida."""
    lid, _, _ = cen.lote_certificado()
    assert lotes.anexar(cen.con, cen.operador, lid, "mtr", "mtr.png", b"\x89PNG\r\n\x1a\n" + b"0", str(tmp_path))
    with pytest.raises(AcessoNegado):
        lotes.anexar(cen.con, cen.operador_b, lid, "mtr", "mtr.png", b"\x89PNG\r\n\x1a\n", str(tmp_path))
