"""Lotes: rascunho, submissão, clonagem, listagem e anexos (RF-09 a RF-17, RN-01 a RN-04, RN-06, RN-11)."""
from .. import relogio
from ..db import transacao, um, todos
from ..dominio import regras
from ..dominio.erros import ErroNegocio, ErroValidacao, NaoEncontrado
from . import auditoria, notificacoes, parametros
from .acesso import exigir_perfil, negar

CAMPOS_EDITAVEIS = ("data_venda", "material_id", "peso_bruto_g", "rejeito_g", "peso_liquido_g",
                    "destinatario_id", "nfe", "mtr", "origem", "observacoes")


# RN-06: única porta de entrada para mudar o estado de um lote. Valida a transição da Seção 6.1,
# atualiza o lote de forma condicional (proteção contra concorrência) e registra a auditoria (RF-37).
def mudar_estado(con, lote, para, ator, usuario_id, campos=None, acao=None):
    """Aplica uma transição da Seção 6.1 dentro da transação corrente (RN-06).

    A atualização é condicional ao estado atual (otimista): se outro processo mudou o lote no meio
    do caminho, nada é alterado e a operação falha.
    """
    regras.validar_transicao(lote["estado"], para, ator)
    campos = dict(campos or {})
    campos["estado"] = para
    campos["atualizado_em"] = relogio.agora_iso()
    sets = ", ".join(f"{k} = :{k}" for k in campos)
    cur = con.execute(f"UPDATE lote SET {sets} WHERE id = :_id AND estado = :_estado",
                      dict(campos, _id=lote["id"], _estado=lote["estado"]))
    if cur.rowcount != 1:
        raise ErroNegocio("O lote foi alterado por outra pessoa enquanto você trabalhava. Atualize a página.")
    antes = {k: lote[k] for k in campos if k in lote.keys()}
    auditoria.registrar(con, usuario_id, acao or "lote.estado", "lote", lote["id"], antes, campos)
    return um(con, "SELECT * FROM lote WHERE id = ?", (lote["id"],))


def _cooperativa_do_usuario(con, usuario):
    exigir_perfil(con, usuario, "operador", recurso="lote.cooperativa")
    return um(con, "SELECT * FROM organizacao WHERE id = ?", (usuario["organizacao_id"],))


# RN-01: só Cooperativa com status ativo cria ou submete lotes.
def _exigir_cooperativa_ativa(con, usuario):
    """RN-01: só Cooperativa com status ativo pode criar ou submeter lotes."""
    coop = _cooperativa_do_usuario(con, usuario)
    if coop["status"] != "ativo":
        raise ErroNegocio("Sua cooperativa não está com status ativo e não pode criar nem submeter lotes. "
                          "Procure a Gestora para o credenciamento.", regra="RN-01")
    return coop


# RF-09: campos obrigatórios do lote; RF-05: destinatário aceita o material; RF-06: material ativo.
def validar_dados_lote(con, dados, material_atual_id=None):
    """RF-09 e RF-05: valida e normaliza os campos do formulário de lote. Junta todos os erros."""
    erros, valores = {}, {}

    def tentar(campo, funcao):
        try:
            valores[campo] = funcao()
        except ErroNegocio as e:
            erros[e.campo or campo] = e.mensagem

    tentar("data_venda", lambda: regras.ler_data_br(dados.get("data_venda"), "a data da venda"))
    if "data_venda" in valores:
        try:
            regras.validar_data_venda(valores["data_venda"], relogio.hoje_local())
            valores["data_venda"] = valores["data_venda"].isoformat()
        except ErroNegocio as e:
            erros["data_venda"] = e.mensagem
    tentar("peso_bruto_g", lambda: regras.kg_para_gramas(dados.get("peso_bruto"), "o peso bruto"))
    tentar("rejeito_g", lambda: regras.kg_para_gramas(dados.get("rejeito"), "o rejeito"))
    if "peso_bruto_g" in valores and "rejeito_g" in valores:
        try:
            regras.validar_pesos(valores["peso_bruto_g"], valores["rejeito_g"])
            valores["peso_liquido_g"] = regras.peso_liquido(valores["peso_bruto_g"], valores["rejeito_g"])
        except ErroNegocio as e:
            erros[e.campo] = e.mensagem
    for campo in list(erros):
        if campo == "o peso bruto":
            erros["peso_bruto"] = erros.pop(campo)
        elif campo == "o rejeito":
            erros["rejeito"] = erros.pop(campo)
        elif campo == "a data da venda":
            erros["data_venda"] = erros.pop(campo)
    tentar("nfe", lambda: regras.validar_nfe(dados.get("nfe")))
    tentar("mtr", lambda: regras.validar_mtr(dados.get("mtr")))
    origem = dados.get("origem")
    if origem not in ("nacional", "importada"):
        erros["origem"] = "Selecione a origem do material (nacional ou importada)."
    else:
        valores["origem"] = origem

    material = None
    try:
        material = um(con, "SELECT * FROM material WHERE id = ?", (int(dados.get("material_id") or 0),))
    except ValueError:
        pass
    if material is None:
        erros["material_id"] = "Selecione o material."
    # RF-06: material inativo não aparece em novos lotes (DECISOES D-38).
    elif not material["ativo"] and material["id"] != material_atual_id:
        # RF-06: material inativo não aparece em novos lotes.
        erros["material_id"] = "Este material está inativo e não pode ser usado em novos lotes."
    else:
        valores["material_id"] = material["id"]

    dest = None
    try:
        dest = um(con, "SELECT * FROM organizacao WHERE id = ? AND tipo = 'destinatario'",
                  (int(dados.get("destinatario_id") or 0),))
    except ValueError:
        pass
    if dest is None:
        erros["destinatario_id"] = "Selecione um destinatário cadastrado."
    else:
        valores["destinatario_id"] = dest["id"]
        # RF-05: "Lote só aceita destinatário cadastrado que aceite o material informado".
        if material is not None and not um(
                con, "SELECT 1 FROM destinatario_material WHERE destinatario_id = ? AND material_id = ?",
                (dest["id"], material["id"])):
            erros["destinatario_id"] = (f"O destinatário {dest['razao_social']} não aceita o material "
                                        f"{material['nome']}. Escolha outro destinatário ou material.")
    obs = (dados.get("observacoes") or "").strip()
    if len(obs) > 2000:
        erros["observacoes"] = "As observações devem ter no máximo 2000 caracteres."
    valores["observacoes"] = obs or None
    if erros:
        raise ErroValidacao(erros)
    return valores


# RF-09: registrar lote como rascunho. RN-01: exige cooperativa ativa.
def criar_rascunho(con, usuario, dados, lote_origem_id=None):
    coop = _exigir_cooperativa_ativa(con, usuario)
    valores = validar_dados_lote(con, dados)
    agora = relogio.agora_iso()
    valores.update(cooperativa_id=coop["id"], estado=regras.RASCUNHO, criado_em=agora, atualizado_em=agora,
                   lote_origem_id=lote_origem_id)
    with transacao(con):
        cur = con.execute(
            "INSERT INTO lote (cooperativa_id, material_id, destinatario_id, data_venda, peso_bruto_g, rejeito_g, "
            "peso_liquido_g, nfe, mtr, origem, estado, observacoes, lote_origem_id, criado_em, atualizado_em) "
            "VALUES (:cooperativa_id, :material_id, :destinatario_id, :data_venda, :peso_bruto_g, :rejeito_g, "
            ":peso_liquido_g, :nfe, :mtr, :origem, :estado, :observacoes, :lote_origem_id, :criado_em, :atualizado_em)",
            valores)
        auditoria.registrar(con, usuario["id"], "lote.criar", "lote", cur.lastrowid, None, valores)
    return cur.lastrowid


def obter_lote(con, lote_id):
    lote = um(con, "SELECT * FROM lote WHERE id = ?", (lote_id,))
    if lote is None:
        raise NaoEncontrado("Lote não encontrado.")
    return lote


# RN-12: detalhe com dados internos só para quem pode ver o lote.
def obter_lote_detalhe(con, usuario, lote_id):
    """Detalhe completo, com dados internos. Respeita RN-12."""
    lote = obter_lote(con, lote_id)
    if not regras.pode_ver_lote(usuario, lote):
        negar(con, usuario, f"lote:{lote_id}")
    return um(con, SQL_LOTE_COMPLETO + " WHERE l.id = ?", (lote_id,))


def _lote_da_cooperativa(con, usuario, lote_id):
    _cooperativa_do_usuario(con, usuario)
    lote = obter_lote(con, lote_id)
    if lote["cooperativa_id"] != usuario["organizacao_id"]:
        negar(con, usuario, f"lote:{lote_id}")
    return lote


# RF-09: rascunho é editável. RF-12: após a submissão, a edição é travada.
def editar_rascunho(con, usuario, lote_id, dados):
    """RF-09: rascunho é editável. RF-12: depois de submetido, a edição é travada."""
    lote = _lote_da_cooperativa(con, usuario, lote_id)
    if lote["estado"] != regras.RASCUNHO:
        raise ErroNegocio("Somente lotes em Rascunho podem ser editados.", regra="RF-12")
    valores = validar_dados_lote(con, dados, material_atual_id=lote["material_id"])
    valores["atualizado_em"] = relogio.agora_iso()
    with transacao(con):
        sets = ", ".join(f"{k} = :{k}" for k in valores)
        cur = con.execute(f"UPDATE lote SET {sets} WHERE id = :id AND estado = 'Rascunho'", dict(valores, id=lote_id))
        if cur.rowcount != 1:
            raise ErroNegocio("Somente lotes em Rascunho podem ser editados.")
        auditoria.registrar(con, usuario["id"], "lote.editar", "lote", lote_id,
                            {k: lote[k] for k in valores}, valores)


# RF-11 / RN-02: NF-e e MTR únicos; indica o campo e, se for da mesma organização, o lote (DECISOES D-07, D-09).
def conflitos_unicidade(con, lote):
    """RF-11 / RN-02: lista de conflitos de NF-e ou MTR com lotes que já saíram de Rascunho."""
    conflitos = []
    for campo, rotulo in (("nfe", "NF-e"), ("mtr", "MTR")):
        outro = um(con, f"SELECT id, cooperativa_id FROM lote WHERE {campo} = ? AND id <> ? AND estado <> 'Rascunho' "
                        "ORDER BY id LIMIT 1", (lote[campo], lote["id"]))
        if outro:
            mesma_org = outro["cooperativa_id"] == lote["cooperativa_id"]
            if mesma_org:
                msg = f"O número de {rotulo} já está em uso no lote nº {outro['id']} da sua cooperativa."
            else:
                msg = f"O número de {rotulo} já está registrado em outro lote do sistema."
            conflitos.append({"campo": campo, "lote_id": outro["id"] if mesma_org else None, "mensagem": msg})
    return conflitos


# RF-12: submeter lote (Rascunho -> Submetido). Aplica RN-01, RN-04 (RF-10) e RN-02 (RF-11).
def submeter(con, usuario, lote_id):
    """RF-10, RF-11, RF-12, RN-01, RN-02, RN-04. Rascunho -> Submetido.

    Lote de origem importada também vai a Submetido; a rejeição automática (RN-03/RF-13) acontece na
    transição Em verificação -> Rejeitado, a única permitida ao sistema pela Seção 6.1 (DECISOES D-08).
    """
    _exigir_cooperativa_ativa(con, usuario)
    lote = _lote_da_cooperativa(con, usuario, lote_id)
    if lote["estado"] != regras.RASCUNHO:
        raise ErroNegocio("Somente lotes em Rascunho podem ser submetidos.", regra="RN-06")
    # Revalida o rascunho completo (material ou destinatário podem ter mudado desde a gravação).
    dados = {"data_venda": lote["data_venda"], "material_id": lote["material_id"],
             "peso_bruto": str(lote["peso_bruto_g"] / 1000).replace(".", ","),
             "rejeito": str(lote["rejeito_g"] / 1000).replace(".", ","),
             "destinatario_id": lote["destinatario_id"], "nfe": lote["nfe"], "mtr": lote["mtr"],
             "origem": lote["origem"], "observacoes": lote["observacoes"]}
    validar_dados_lote(con, dados, material_atual_id=lote["material_id"])
    # RN-04 / RF-10: rejeito acima de PAR-01 % impede a submissão.
    regras.validar_rejeito_para_submissao(lote["peso_bruto_g"], lote["rejeito_g"], parametros.obter(con, "PAR-01"))
    with transacao(con):
        # RF-11: validação de unicidade ao submeter.
        conflitos = conflitos_unicidade(con, lote)
        if conflitos:
            erro = ErroValidacao({c["campo"]: c["mensagem"] for c in conflitos})
            erro.regra = "RN-02"
            erro.conflitos = conflitos
            raise erro
        agora = relogio.agora_iso()
        lote = mudar_estado(con, lote, regras.SUBMETIDO, "cooperativa", usuario["id"],
                            {"submetido_em": agora}, acao="lote.submeter")
    return lote


# RF-17 / RN-11: correção por clonagem; o clone não herda NF-e nem MTR e guarda o vínculo ao original.
def clonar_rejeitado(con, usuario, lote_id, dados):
    """RF-17: clona lote rejeitado em novo rascunho vinculado ao original, sem herdar NF-e nem MTR."""
    original = _lote_da_cooperativa(con, usuario, lote_id)
    if original["estado"] != regras.REJEITADO:
        raise ErroNegocio("Somente lotes rejeitados podem ser clonados.")
    return criar_rascunho(con, usuario, dados, lote_origem_id=original["id"])


def dados_para_clone(lote):
    return {"data_venda": lote["data_venda"], "material_id": lote["material_id"],
            "peso_bruto": regras.formatar_kg(lote["peso_bruto_g"]).replace(" kg", "").replace(".", ""),
            "rejeito": regras.formatar_kg(lote["rejeito_g"]).replace(" kg", "").replace(".", ""),
            "destinatario_id": lote["destinatario_id"], "nfe": "", "mtr": "", "origem": lote["origem"],
            "observacoes": lote["observacoes"] or ""}


SQL_LOTE_COMPLETO = (
    "SELECT l.*, m.nome AS material_nome, c.razao_social AS cooperativa_nome, c.municipio AS cooperativa_municipio,"
    " c.uf AS cooperativa_uf, d.razao_social AS destinatario_nome, v.nome AS verificador_nome "
    "FROM lote l JOIN material m ON m.id = l.material_id JOIN organizacao c ON c.id = l.cooperativa_id "
    "JOIN organizacao d ON d.id = l.destinatario_id LEFT JOIN usuario v ON v.id = l.verificador_id")


# RF-15: listar, filtrar e buscar lotes com paginação (PAR-07). RN-12: filtra pela organização.
def listar(con, usuario, filtros=None, pagina=1, por_pagina=None):
    """RF-15: lista paginada com filtros por estado, material, período e destinatário. Respeita RN-12."""
    filtros = filtros or {}
    por_pagina = por_pagina or parametros.obter(con, "PAR-07")
    where, params = [], []
    if usuario["perfil"] == "operador":
        where.append("l.cooperativa_id = ?")
        params.append(usuario["organizacao_id"])
    elif usuario["perfil"] == "verificador":
        where.append("l.estado <> 'Rascunho'")
    elif usuario["perfil"] not in ("gestora", "admin"):
        negar(con, usuario, "lote.listar")
    if filtros.get("estado") in regras.ESTADOS:
        where.append("l.estado = ?")
        params.append(filtros["estado"])
    if filtros.get("material_id"):
        where.append("l.material_id = ?")
        params.append(int(filtros["material_id"]))
    if filtros.get("destinatario_id"):
        where.append("l.destinatario_id = ?")
        params.append(int(filtros["destinatario_id"]))
    if filtros.get("cooperativa_id") and usuario["perfil"] != "operador":
        where.append("l.cooperativa_id = ?")
        params.append(int(filtros["cooperativa_id"]))
    for chave, op in (("de", ">="), ("ate", "<=")):
        if filtros.get(chave):
            d = regras.ler_data_br(filtros[chave], "a data do filtro")
            where.append(f"l.data_venda {op} ?")
            params.append(d.isoformat())
    if filtros.get("busca"):
        termo = filtros["busca"].strip()
        if termo.isdigit():
            where.append("(l.id = ? OR l.nfe LIKE ? OR l.mtr LIKE ?)")
            params += [int(termo) if len(termo) < 12 else -1, f"%{termo}%", f"%{termo}%"]
        else:
            where.append("(l.mtr LIKE ? OR l.observacoes LIKE ?)")
            params += [f"%{termo.upper()}%", f"%{termo}%"]
    sql_where = (" WHERE " + " AND ".join(where)) if where else ""
    total = um(con, "SELECT COUNT(*) AS n FROM lote l" + sql_where, params)["n"]
    pagina = max(1, int(pagina or 1))
    linhas = todos(con, SQL_LOTE_COMPLETO + sql_where + " ORDER BY l.id DESC LIMIT ? OFFSET ?",
                   params + [por_pagina, (pagina - 1) * por_pagina])
    return linhas, total


# ---------------------------------------------------------------------------
# Anexos (RF-16)
# ---------------------------------------------------------------------------
ASSINATURAS = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
}
EXTENSOES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


# RF-16: só PDF, PNG ou JPG até PAR-08 MB; arquivo inválido é recusado com mensagem (DECISOES D-32).
def validar_anexo(con, nome, conteudo):
    """Aceita PDF, PNG ou JPG até PAR-08 MB, conferindo a extensão e a assinatura do arquivo."""
    import os
    ext = os.path.splitext(nome or "")[1].lower()
    if ext not in EXTENSOES:
        raise ErroNegocio("Arquivo inválido: envie um PDF, PNG ou JPG.", campo="arquivo")
    limite = parametros.obter(con, "PAR-08") * 1024 * 1024
    if not conteudo:
        raise ErroNegocio("O arquivo enviado está vazio.", campo="arquivo")
    if len(conteudo) > limite:
        raise ErroNegocio(f"Arquivo maior que o limite de {parametros.obter(con, 'PAR-08')} MB.", campo="arquivo")
    mime = EXTENSOES[ext]
    if not any(conteudo.startswith(a) for a in ASSINATURAS[mime]):
        raise ErroNegocio("Arquivo inválido: o conteúdo não corresponde a um PDF, PNG ou JPG.", campo="arquivo")
    return mime


# RF-16: anexar cópia de NF-e e MTR.
def anexar(con, usuario, lote_id, tipo, nome, conteudo, pasta):
    import os
    import secrets
    lote = _lote_da_cooperativa(con, usuario, lote_id)
    if tipo not in ("nfe", "mtr"):
        raise ErroNegocio("Tipo de anexo inválido.", campo="tipo")
    if lote["estado"] in regras.ESTADOS_IMUTAVEIS or lote["estado"] == regras.REJEITADO:
        raise ErroNegocio("Anexos só podem ser incluídos antes da homologação do lote.")
    mime = validar_anexo(con, nome, conteudo)
    os.makedirs(pasta, exist_ok=True)
    arquivo = f"{lote_id}-{tipo}-{secrets.token_hex(8)}{os.path.splitext(nome)[1].lower()}"
    with open(os.path.join(pasta, arquivo), "wb") as f:
        f.write(conteudo)
    nome_seguro = os.path.basename(nome)[:200]
    with transacao(con):
        cur = con.execute("INSERT INTO anexo (lote_id, tipo, nome_arquivo, mime, arquivo, tamanho, criado_em) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (lote_id, tipo, nome_seguro, mime, arquivo, len(conteudo), relogio.agora_iso()))
        auditoria.registrar(con, usuario["id"], "lote.anexar", "lote", lote_id, None,
                            {"anexo_id": cur.lastrowid, "tipo": tipo, "nome": nome_seguro, "tamanho": len(conteudo)})
    return cur.lastrowid


def listar_anexos(con, lote_id):
    return todos(con, "SELECT * FROM anexo WHERE lote_id = ? ORDER BY id", (lote_id,))


def notificar_cooperativa(con, lote, mensagem):
    notificacoes.notificar_organizacao(con, lote["cooperativa_id"], mensagem)
