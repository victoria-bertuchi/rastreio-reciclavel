"""Painéis e relatórios (RF-32 a RF-36)."""
import csv
import io
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from .. import relogio
from ..db import todos, um
from ..dominio import regras
from . import parametros
from .acesso import exigir_perfil, negar


# RF-32: soma só comprovantes válidos (cancelado sai da soma). RN-07: por ano. RN-10: meta cumprida e excedente.
def painel_empresa(con, usuario, ano=None):
    """RF-32 / RN-07 / RN-10: meta × massa certificada (comprovantes válidos) por material e ano."""
    exigir_perfil(con, usuario, "empresa", recurso="painel.empresa")
    empresa_id = usuario["organizacao_id"]
    certificado = defaultdict(int)
    for r in todos(con, "SELECT material_id, periodo, SUM(massa_liquida_g) AS massa FROM comprovante "
                        "WHERE empresa_id = ? AND status = 'valido' GROUP BY material_id, periodo", (empresa_id,)):
        certificado[(r["material_id"], r["periodo"])] = r["massa"]
    linhas = []
    metas = todos(con, "SELECT mt.*, m.nome AS material_nome FROM meta mt JOIN material m ON m.id = mt.material_id "
                       "WHERE mt.empresa_id = ? " + ("AND mt.ano = ? " if ano else "") + "ORDER BY mt.ano DESC, m.nome",
                  (empresa_id, ano) if ano else (empresa_id,))
    chaves_meta = set()
    for mt in metas:
        chaves_meta.add((mt["material_id"], mt["ano"]))
        sit = regras.situacao_meta(mt["massa_alvo_g"], certificado[(mt["material_id"], mt["ano"])])
        linhas.append(dict(sit, ano=mt["ano"], material_nome=mt["material_nome"], tem_meta=True))
    # Massa certificada sem meta cadastrada também é exibida (sem percentual).
    for (material_id, periodo), massa in certificado.items():
        if (material_id, periodo) in chaves_meta or (ano and periodo != ano):
            continue
        nome = um(con, "SELECT nome FROM material WHERE id = ?", (material_id,))["nome"]
        linhas.append({"ano": periodo, "material_nome": nome, "massa_alvo_g": None, "massa_certificada_g": massa,
                       "percentual": None, "saldo_g": None, "excedente_g": None, "cumprida": None, "tem_meta": False})
    linhas.sort(key=lambda x: (-x["ano"], x["material_nome"]))
    return linhas


# RF-33: massa por estado, valores a receber e recebidos por mês (DECISOES D-21).
def painel_cooperativa(con, usuario):
    """RF-33: massa por estado; valores a receber e recebidos por mês. Totais coincidem com os lotes."""
    exigir_perfil(con, usuario, "operador", recurso="painel.cooperativa")
    coop = usuario["organizacao_id"]
    por_estado = {e: {"quantidade": 0, "massa_g": 0} for e in regras.ESTADOS}
    for r in todos(con, "SELECT estado, COUNT(*) AS n, SUM(COALESCE(peso_homologado_g, peso_liquido_g)) AS massa "
                        "FROM lote WHERE cooperativa_id = ? GROUP BY estado", (coop,)):
        por_estado[r["estado"]] = {"quantidade": r["n"], "massa_g": r["massa"] or 0}
    a_receber = um(con, "SELECT COUNT(*) AS n, COALESCE(SUM(r.valor_total_centavos), 0) AS total FROM reserva r "
                        "JOIN lote l ON l.id = r.lote_id WHERE l.cooperativa_id = ? AND r.estado IN ('pendente', 'aceita')",
                   (coop,))
    recebidos = []
    linhas = todos(con, "SELECT r.pagamento_confirmado_em AS quando, r.valor_total_centavos AS valor FROM reserva r "
                        "JOIN lote l ON l.id = r.lote_id WHERE l.cooperativa_id = ? AND r.estado = 'concluida'", (coop,))
    meses = defaultdict(lambda: {"quantidade": 0, "total_centavos": 0})
    for r in linhas:
        local = relogio.para_local(r["quando"])
        chave = local.strftime("%Y-%m")
        meses[chave]["quantidade"] += 1
        meses[chave]["total_centavos"] += r["valor"]
    for chave in sorted(meses, reverse=True):
        a, m = chave.split("-")
        recebidos.append(dict(meses[chave], mes=f"{m}/{a}"))
    return {"por_estado": por_estado, "a_receber": dict(a_receber), "recebidos": recebidos}


def _filtro_periodo(de, ate, coluna):
    where, params = [], []
    if de:
        where.append(f"{coluna} >= ?")
        params.append(regras.ler_data_br(de, "a data inicial").isoformat())
    if ate:
        where.append(f"{coluna} <= ?")
        params.append(regras.ler_data_br(ate, "a data final").isoformat())
    return where, params


# RF-34: totais por município, material, cooperativa e empresa; tempo médio de verificação; filtro por período.
def painel_gestora(con, usuario, de=None, ate=None):
    """RF-34: totais certificados por município, material, cooperativa e empresa; tempo médio de verificação.

    O período filtra pela data da venda do lote (DECISOES D-22).
    """
    exigir_perfil(con, usuario, "gestora", "admin", recurso="painel.gestora")
    where, params = _filtro_periodo(de, ate, "l.data_venda")
    where.append("cp.status = 'valido'")
    base = (" FROM comprovante cp JOIN lote l ON l.id = cp.lote_id JOIN organizacao c ON c.id = l.cooperativa_id "
            "JOIN organizacao e ON e.id = cp.empresa_id JOIN material m ON m.id = cp.material_id WHERE "
            + " AND ".join(where))
    totais = {}
    for nome, coluna in (("municipio", "c.municipio || '/' || c.uf"), ("material", "m.nome"),
                         ("cooperativa", "c.razao_social"), ("empresa", "e.razao_social")):
        totais[nome] = todos(con, f"SELECT {coluna} AS chave, COUNT(*) AS quantidade, SUM(cp.massa_liquida_g) AS massa_g, "
                                  f"SUM(cp.valor_centavos) AS valor_centavos{base} GROUP BY {coluna} ORDER BY massa_g DESC",
                             params)
    w2, p2 = _filtro_periodo(de, ate, "data_venda")
    w2 += ["decidido_em IS NOT NULL", "submetido_em IS NOT NULL"]
    tempos = todos(con, "SELECT submetido_em, decidido_em FROM lote WHERE " + " AND ".join(w2), p2)
    media_horas = None
    if tempos:
        segundos = [(relogio.de_iso(t["decidido_em"]) - relogio.de_iso(t["submetido_em"])).total_seconds()
                    for t in tempos]
        media_horas = (Decimal(sum(segundos)) / len(segundos) / 3600).quantize(Decimal("0.1"), ROUND_HALF_UP)
    w3, p3 = _filtro_periodo(de, ate, "data_venda")
    por_estado = todos(con, "SELECT estado, COUNT(*) AS n FROM lote" + (" WHERE " + " AND ".join(w3) if w3 else "")
                       + " GROUP BY estado", p3)
    return {"totais": totais, "tempo_medio_verificacao_horas": media_horas, "lotes_verificados": len(tempos),
            "por_estado": {r["estado"]: r["n"] for r in por_estado}}


# RF-35: estimativa com fatores de PAR-09, com aviso de estimativa e fonte (ilustrativa).
def emissoes_evitadas(con, usuario):
    """RF-35: estimativa por material usando PAR-09 (fatores ILUSTRATIVOS)."""
    fatores = parametros.obter(con, "PAR-09")
    if usuario["perfil"] == "empresa":
        filtro, params = "AND cp.empresa_id = ?", (usuario["organizacao_id"],)
    elif usuario["perfil"] == "operador":
        filtro, params = "AND l.cooperativa_id = ?", (usuario["organizacao_id"],)
    elif usuario["perfil"] in ("gestora", "admin"):
        filtro, params = "", ()
    else:
        negar(con, usuario, "painel.emissoes")
    linhas = todos(con, "SELECT m.nome, SUM(cp.massa_liquida_g) AS massa_g FROM comprovante cp "
                        "JOIN material m ON m.id = cp.material_id JOIN lote l ON l.id = cp.lote_id "
                        f"WHERE cp.status = 'valido' {filtro} GROUP BY m.nome ORDER BY m.nome", params)
    resultado = []
    for r in linhas:
        fator = fatores.get(r["nome"])
        estimativa = None if fator is None else (Decimal(r["massa_g"]) / 1000 * fator).quantize(Decimal("0.01"))
        resultado.append({"material": r["nome"], "massa_g": r["massa_g"], "fator": fator, "kg_co2e": estimativa})
    return resultado


# ---------------------------------------------------------------------------
# CSV (RF-36): UTF-8, separador configurável, respeita RN-12
# ---------------------------------------------------------------------------
SEPARADORES = {"ponto-e-virgula": ";", "virgula": ",", "tab": "\t"}


# RF-36: CSV em UTF-8 com separador configurável (DECISOES D-23).
def gerar_csv(cabecalho, linhas, separador=";"):
    if separador not in SEPARADORES.values():
        separador = ";"
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=separador, lineterminator="\r\n")
    escritor.writerow(cabecalho)
    for linha in linhas:
        escritor.writerow(["" if v is None else v for v in linha])
    return "﻿" + saida.getvalue()  # BOM UTF-8 para abrir corretamente em planilhas (DECISOES D-23)


def _kg_csv(g):
    return "" if g is None else regras.formatar_kg(g).replace(" kg", "")


def _brl_csv(c):
    return "" if c is None else regras.formatar_brl(c).replace("R$ ", "")


# RF-36 / RN-12: reaproveita a listagem, que já filtra pela organização.
def csv_lotes(con, usuario, filtros, separador):
    from .lotes import listar
    linhas, total = listar(con, usuario, filtros, pagina=1, por_pagina=1_000_000)
    cab = ["ID", "Estado", "Data da venda", "Material", "Cooperativa", "Destinatário", "Peso bruto (kg)",
           "Rejeito (kg)", "Peso líquido (kg)", "Peso homologado (kg)", "Preço por kg (R$)", "Origem", "NF-e", "MTR"]
    dados = [[l["id"], l["estado"], regras.formatar_data(l["data_venda"]), l["material_nome"], l["cooperativa_nome"],
              l["destinatario_nome"], _kg_csv(l["peso_bruto_g"]), _kg_csv(l["rejeito_g"]), _kg_csv(l["peso_liquido_g"]),
              _kg_csv(l["peso_homologado_g"]), _brl_csv(l["preco_kg_centavos"]), l["origem"], l["nfe"], l["mtr"]]
             for l in linhas]
    return gerar_csv(cab, dados, separador)


def csv_comprovantes(con, usuario, separador):
    from .comercio import listar_comprovantes
    linhas = listar_comprovantes(con, usuario)
    cab = ["ID", "Situação", "Empresa", "Lote", "Material", "Massa líquida (kg)", "Período", "Valor (R$)",
           "Emitido em", "Hash SHA-256"]
    dados = [[c["id"], c["status"], c["empresa_nome"], c["lote_id"], c["material_nome"], _kg_csv(c["massa_liquida_g"]),
              c["periodo"], _brl_csv(c["valor_centavos"]), relogio.formatar_data_hora(c["emitido_em"]), c["hash"]]
             for c in linhas]
    return gerar_csv(cab, dados, separador)


def csv_painel_gestora(con, usuario, de, ate, separador):
    painel = painel_gestora(con, usuario, de, ate)
    dados = []
    for dimensao, linhas in painel["totais"].items():
        for l in linhas:
            dados.append([dimensao, l["chave"], l["quantidade"], _kg_csv(l["massa_g"]), _brl_csv(l["valor_centavos"])])
    return gerar_csv(["Dimensão", "Chave", "Comprovantes", "Massa certificada (kg)", "Valor (R$)"], dados, separador)
