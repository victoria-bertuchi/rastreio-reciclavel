"""Regras de negócio puras (RN-01 a RN-14) e validações de formato.

Todas as funções aqui são determinísticas e não acessam banco de dados, o que permite
testá-las isoladamente (RNF-08). Pesos em gramas (int), dinheiro em centavos (int).
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .erros import ErroNegocio

# ---------------------------------------------------------------------------
# Estados do lote e máquina de estados (Seção 6.1 / RN-06)
# ---------------------------------------------------------------------------
# RN-06 / Seção 6.1: nomes dos nove estados do ciclo de vida do lote.
RASCUNHO = "Rascunho"
SUBMETIDO = "Submetido"
EM_VERIFICACAO = "Em verificação"
HOMOLOGADO = "Homologado"
REJEITADO = "Rejeitado"
PUBLICADO = "Publicado"
RESERVADO = "Reservado"
PAGO = "Pago"
CERTIFICADO = "Certificado"

ESTADOS = [RASCUNHO, SUBMETIDO, EM_VERIFICACAO, HOMOLOGADO, REJEITADO,
           PUBLICADO, RESERVADO, PAGO, CERTIFICADO]

# Atores que podem executar cada transição. "sistema" = ação automática.
# RN-06: tabela fechada de transições. Qualquer par (de, para) fora desta tabela é proibido.
# Cada transição lista quem pode executá-la, exatamente como na coluna "Quem / quando" da Seção 6.1.
TRANSICOES = {
    (RASCUNHO, SUBMETIDO): {"cooperativa"},
    (SUBMETIDO, EM_VERIFICACAO): {"verificador"},
    (EM_VERIFICACAO, HOMOLOGADO): {"verificador"},
    (EM_VERIFICACAO, REJEITADO): {"verificador", "sistema"},
    (HOMOLOGADO, PUBLICADO): {"cooperativa"},
    (PUBLICADO, RESERVADO): {"empresa"},
    (RESERVADO, PUBLICADO): {"cooperativa", "sistema"},
    (RESERVADO, PAGO): {"cooperativa"},
    # Pago -> Certificado é automático: o sistema faz logo após a confirmação (RF-27).
    (PAGO, CERTIFICADO): {"sistema"},
    # RN-14: cancelamento do comprovante pela Gestora devolve o lote a Homologado.
    (CERTIFICADO, HOMOLOGADO): {"gestora"},
    # Nota da Seção 6.1: lote Publicado pode ser despublicado pela Cooperativa.
    (PUBLICADO, HOMOLOGADO): {"cooperativa"},
}

# Seção 6.1: "Rejeitado é estado final" (não aparece como origem em TRANSICOES).
ESTADOS_FINAIS = {REJEITADO}
# RN-11: a partir de Homologado (exceto Rejeitado, que nunca passa por Homologado)
ESTADOS_IMUTAVEIS = {HOMOLOGADO, PUBLICADO, RESERVADO, PAGO, CERTIFICADO}


def transicao_permitida(de, para, ator):
    return ator in TRANSICOES.get((de, para), set())


# RN-06: usado por toda mudança de estado do sistema (ver servicos/lotes.py::mudar_estado).
def validar_transicao(de, para, ator):
    """RN-06: nenhuma transição fora da Seção 6.1 é permitida."""
    if (de, para) not in TRANSICOES:
        raise ErroNegocio(f"Transição de '{de}' para '{para}' não é permitida.", regra="RN-06")
    if ator not in TRANSICOES[(de, para)]:
        raise ErroNegocio(
            f"A transição de '{de}' para '{para}' não pode ser feita por este perfil.", regra="RN-06")


# ---------------------------------------------------------------------------
# CNPJ (RF-03 / RF-04)
# ---------------------------------------------------------------------------
def somente_digitos(texto):
    return re.sub(r"\D", "", texto or "")


def _dv_cnpj(base):
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos = pesos[-len(base):]
    soma = sum(int(d) * p for d, p in zip(base, pesos))
    resto = soma % 11
    return "0" if resto < 2 else str(11 - resto)


# RF-03 / RF-04: CNPJ com dígitos verificadores válidos (algoritmo módulo 11).
def cnpj_valido(cnpj):
    numeros = somente_digitos(cnpj)
    if len(numeros) != 14 or numeros == numeros[0] * 14:
        return False
    dv1 = _dv_cnpj(numeros[:12])
    dv2 = _dv_cnpj(numeros[:12] + dv1)
    return numeros[12:] == dv1 + dv2


def gerar_cnpj(base12):
    """Completa 12 dígitos com os dígitos verificadores (usado para dados fictícios)."""
    dv1 = _dv_cnpj(base12)
    return base12 + dv1 + _dv_cnpj(base12 + dv1)


def formatar_cnpj(cnpj):
    n = somente_digitos(cnpj)
    if len(n) != 14:
        return cnpj
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


# ---------------------------------------------------------------------------
# Conversões de número no padrão brasileiro (RNF-12)
# ---------------------------------------------------------------------------
# RNF-12: leitura de números no padrão brasileiro (vírgula decimal, ponto de milhar).
def _decimal_br(texto, nome_campo):
    if texto is None or str(texto).strip() == "":
        raise ErroNegocio(f"Informe {nome_campo}.", campo=nome_campo)
    s = str(texto).strip().replace(" ", "")
    if "," in s:  # formato brasileiro: 1.234,56
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):  # "2.000" em pt-BR é dois mil (DECISOES D-29)
        s = s.replace(".", "")
    try:
        valor = Decimal(s)
    except InvalidOperation:
        raise ErroNegocio(f"{nome_campo.capitalize()} deve ser um número (ex.: 1234,56).", campo=nome_campo)
    if not valor.is_finite():
        raise ErroNegocio(f"{nome_campo.capitalize()} deve ser um número (ex.: 1234,56).", campo=nome_campo)
    return valor


def kg_para_gramas(texto, nome_campo="o peso"):
    valor = _decimal_br(texto, nome_campo)
    if valor.as_tuple().exponent < -3:
        raise ErroNegocio(f"{nome_campo.capitalize()} aceita no máximo 3 casas decimais.", campo=nome_campo)
    return int((valor * 1000).to_integral_value())


def reais_para_centavos(texto, nome_campo="o valor"):
    valor = _decimal_br(texto, nome_campo)
    if valor.as_tuple().exponent < -2:
        raise ErroNegocio(f"{nome_campo.capitalize()} aceita no máximo 2 casas decimais.", campo=nome_campo)
    return int((valor * 100).to_integral_value())


# RNF-12: exibição no padrão brasileiro (1.234,567 kg; R$ 1.234,56; dd/mm/aaaa).
def formatar_kg(gramas):
    if gramas is None:
        return "—"
    valor = Decimal(gramas) / 1000
    texto = f"{valor:,.3f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return texto + " kg"


def formatar_brl(centavos):
    if centavos is None:
        return "—"
    valor = Decimal(centavos) / 100
    texto = f"{abs(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-R$ " if valor < 0 else "R$ ") + texto


def formatar_data(iso):
    """AAAA-MM-DD -> dd/mm/aaaa."""
    if not iso:
        return "—"
    a, m, d = iso[:10].split("-")
    return f"{d}/{m}/{a}"


# RNF-12 / Seção 5.2: datas no formato dd/mm/aaaa.
def data_para_campo(valor):
    """Seção 5.2 / RNF-12: valor de campo de data sempre em dd/mm/aaaa (aceita AAAA-MM-DD ou dd/mm/aaaa)."""
    if not valor:
        return ""
    s = str(valor).strip()
    return formatar_data(s) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else s


def ler_data_br(texto, nome_campo="a data"):
    """Aceita dd/mm/aaaa ou AAAA-MM-DD (campo <input type=date>)."""
    if not texto or not str(texto).strip():
        raise ErroNegocio(f"Informe {nome_campo}.", campo=nome_campo)
    s = str(texto).strip()
    try:
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", s):
            d, m, a = s.split("/")
            return date(int(a), int(m), int(d))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return date.fromisoformat(s)
    except ValueError:
        pass
    raise ErroNegocio(f"{nome_campo.capitalize()} deve estar no formato dd/mm/aaaa.", campo=nome_campo)


# ---------------------------------------------------------------------------
# Lote: validações de cadastro (RF-09), peso (RN-04), unicidade (RN-02)
# ---------------------------------------------------------------------------
# RF-09 / RN-02: NF-e com 44 dígitos numéricos (DECISOES D-05b).
def validar_nfe(nfe):
    n = somente_digitos(nfe)
    if len(n) != 44 or n != (nfe or "").strip().replace(" ", ""):
        raise ErroNegocio("O número da NF-e deve ter exatamente 44 dígitos numéricos.", campo="nfe")
    return n


# RF-09: formato do MTR não definido no documento; adotado 1 a 30 caracteres (DECISOES D-05b).
def validar_mtr(mtr):
    m = (mtr or "").strip()
    if not m:
        raise ErroNegocio("Informe o número do MTR.", campo="mtr")
    if len(m) > 100:  # limite técnico de armazenamento, não regra de negócio (DECISOES D-05b)
        raise ErroNegocio("O número do MTR deve ter no máximo 100 caracteres.", campo="mtr")
    return m


# RF-09: "Data da venda não pode ser futura".
def validar_data_venda(data_venda, hoje):
    if data_venda > hoje:
        raise ErroNegocio("A data da venda não pode ser futura.", campo="data_venda")


# RN-04 / RF-10: cálculo do peso líquido.
def peso_liquido(peso_bruto_g, rejeito_g):
    """RN-04: peso líquido = peso bruto − rejeito."""
    return peso_bruto_g - rejeito_g


def validar_pesos(peso_bruto_g, rejeito_g):
    if peso_bruto_g <= 0:
        raise ErroNegocio("O peso bruto deve ser maior que zero.", campo="peso_bruto")
    if rejeito_g < 0:
        raise ErroNegocio("O rejeito não pode ser negativo.", campo="rejeito")
    if rejeito_g > peso_bruto_g:
        raise ErroNegocio("O rejeito não pode ser maior que o peso bruto.", campo="rejeito")


# RN-04 / RF-10: rejeito acima de PAR-01 % bloqueia a submissão (limite inclusivo, DECISOES D-06b).
def rejeito_excede_limite(peso_bruto_g, rejeito_g, par01_percentual):
    """RN-04: True se o rejeito passar de PAR-01 % do peso bruto (exatamente PAR-01 % é aceito)."""
    return Decimal(rejeito_g) * 100 > Decimal(str(par01_percentual)) * Decimal(peso_bruto_g)


def validar_rejeito_para_submissao(peso_bruto_g, rejeito_g, par01_percentual):
    if rejeito_excede_limite(peso_bruto_g, rejeito_g, par01_percentual):
        perc = (Decimal(rejeito_g) * 100 / Decimal(peso_bruto_g)).quantize(Decimal("0.01"))
        raise ErroNegocio(
            f"O rejeito ({str(perc).replace('.', ',')}% do peso bruto) passa do limite de "
            f"{str(par01_percentual).replace('.', ',')}%. Corrija o peso bruto ou o rejeito antes de submeter.",
            campo="rejeito", regra="RN-04")


# RN-03 / RF-13: origem importada é inelegível.
def origem_inelegivel(origem):
    """RN-03: lote de origem importada é inelegível."""
    return origem == "importada"


# ---------------------------------------------------------------------------
# Verificação (RN-05)
# ---------------------------------------------------------------------------
# RN-05: divergência entre peso confirmado e declarado acima de PAR-02 %.
def divergencia_excede(peso_declarado_g, peso_confirmado_g, par02_percentual):
    """True se |confirmado − declarado| / declarado > PAR-02 %."""
    return (Decimal(abs(peso_confirmado_g - peso_declarado_g)) * 100
            > Decimal(str(par02_percentual)) * Decimal(peso_declarado_g))


# RN-05 / RF-20: escolhe o peso líquido homologado (DECISOES D-10 e D-11).
def peso_para_homologar(peso_declarado_g, peso_confirmado_g, par02_percentual, justificativa):
    """RN-05. Retorna o peso líquido homologado.

    Dentro da tolerância: homologa com o peso declarado (DECISOES D-11).
    Acima da tolerância: só com justificativa e com o menor dos dois pesos.
    """
    if peso_confirmado_g is None or peso_confirmado_g <= 0:
        raise ErroNegocio("Informe o peso confirmado (maior que zero).", campo="peso_confirmado")
    if divergencia_excede(peso_declarado_g, peso_confirmado_g, par02_percentual):
        if not (justificativa or "").strip():
            raise ErroNegocio(
                f"O peso confirmado diverge mais de {str(par02_percentual).replace('.', ',')}% do declarado. "
                "Informe uma justificativa para homologar (será usado o menor dos dois pesos) ou rejeite o lote.",
                campo="justificativa", regra="RN-05")
        return min(peso_declarado_g, peso_confirmado_g)
    return peso_declarado_g


MOTIVO_MINIMO = 10


# RF-20: rejeição exige motivo com no mínimo 10 caracteres.
def validar_motivo_rejeicao(motivo):
    """RF-20: rejeição exige motivo com no mínimo 10 caracteres."""
    if len((motivo or "").strip()) < MOTIVO_MINIMO:
        raise ErroNegocio(f"O motivo da rejeição deve ter no mínimo {MOTIVO_MINIMO} caracteres.", campo="motivo")
    return motivo.strip()


# ---------------------------------------------------------------------------
# Comercialização (RN-07, RN-08, RN-09, RN-10)
# ---------------------------------------------------------------------------
# RN-07: período de apuração = ano civil da data da venda.
def periodo_apuracao(data_venda):
    """RN-07: ano civil da data da venda."""
    return data_venda.year if isinstance(data_venda, date) else int(str(data_venda)[:4])


# RN-08 / RF-21: preço por kg maior que zero.
def validar_preco(preco_kg_centavos):
    if preco_kg_centavos is None or preco_kg_centavos <= 0:
        raise ErroNegocio("O preço por kg deve ser maior que zero.", campo="preco", regra="RN-08")


# RN-08: compra do lote inteiro; valor = peso × preço, arredondado a 2 casas (DECISOES D-14).
def valor_total(peso_liquido_g, preco_kg_centavos):
    """RN-08: peso líquido (kg) × preço por kg, arredondado a duas casas (meio para cima)."""
    validar_preco(preco_kg_centavos)
    valor = (Decimal(peso_liquido_g) / 1000) * Decimal(preco_kg_centavos)
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# RN-10 / RF-32: percentual, saldo, excedente e meta cumprida (>= 100%).
def situacao_meta(massa_alvo_g, massa_certificada_g):
    """RN-10: meta cumprida quando certificado ≥ 100% da meta. Excedente registrado, não transferível."""
    percentual = (Decimal(massa_certificada_g) * 100 / Decimal(massa_alvo_g)) if massa_alvo_g else Decimal(0)
    return {
        "massa_alvo_g": massa_alvo_g,
        "massa_certificada_g": massa_certificada_g,
        "percentual": percentual.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
        "saldo_g": max(massa_alvo_g - massa_certificada_g, 0),
        "excedente_g": max(massa_certificada_g - massa_alvo_g, 0),
        "cumprida": massa_certificada_g >= massa_alvo_g,
    }


# RF-26: valor diferente do total exige justificativa (DECISOES D-18).
def validar_justificativa_pagamento(valor_informado_c, valor_total_c, justificativa):
    """RF-26: valor diferente do total exige justificativa. Retorna True se o valor confere."""
    if valor_informado_c is None or valor_informado_c <= 0:
        raise ErroNegocio("Informe o valor pago (maior que zero).", campo="valor")
    if valor_informado_c != valor_total_c:
        if not (justificativa or "").strip():
            raise ErroNegocio("O valor informado é diferente do total do lote. Informe uma justificativa.",
                              campo="justificativa")
        return False
    return True


# RN-14 / RF-31: cancelamento de comprovante exige motivo.
def validar_motivo_cancelamento(motivo):
    """RN-14: cancelamento exige motivo."""
    if not (motivo or "").strip():
        raise ErroNegocio("Informe o motivo do cancelamento.", campo="motivo", regra="RN-14")
    return motivo.strip()


# ---------------------------------------------------------------------------
# Visibilidade (RN-12)
# ---------------------------------------------------------------------------
PERFIS_GLOBAIS = {"gestora", "admin"}


# RN-12: visibilidade do detalhe completo de um lote (DECISOES D-12 para o Verificador).
def pode_ver_lote(usuario, lote):
    """RN-12 para a tela de detalhe completo de um lote (com dados internos).

    A vitrine pública interna é tratada à parte (sem NF-e/MTR).
    """
    if usuario["perfil"] in PERFIS_GLOBAIS:
        return True
    if usuario["perfil"] == "operador":
        return usuario["organizacao_id"] == lote["cooperativa_id"]
    if usuario["perfil"] == "verificador":
        # DECISOES D-12: o Verificador não tem organização; vê os lotes que já entraram em verificação.
        return lote["estado"] not in (RASCUNHO,)
    return False
