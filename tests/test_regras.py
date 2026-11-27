"""Testes unitários das regras puras (camada de domínio)."""
from datetime import date
from decimal import Decimal

import pytest

from rastreio.dominio import regras
from rastreio.dominio.erros import ErroNegocio


# ------------------------------------------------------------------ CNPJ (RF-03/RF-04)
@pytest.mark.parametrize("cnpj", ["11.222.333/0001-81", "11222333000181", regras.gerar_cnpj("900000010001")])
def test_cnpj_valido(cnpj):
    assert regras.cnpj_valido(cnpj)


@pytest.mark.parametrize("cnpj", ["11.222.333/0001-80", "11111111111111", "123", "", None, "1122233300018a"])
def test_cnpj_invalido(cnpj):
    assert not regras.cnpj_valido(cnpj)


def test_formatar_cnpj():
    assert regras.formatar_cnpj("11222333000181") == "11.222.333/0001-81"


# ------------------------------------------------------------------ RN-04 peso líquido e rejeito
def test_peso_liquido():
    assert regras.peso_liquido(1_000_000, 250_000) == 750_000


def test_rejeito_exatamente_no_limite_e_aceito():
    assert not regras.rejeito_excede_limite(1000, 300, Decimal("30"))
    regras.validar_rejeito_para_submissao(1000, 300, Decimal("30"))


def test_rejeito_acima_do_limite_bloqueia():
    assert regras.rejeito_excede_limite(1000, 301, Decimal("30"))
    with pytest.raises(ErroNegocio) as e:
        regras.validar_rejeito_para_submissao(1000, 400, Decimal("30"))
    assert e.value.regra == "RN-04" and "40,00%" in e.value.mensagem


def test_validar_pesos():
    with pytest.raises(ErroNegocio):
        regras.validar_pesos(0, 0)
    with pytest.raises(ErroNegocio):
        regras.validar_pesos(100, -1)
    with pytest.raises(ErroNegocio):
        regras.validar_pesos(100, 101)
    regras.validar_pesos(100, 100)


# ------------------------------------------------------------------ conversões pt-BR (RNF-12)
@pytest.mark.parametrize("texto,gramas", [("1.250,500", 1_250_500), ("1250,5", 1_250_500), ("1250.5", 1_250_500),
                                          ("0", 0), ("2", 2000), ("2.000", 2_000_000), ("1.250.000", 1_250_000_000), ("2.5", 2500)])
def test_kg_para_gramas(texto, gramas):
    assert regras.kg_para_gramas(texto) == gramas


@pytest.mark.parametrize("texto", ["", "abc", "1,2345", "NaN", "inf"])
def test_kg_para_gramas_invalido(texto):
    with pytest.raises(ErroNegocio):
        regras.kg_para_gramas(texto)


def test_formatacao_brasileira():
    assert regras.formatar_kg(1_250_500) == "1.250,500 kg"
    assert regras.formatar_brl(123456) == "R$ 1.234,56"
    assert regras.formatar_data("2026-03-05") == "05/03/2026"
    assert regras.ler_data_br("05/03/2026") == date(2026, 3, 5)
    with pytest.raises(ErroNegocio):
        regras.ler_data_br("31/02/2026")
    with pytest.raises(ErroNegocio):
        regras.reais_para_centavos("1,234")


# ------------------------------------------------------------------ RF-09
def test_data_venda_nao_pode_ser_futura():
    regras.validar_data_venda(date(2026, 6, 15), date(2026, 6, 15))
    with pytest.raises(ErroNegocio):
        regras.validar_data_venda(date(2026, 6, 16), date(2026, 6, 15))


def test_nfe_44_digitos_e_mtr():
    assert regras.validar_nfe("1" * 44) == "1" * 44
    for invalida in ["1" * 43, "1" * 45, "a" * 44, ""]:
        with pytest.raises(ErroNegocio):
            regras.validar_nfe(invalida)
    # MTR: o documento não define formato; só é obrigatório (DECISOES D-05b, revisão).
    assert regras.validar_mtr(" mtr 1/2026 ") == "mtr 1/2026"
    assert regras.validar_mtr("x" * 100) == "x" * 100
    for invalido in ("", "   ", None, "x" * 101):
        with pytest.raises(ErroNegocio):
            regras.validar_mtr(invalido)


# ------------------------------------------------------------------ RN-03
def test_origem_importada_inelegivel():
    assert regras.origem_inelegivel("importada")
    assert not regras.origem_inelegivel("nacional")


# ------------------------------------------------------------------ RN-05
def test_divergencia_dentro_da_tolerancia_homologa_declarado():
    assert regras.peso_para_homologar(1000, 1050, Decimal("5"), None) == 1000  # exatamente 5%
    assert regras.peso_para_homologar(1000, 960, Decimal("5"), None) == 1000


def test_divergencia_acima_exige_justificativa_e_menor_peso():
    with pytest.raises(ErroNegocio) as e:
        regras.peso_para_homologar(1000, 1051, Decimal("5"), "  ")
    assert e.value.regra == "RN-05"
    assert regras.peso_para_homologar(1000, 1100, Decimal("5"), "balança aferida") == 1000
    assert regras.peso_para_homologar(1000, 800, Decimal("5"), "balança aferida") == 800


def test_peso_confirmado_obrigatorio():
    with pytest.raises(ErroNegocio):
        regras.peso_para_homologar(1000, 0, Decimal("5"), None)


def test_motivo_rejeicao_minimo_10():
    with pytest.raises(ErroNegocio):
        regras.validar_motivo_rejeicao("curto     ")
    assert regras.validar_motivo_rejeicao("  dez chars!  ") == "dez chars!"


# ------------------------------------------------------------------ RN-06 máquina de estados
PERMITIDAS = {
    ("Rascunho", "Submetido", "cooperativa"), ("Submetido", "Em verificação", "verificador"),
    ("Em verificação", "Homologado", "verificador"), ("Em verificação", "Rejeitado", "verificador"),
    ("Em verificação", "Rejeitado", "sistema"), ("Homologado", "Publicado", "cooperativa"),
    ("Publicado", "Reservado", "empresa"), ("Reservado", "Publicado", "cooperativa"),
    ("Reservado", "Publicado", "sistema"), ("Reservado", "Pago", "cooperativa"), ("Pago", "Certificado", "sistema"),
    ("Certificado", "Homologado", "gestora"), ("Publicado", "Homologado", "cooperativa"),
}
ATORES = ["cooperativa", "verificador", "empresa", "gestora", "sistema", "admin"]


def test_maquina_de_estados_exaustiva():
    """Para todo par (de, para, ator), só as transições da Seção 6.1 são aceitas."""
    for de in regras.ESTADOS:
        for para in regras.ESTADOS:
            for ator in ATORES:
                esperado = (de, para, ator) in PERMITIDAS
                assert regras.transicao_permitida(de, para, ator) == esperado, (de, para, ator)
                if not esperado:
                    with pytest.raises(ErroNegocio):
                        regras.validar_transicao(de, para, ator)


def test_rejeitado_e_final():
    assert not any(regras.transicao_permitida("Rejeitado", p, a) for p in regras.ESTADOS for a in ATORES)


# ------------------------------------------------------------------ RN-07, RN-08, RN-10
def test_periodo_ano_civil_da_venda():
    assert regras.periodo_apuracao(date(2025, 12, 31)) == 2025
    assert regras.periodo_apuracao("2026-01-01") == 2026


def test_valor_total_arredonda_duas_casas():
    assert regras.valor_total(1_000_000, 210) == 210_000     # 1000 kg × R$ 2,10
    assert regras.valor_total(1_005, 5) == 5                 # 1,005 kg × R$ 0,05 = 0,05025 -> R$ 0,05
    assert regras.valor_total(333, 150) == 50                # 0,333 × 1,50 = 0,4995 -> R$ 0,50 (meio para cima)
    with pytest.raises(ErroNegocio):
        regras.valor_total(1000, 0)


def test_situacao_meta():
    s = regras.situacao_meta(1000, 999)
    assert not s["cumprida"] and s["saldo_g"] == 1 and s["excedente_g"] == 0
    s = regras.situacao_meta(1000, 1000)
    assert s["cumprida"] and s["percentual"] == Decimal("100.0")
    s = regras.situacao_meta(1000, 1500)
    assert s["cumprida"] and s["excedente_g"] == 500 and s["saldo_g"] == 0


def test_pagamento_divergente_exige_justificativa():
    assert regras.validar_justificativa_pagamento(100, 100, None) is True
    with pytest.raises(ErroNegocio):
        regras.validar_justificativa_pagamento(90, 100, "")
    assert regras.validar_justificativa_pagamento(90, 100, "desconto") is False
    with pytest.raises(ErroNegocio):
        regras.validar_justificativa_pagamento(0, 100, "x")


def test_motivo_cancelamento():
    with pytest.raises(ErroNegocio):
        regras.validar_motivo_cancelamento(" ")
    assert regras.validar_motivo_cancelamento(" ok ") == "ok"


# ------------------------------------------------------------------ RN-12
def test_pode_ver_lote():
    lote = {"cooperativa_id": 1, "estado": "Rascunho"}
    assert regras.pode_ver_lote({"perfil": "gestora", "organizacao_id": 9}, lote)
    assert regras.pode_ver_lote({"perfil": "admin", "organizacao_id": None}, lote)
    assert regras.pode_ver_lote({"perfil": "operador", "organizacao_id": 1}, lote)
    assert not regras.pode_ver_lote({"perfil": "operador", "organizacao_id": 2}, lote)
    assert not regras.pode_ver_lote({"perfil": "empresa", "organizacao_id": 1}, lote)
    assert not regras.pode_ver_lote({"perfil": "verificador", "organizacao_id": None}, lote)
    assert regras.pode_ver_lote({"perfil": "verificador", "organizacao_id": None}, dict(lote, estado="Submetido"))
