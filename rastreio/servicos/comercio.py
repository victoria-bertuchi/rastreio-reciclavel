"""Comercialização e certificação (RF-21 a RF-31, RN-02, RN-07 a RN-10, RN-14, RNF-03)."""
import hashlib
import json
import secrets
import sqlite3
from datetime import timedelta

from .. import relogio
from ..db import transacao, um, todos
from ..dominio import regras
from ..dominio.erros import ErroNegocio, NaoEncontrado
from . import auditoria, notificacoes, parametros
from .acesso import exigir_perfil, negar
from .lotes import mudar_estado, notificar_cooperativa, obter_lote

# Seção 2.3 / RN-10 / RF-27: aviso de simulação exibido no comprovante e nas telas.
AVISO_SIMULACAO = ("SIMULAÇÃO ACADÊMICA: este comprovante não tem valor jurídico e não é um Certificado de "
                   "Crédito de Reciclagem de Logística Reversa (CCRLR) real. Os dados são fictícios.")


# ---------------------------------------------------------------------------
# Publicação (RF-21)
# ---------------------------------------------------------------------------
def _lote_da_cooperativa(con, usuario, lote_id):
    exigir_perfil(con, usuario, "operador", recurso="lote.comercio")
    lote = obter_lote(con, lote_id)
    if lote["cooperativa_id"] != usuario["organizacao_id"]:
        negar(con, usuario, f"lote:{lote_id}")
    return lote


# RF-21: publicar lote homologado com preço por kg maior que zero (Homologado -> Publicado).
def publicar(con, usuario, lote_id, preco_kg):
    with transacao(con):
        lote = _lote_da_cooperativa(con, usuario, lote_id)
        preco = regras.reais_para_centavos(preco_kg, "o preço por kg")
        regras.validar_preco(preco)
        return mudar_estado(con, lote, regras.PUBLICADO, "cooperativa", usuario["id"],
                            {"preco_kg_centavos": preco}, acao="lote.publicar")


# RF-21 / nota da Seção 6.1: despublicar (Publicado -> Homologado).
def despublicar(con, usuario, lote_id):
    with transacao(con):
        lote = _lote_da_cooperativa(con, usuario, lote_id)
        return mudar_estado(con, lote, regras.HOMOLOGADO, "cooperativa", usuario["id"], {}, acao="lote.despublicar")


# ---------------------------------------------------------------------------
# Vitrine (RF-22): somente Publicados, sem NF-e/MTR nem dados internos.
# ---------------------------------------------------------------------------
# RF-22 / RN-12: a vitrine não expõe NF-e, MTR nem outros dados internos (DECISOES D-33).
CAMPOS_VITRINE = ("l.id, l.material_id, m.nome AS material_nome, l.peso_homologado_g, l.preco_kg_centavos, "
                  "l.data_venda, c.id AS cooperativa_id, c.razao_social AS cooperativa_nome, "
                  "c.municipio AS cooperativa_municipio, c.uf AS cooperativa_uf")
ORDENACOES = {
    "preco": "l.preco_kg_centavos ASC, l.id",
    "preco_desc": "l.preco_kg_centavos DESC, l.id",
    "massa_desc": "l.peso_homologado_g DESC, l.id",
    "massa": "l.peso_homologado_g ASC, l.id",
    "recentes": "l.data_venda DESC, l.id DESC",
}


# RF-22: vitrine com filtros (material, município, faixa de preço, cooperativa) e ordenação.
def vitrine(con, usuario, filtros=None, pagina=1):
    exigir_perfil(con, usuario, "empresa", "gestora", "admin", "operador", recurso="vitrine")
    filtros = filtros or {}
    where, params = ["l.estado = 'Publicado'"], []
    if filtros.get("material_id"):
        where.append("l.material_id = ?")
        params.append(int(filtros["material_id"]))
    if filtros.get("municipio"):
        where.append("lower(c.municipio) = lower(?)")
        params.append(filtros["municipio"].strip())
    if filtros.get("cooperativa_id"):
        where.append("c.id = ?")
        params.append(int(filtros["cooperativa_id"]))
    for chave, op in (("preco_min", ">="), ("preco_max", "<=")):
        if filtros.get(chave):
            where.append(f"l.preco_kg_centavos {op} ?")
            params.append(regras.reais_para_centavos(filtros[chave], "o preço do filtro"))
    ordem = ORDENACOES.get(filtros.get("ordem"), ORDENACOES["recentes"])
    base = (" FROM lote l JOIN material m ON m.id = l.material_id JOIN organizacao c ON c.id = l.cooperativa_id"
            " WHERE " + " AND ".join(where))
    total = um(con, "SELECT COUNT(*) AS n" + base, params)["n"]
    por_pagina = parametros.obter(con, "PAR-07")
    pagina = max(1, int(pagina or 1))
    linhas = todos(con, f"SELECT {CAMPOS_VITRINE}{base} ORDER BY {ordem} LIMIT ? OFFSET ?",
                   params + [por_pagina, (pagina - 1) * por_pagina])
    return [dict(r, valor_total_centavos=regras.valor_total(r["peso_homologado_g"], r["preco_kg_centavos"]))
            for r in linhas], total


def detalhe_vitrine(con, usuario, lote_id):
    exigir_perfil(con, usuario, "empresa", "gestora", "admin", "operador", recurso="vitrine")
    r = um(con, f"SELECT {CAMPOS_VITRINE} FROM lote l JOIN material m ON m.id = l.material_id "
                "JOIN organizacao c ON c.id = l.cooperativa_id WHERE l.id = ? AND l.estado = 'Publicado'", (lote_id,))
    if r is None:
        raise NaoEncontrado("Este lote não está mais disponível na vitrine.")
    return dict(r, valor_total_centavos=regras.valor_total(r["peso_homologado_g"], r["preco_kg_centavos"]))


def municipios_vitrine(con):
    return [r["municipio"] for r in todos(
        con, "SELECT DISTINCT c.municipio FROM lote l JOIN organizacao c ON c.id = l.cooperativa_id "
             "WHERE l.estado = 'Publicado' AND c.municipio IS NOT NULL ORDER BY 1")]


# ---------------------------------------------------------------------------
# Reservas (RF-23, RF-24, RF-25, RN-09)
# ---------------------------------------------------------------------------
# RF-23 / RN-09: reservar lote (Publicado -> Reservado). Duas reservas simultâneas: só uma tem sucesso.
# RNF-03: tudo na mesma transação; a atualização condicional do estado e o índice único garantem a exclusividade.
def reservar(con, usuario, lote_id):
    """Publicado -> Reservado. Concorrência: só uma reserva simultânea tem sucesso (RF-23, RNF-03)."""
    exigir_perfil(con, usuario, "empresa", recurso="reserva.criar")
    expirar_reservas(con)
    try:
        with transacao(con):
            lote = obter_lote(con, lote_id)
            if lote["estado"] != regras.PUBLICADO:
                raise ErroNegocio("Este lote não está mais disponível: ele já foi reservado por outra empresa "
                                  "ou retirado da vitrine.", regra="RN-09")
            agora = relogio.agora()
            # RF-23 / RN-09: define o prazo de expiração (PAR-03 horas).
            expira = agora + timedelta(hours=parametros.obter(con, "PAR-03"))
            lote = mudar_estado(con, lote, regras.RESERVADO, "empresa", usuario["id"], {}, acao="lote.reservar")
            valor = regras.valor_total(lote["peso_homologado_g"], lote["preco_kg_centavos"])
            cur = con.execute(
                "INSERT INTO reserva (lote_id, empresa_id, criada_em, expira_em, estado, valor_total_centavos) "
                "VALUES (?, ?, ?, ?, 'pendente', ?)",
                (lote_id, usuario["organizacao_id"], agora.isoformat(), expira.isoformat(), valor))
            auditoria.registrar(con, usuario["id"], "reserva.criar", "reserva", cur.lastrowid, None,
                                {"lote_id": lote_id, "empresa_id": usuario["organizacao_id"],
                                 "expira_em": expira.isoformat(), "valor_total_centavos": valor})
            notificar_cooperativa(con, lote, f"Lote nº {lote_id} reservado por {usuario.get('organizacao_nome') or 'uma empresa'}."
                                             f" Aceite ou recuse até {relogio.formatar_data_hora(expira.isoformat())}.")
            return cur.lastrowid
    # RF-23: a outra empresa recebe mensagem clara.
    except sqlite3.IntegrityError:
        raise ErroNegocio("Este lote acabou de ser reservado por outra empresa.", regra="RN-09")


def obter_reserva(con, reserva_id):
    r = um(con, "SELECT * FROM reserva WHERE id = ?", (reserva_id,))
    if r is None:
        raise NaoEncontrado("Reserva não encontrada.")
    return r


def _reserva_da_cooperativa(con, usuario, reserva_id):
    exigir_perfil(con, usuario, "operador", recurso="reserva.cooperativa")
    reserva = obter_reserva(con, reserva_id)
    lote = obter_lote(con, reserva["lote_id"])
    if lote["cooperativa_id"] != usuario["organizacao_id"]:
        negar(con, usuario, f"reserva:{reserva_id}")
    return reserva, lote


def _reserva_da_empresa(con, usuario, reserva_id):
    exigir_perfil(con, usuario, "empresa", recurso="reserva.empresa")
    reserva = obter_reserva(con, reserva_id)
    if reserva["empresa_id"] != usuario["organizacao_id"]:
        negar(con, usuario, f"reserva:{reserva_id}")
    return reserva, obter_lote(con, reserva["lote_id"])


# RF-24: a Cooperativa aceita a reserva (o lote continua Reservado, DECISOES D-16).
def aceitar(con, usuario, reserva_id):
    expirar_reservas(con)
    with transacao(con):
        reserva, lote = _reserva_da_cooperativa(con, usuario, reserva_id)
        if reserva["estado"] != "pendente":
            raise ErroNegocio(f"A reserva está '{reserva['estado']}' e não pode ser aceita.")
        agora = relogio.agora_iso()
        con.execute("UPDATE reserva SET estado = 'aceita', aceita_em = ? WHERE id = ? AND estado = 'pendente'",
                    (agora, reserva_id))
        auditoria.registrar(con, usuario["id"], "reserva.aceitar", "reserva", reserva_id,
                            {"estado": "pendente"}, {"estado": "aceita", "aceita_em": agora})
        notificacoes.notificar_organizacao(con, reserva["empresa_id"],
                                           f"Sua reserva do lote nº {lote['id']} foi aceita. Informe o pagamento.")


# RF-24: recusa devolve o lote a Publicado e notifica a Empresa (RF-39).
def recusar(con, usuario, reserva_id):
    """RF-24: recusa devolve o lote a Publicado e notifica a Empresa."""
    expirar_reservas(con)
    with transacao(con):
        reserva, lote = _reserva_da_cooperativa(con, usuario, reserva_id)
        if reserva["estado"] not in ("pendente", "aceita"):
            raise ErroNegocio(f"A reserva está '{reserva['estado']}' e não pode ser recusada.")
        agora = relogio.agora_iso()
        con.execute("UPDATE reserva SET estado = 'recusada', encerrada_em = ? WHERE id = ?", (agora, reserva_id))
        auditoria.registrar(con, usuario["id"], "reserva.recusar", "reserva", reserva_id,
                            {"estado": reserva["estado"]}, {"estado": "recusada"})
        mudar_estado(con, lote, regras.PUBLICADO, "cooperativa", usuario["id"], {}, acao="lote.reserva_recusada")
        notificacoes.notificar_organizacao(con, reserva["empresa_id"],
                                           f"A cooperativa recusou sua reserva do lote nº {lote['id']}.")


# RF-25 / RN-09: reserva sem aceite vencida volta o lote a Publicado sem intervenção humana.
def expirar_reservas(con):
    """RF-25 / RN-09: reservas pendentes (sem aceite) vencidas voltam o lote a Publicado. Retorna quantas expiraram."""
    agora = relogio.agora_iso()
    vencidas = todos(con, "SELECT * FROM reserva WHERE estado = 'pendente' AND expira_em <= ?", (agora,))
    if not vencidas:
        return 0
    n = 0
    with transacao(con):
        for reserva in vencidas:
            cur = con.execute("UPDATE reserva SET estado = 'expirada', encerrada_em = ? WHERE id = ? "
                              "AND estado = 'pendente'", (agora, reserva["id"]))
            if cur.rowcount != 1:
                continue
            auditoria.registrar(con, None, "reserva.expirar", "reserva", reserva["id"],
                                {"estado": "pendente"}, {"estado": "expirada"})
            lote = obter_lote(con, reserva["lote_id"])
            if lote["estado"] == regras.RESERVADO:
                mudar_estado(con, lote, regras.PUBLICADO, "sistema", None, {}, acao="lote.reserva_expirada")
            notificacoes.notificar_organizacao(con, reserva["empresa_id"],
                                               f"Sua reserva do lote nº {lote['id']} expirou sem aceite da cooperativa.")
            notificar_cooperativa(con, lote, f"A reserva do lote nº {lote['id']} expirou e ele voltou à vitrine.")
            n += 1
    return n


# Seção 10: "minhas reservas e pagamentos". RN-12: cada perfil vê só o que é seu.
def listar_reservas(con, usuario):
    expirar_reservas(con)
    sql = ("SELECT r.*, l.estado AS lote_estado, l.peso_homologado_g, l.preco_kg_centavos, m.nome AS material_nome,"
           " e.razao_social AS empresa_nome, c.razao_social AS cooperativa_nome, cp.id AS comprovante_id "
           "FROM reserva r JOIN lote l ON l.id = r.lote_id JOIN material m ON m.id = l.material_id "
           "JOIN organizacao e ON e.id = r.empresa_id JOIN organizacao c ON c.id = l.cooperativa_id "
           "LEFT JOIN comprovante cp ON cp.reserva_id = r.id")
    if usuario["perfil"] == "empresa":
        return todos(con, sql + " WHERE r.empresa_id = ? ORDER BY r.id DESC", (usuario["organizacao_id"],))
    if usuario["perfil"] == "operador":
        return todos(con, sql + " WHERE l.cooperativa_id = ? ORDER BY r.id DESC", (usuario["organizacao_id"],))
    if usuario["perfil"] in ("gestora", "admin"):
        return todos(con, sql + " ORDER BY r.id DESC")
    negar(con, usuario, "reserva.listar")


# ---------------------------------------------------------------------------
# Pagamento simulado (RF-26) e emissão do comprovante (RF-27, RF-28)
# ---------------------------------------------------------------------------
# RF-26: a Empresa informa data e valor do pagamento (simulado).
def informar_pagamento(con, usuario, reserva_id, data_pagamento, valor, justificativa=None):
    with transacao(con):
        reserva, lote = _reserva_da_empresa(con, usuario, reserva_id)
        if reserva["estado"] != "aceita":
            raise ErroNegocio("O pagamento só pode ser informado depois que a cooperativa aceitar a reserva.")
        data = regras.ler_data_br(data_pagamento, "a data do pagamento")
        if data > relogio.hoje_local():
            raise ErroNegocio("A data do pagamento não pode ser futura.", campo="data_pagamento")
        valor_c = regras.reais_para_centavos(valor, "o valor pago")
        confere = regras.validar_justificativa_pagamento(valor_c, reserva["valor_total_centavos"], justificativa)
        agora = relogio.agora_iso()
        novo = {"pagamento_data": data.isoformat(), "pagamento_valor_centavos": valor_c,
                "pagamento_justificativa": None if confere else justificativa.strip(),
                "pagamento_informado_em": agora}
        con.execute("UPDATE reserva SET pagamento_data = :pagamento_data, pagamento_valor_centavos = "
                    ":pagamento_valor_centavos, pagamento_justificativa = :pagamento_justificativa, "
                    "pagamento_informado_em = :pagamento_informado_em WHERE id = :id", dict(novo, id=reserva_id))
        auditoria.registrar(con, usuario["id"], "reserva.informar_pagamento", "reserva", reserva_id,
                            {k: reserva[k] for k in novo}, novo)
        aviso = "" if confere else " ATENÇÃO: valor diferente do total; não gera comprovante."
        notificar_cooperativa(con, lote, f"Pagamento do lote nº {lote['id']} informado: "
                                         f"{regras.formatar_brl(valor_c)}.{aviso}")
        return confere


# RF-26 / RF-27 / RNF-03: a Cooperativa confirma; Reservado -> Pago -> Certificado em uma só transação.
def confirmar_pagamento(con, usuario, reserva_id):
    """Reservado -> Pago -> Certificado em uma única transação (RNF-03), com emissão do comprovante.

    Pagamento com valor diferente do total não gera comprovante (RF-26) e por isso não pode ser
    confirmado como pagamento do lote (DECISOES D-18).
    """
    try:
        return _confirmar_pagamento(con, usuario, reserva_id)
    except ErroNegocio as e:
        if getattr(e, "dupla_contagem", None):  # RF-28: tentativa registrada após o desfazimento
            auditoria.registrar(con, usuario["id"], "comprovante.dupla_contagem_bloqueada", "lote",
                                e.dupla_contagem["lote_id"], None, e.dupla_contagem)
        raise


def _confirmar_pagamento(con, usuario, reserva_id):
    with transacao(con):
        reserva, lote = _reserva_da_cooperativa(con, usuario, reserva_id)
        if reserva["estado"] != "aceita" or not reserva["pagamento_informado_em"]:
            raise ErroNegocio("Não há pagamento informado pela empresa para confirmar nesta reserva.")
        # RF-26: valor diferente do total não gera comprovante (DECISOES D-18).
        if reserva["pagamento_valor_centavos"] != reserva["valor_total_centavos"]:
            raise ErroNegocio(
                f"O valor informado ({regras.formatar_brl(reserva['pagamento_valor_centavos'])}) é diferente do total "
                f"do lote ({regras.formatar_brl(reserva['valor_total_centavos'])}) e não gera comprovante. "
                "Peça à empresa que informe o valor correto ou recuse a reserva.", regra="RF-26")
        agora = relogio.agora_iso()
        con.execute("UPDATE reserva SET estado = 'concluida', pagamento_confirmado_em = ?, encerrada_em = ? "
                    "WHERE id = ?", (agora, agora, reserva_id))
        auditoria.registrar(con, usuario["id"], "reserva.confirmar_pagamento", "reserva", reserva_id,
                            {"estado": "aceita"}, {"estado": "concluida", "pagamento_confirmado_em": agora})
        lote = mudar_estado(con, lote, regras.PAGO, "cooperativa", usuario["id"], {}, acao="lote.pago")
        comprovante_id = emitir_comprovante(con, lote, dict(reserva))
    return comprovante_id


# RF-27: hash SHA-256 dos dados do comprovante.
def calcular_hash_comprovante(dados):
    campos = {k: dados[k] for k in ("id", "empresa_id", "empresa_cnpj", "lote_id", "material", "massa_liquida_g",
                                     "periodo", "valor_centavos", "emitido_em")}
    bruto = json.dumps(campos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


# RF-27: emissão automática do comprovante, com ID único, dados do lote, hash e aviso de simulação.
def emitir_comprovante(con, lote, reserva):
    """RF-27 / RF-28 / RN-02 / RN-10. Pago -> Certificado pelo sistema.

    Deve rodar dentro da transação da confirmação. Uma segunda emissão para o mesmo lote falha e gera
    evento de auditoria (registrado depois do desfazimento da transação).
    """
    # RF-28 / RN-02: impede dupla contagem (um comprovante válido por lote, DECISOES D-15).
    existente = um(con, "SELECT id FROM comprovante WHERE lote_id = ? AND status = 'valido'", (lote["id"],))
    if existente:
        erro = ErroNegocio(f"O lote nº {lote['id']} já possui o comprovante {existente['id']} válido. "
                           "Não é permitido emitir um segundo comprovante (dupla contagem).", regra="RN-02")
        erro.dupla_contagem = {"lote_id": lote["id"], "comprovante_existente": existente["id"]}
        raise erro
    empresa = um(con, "SELECT * FROM organizacao WHERE id = ?", (reserva["empresa_id"],))
    material = um(con, "SELECT nome FROM material WHERE id = ?", (lote["material_id"],))
    # RN-07: período = ano da data da venda. RN-10: massa = peso líquido homologado.
    periodo = regras.periodo_apuracao(lote["data_venda"])
    dados = {
        "id": f"RR-{periodo}-{secrets.token_hex(5).upper()}",
        "empresa_id": empresa["id"], "empresa_cnpj": empresa["cnpj"], "lote_id": lote["id"],
        "material": material["nome"], "massa_liquida_g": lote["peso_homologado_g"], "periodo": periodo,
        "valor_centavos": reserva["valor_total_centavos"], "emitido_em": relogio.agora_iso(),
    }
    dados["hash"] = calcular_hash_comprovante(dados)
    con.execute("INSERT INTO comprovante (id, lote_id, empresa_id, reserva_id, material_id, periodo, massa_liquida_g, "
                "valor_centavos, hash, emitido_em, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'valido')",
                (dados["id"], lote["id"], empresa["id"], reserva["id"], lote["material_id"], periodo,
                 dados["massa_liquida_g"], dados["valor_centavos"], dados["hash"], dados["emitido_em"]))
    auditoria.registrar(con, None, "comprovante.emitir", "comprovante", dados["id"], None, dados)
    mudar_estado(con, lote, regras.CERTIFICADO, "sistema", None, {}, acao="lote.certificar")
    notificacoes.notificar_organizacao(con, empresa["id"], f"Comprovante {dados['id']} emitido para o lote nº "
                                                           f"{lote['id']} ({regras.formatar_kg(dados['massa_liquida_g'])}).")
    notificar_cooperativa(con, lote, f"Pagamento do lote nº {lote['id']} confirmado e comprovante {dados['id']} emitido.")
    return dados["id"]


# RF-28: tentativa de segundo comprovante falha e gera evento de auditoria.
def tentar_emitir_comprovante(con, lote_id, reserva_id, usuario_id=None):
    """Emite um comprovante isoladamente. Usado para provar RF-28: se já houver comprovante válido, falha,
    nada muda (RNF-03) e um evento de auditoria da tentativa é registrado."""
    try:
        with transacao(con):
            lote = obter_lote(con, lote_id)
            reserva = obter_reserva(con, reserva_id)
            return emitir_comprovante(con, lote, dict(reserva))
    except ErroNegocio as e:
        if getattr(e, "dupla_contagem", None):
            auditoria.registrar(con, usuario_id, "comprovante.dupla_contagem_bloqueada", "lote", lote_id, None,
                                e.dupla_contagem)
        raise


# ---------------------------------------------------------------------------
# Comprovantes: consulta, cancelamento (RF-29 a RF-31, RN-14)
# ---------------------------------------------------------------------------
SQL_COMPROVANTE = (
    "SELECT cp.*, m.nome AS material_nome, e.razao_social AS empresa_nome, e.cnpj AS empresa_cnpj, "
    "c.razao_social AS cooperativa_nome FROM comprovante cp JOIN material m ON m.id = cp.material_id "
    "JOIN organizacao e ON e.id = cp.empresa_id JOIN lote l ON l.id = cp.lote_id "
    "JOIN organizacao c ON c.id = l.cooperativa_id")


# Seção 10: lista de comprovantes. RN-12: só os da própria organização.
def listar_comprovantes(con, usuario):
    if usuario["perfil"] == "empresa":
        return todos(con, SQL_COMPROVANTE + " WHERE cp.empresa_id = ? ORDER BY cp.emitido_em DESC",
                     (usuario["organizacao_id"],))
    if usuario["perfil"] == "operador":
        return todos(con, SQL_COMPROVANTE + " WHERE l.cooperativa_id = ? ORDER BY cp.emitido_em DESC",
                     (usuario["organizacao_id"],))
    if usuario["perfil"] in ("gestora", "admin"):
        return todos(con, SQL_COMPROVANTE + " ORDER BY cp.emitido_em DESC")
    negar(con, usuario, "comprovante.listar")


def obter_comprovante(con, usuario, comprovante_id):
    cp = um(con, SQL_COMPROVANTE + " WHERE cp.id = ?", (comprovante_id,))
    if cp is None:
        raise NaoEncontrado("Comprovante não encontrado.")
    lote = obter_lote(con, cp["lote_id"])
    permitido = (usuario["perfil"] in ("gestora", "admin")
                 or (usuario["perfil"] == "empresa" and usuario["organizacao_id"] == cp["empresa_id"])
                 or (usuario["perfil"] == "operador" and usuario["organizacao_id"] == lote["cooperativa_id"]))
    if not permitido:
        negar(con, usuario, f"comprovante:{comprovante_id}")
    return cp


# RF-27: recalcula o hash para conferir que os dados não foram alterados.
def hash_confere(cp):
    dados = {"id": cp["id"], "empresa_id": cp["empresa_id"], "empresa_cnpj": cp["empresa_cnpj"],
             "lote_id": cp["lote_id"], "material": cp["material_nome"], "massa_liquida_g": cp["massa_liquida_g"],
             "periodo": cp["periodo"], "valor_centavos": cp["valor_centavos"], "emitido_em": cp["emitido_em"]}
    return calcular_hash_comprovante(dados) == cp["hash"]


# RF-29: consulta pública sem login; não mostra valor nem dados de contato (DECISOES D-34).
def consulta_publica(con, comprovante_id):
    """RF-29: sem login. Mostra situação, material, massa e período; sem valor nem contatos."""
    cp = um(con, "SELECT cp.id, cp.status, cp.periodo, cp.massa_liquida_g, cp.emitido_em, cp.hash, "
                 "m.nome AS material_nome FROM comprovante cp JOIN material m ON m.id = cp.material_id "
                 "WHERE cp.id = ?", ((comprovante_id or "").strip().upper(),))
    return dict(cp) if cp else None


# RF-31 / RN-14: só a Gestora cancela, com motivo; o lote volta a Homologado e fica publicável.
def cancelar_comprovante(con, usuario, comprovante_id, motivo):
    """RN-14 / RF-31: só a Gestora, com motivo; devolve o lote a Homologado (publicável de novo)."""
    exigir_perfil(con, usuario, "gestora", recurso="comprovante.cancelar")
    motivo = regras.validar_motivo_cancelamento(motivo)
    with transacao(con):
        cp = um(con, "SELECT * FROM comprovante WHERE id = ?", (comprovante_id,))
        if cp is None:
            raise NaoEncontrado("Comprovante não encontrado.")
        if cp["status"] != "valido":
            raise ErroNegocio("Este comprovante já está cancelado.")
        agora = relogio.agora_iso()
        con.execute("UPDATE comprovante SET status = 'cancelado', motivo_cancelamento = ?, cancelado_em = ? "
                    "WHERE id = ?", (motivo, agora, comprovante_id))
        auditoria.registrar(con, usuario["id"], "comprovante.cancelar", "comprovante", comprovante_id,
                            {"status": "valido"}, {"status": "cancelado", "motivo_cancelamento": motivo})
        lote = obter_lote(con, cp["lote_id"])
        mudar_estado(con, lote, regras.HOMOLOGADO, "gestora", usuario["id"], {}, acao="lote.comprovante_cancelado")
        msg = f"O comprovante {comprovante_id} (lote nº {lote['id']}) foi cancelado pela Gestora. Motivo: {motivo}"
        notificacoes.notificar_organizacao(con, cp["empresa_id"], msg)
        notificar_cooperativa(con, lote, msg)
