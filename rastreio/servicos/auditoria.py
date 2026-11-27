"""Trilha de auditoria somente de inclusão, encadeada por hash (RF-37, RF-38, RNF-09).

Cada evento guarda o hash do evento anterior. O hash do evento é o SHA-256 da serialização
JSON canônica (chaves ordenadas, UTF-8, sem espaços) dos campos: usuario_id, data_hora, acao,
entidade, entidade_id, antes, depois e hash_anterior. O primeiro evento usa 64 zeros como
hash anterior.
"""
import hashlib
import json

from .. import relogio
from ..db import transacao, um, todos

HASH_INICIAL = "0" * 64
OMITIDO = "(dado pessoal omitido)"


def _json(valor):
    if valor is None:
        return None
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


# RF-37: hash SHA-256 de cada evento, incluindo o hash do evento anterior (encadeamento).
def calcular_hash(evento):
    conteudo = {
        "usuario_id": evento["usuario_id"],
        "data_hora": evento["data_hora"],
        "acao": evento["acao"],
        "entidade": evento["entidade"],
        "entidade_id": evento["entidade_id"],
        "antes": evento["antes"],
        "depois": evento["depois"],
        "hash_anterior": evento["hash_anterior"],
    }
    bruto = json.dumps(conteudo, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


# RNF-10 / RF-42: nome e e-mail não ficam na trilha, para que a anonimização seja efetiva (DECISOES D-24).
def sem_dados_pessoais(registro):
    """RNF-10 / RF-42: a trilha não guarda nome nem e-mail de usuários (ver DECISOES D-24)."""
    if registro is None:
        return None
    dados = dict(registro)
    for campo in ("nome", "email", "senha_hash"):
        if campo in dados:
            dados[campo] = OMITIDO
    return dados


# RF-37 / RNF-09: inclusão de evento (usuário, data e hora, ação, entidade, antes, depois, hash anterior).
# Somente inclusão: não há função de edição nem de exclusão; gatilhos no banco impedem UPDATE/DELETE.
def registrar(con, usuario_id, acao, entidade, entidade_id=None, antes=None, depois=None):
    """Inclui um evento. Deve ser chamado dentro da transação da ação auditada."""
    with transacao(con):
        # RF-37: busca o hash do evento anterior para encadear.
        ultimo = um(con, "SELECT hash FROM evento_auditoria ORDER BY id DESC LIMIT 1")
        evento = {
            "usuario_id": usuario_id,
            "data_hora": relogio.agora_iso(),
            "acao": acao,
            "entidade": entidade,
            "entidade_id": None if entidade_id is None else str(entidade_id),
            "antes": _json(antes),
            "depois": _json(depois),
            "hash_anterior": ultimo["hash"] if ultimo else HASH_INICIAL,
        }
        evento["hash"] = calcular_hash(evento)
        con.execute(
            "INSERT INTO evento_auditoria (usuario_id, data_hora, acao, entidade, entidade_id, antes, depois,"
            " hash_anterior, hash) VALUES (:usuario_id, :data_hora, :acao, :entidade, :entidade_id, :antes,"
            " :depois, :hash_anterior, :hash)", evento)
        return evento


def registrar_isolado(con, *args, **kwargs):
    """Registra um evento fora de qualquer transação em andamento (ex.: tentativa negada que foi desfeita)."""
    if con.in_transaction:
        raise RuntimeError("registrar_isolado deve ser chamado fora de transação.")
    return registrar(con, *args, **kwargs)


# RF-38: recalcula a cadeia e aponta o primeiro evento inconsistente.
def verificar_cadeia(con):
    """RF-38: recalcula a cadeia e aponta o primeiro evento inconsistente.

    Retorna dict com ok, total e, se houver, primeiro_inconsistente (id) e motivo.
    """
    anterior = HASH_INICIAL
    total = 0
    for ev in con.execute("SELECT * FROM evento_auditoria ORDER BY id"):
        total += 1
        if ev["hash_anterior"] != anterior:
            return {"ok": False, "total": total, "primeiro_inconsistente": ev["id"],
                    "motivo": "O hash anterior registrado não corresponde ao evento anterior."}
        if calcular_hash(ev) != ev["hash"]:
            return {"ok": False, "total": total, "primeiro_inconsistente": ev["id"],
                    "motivo": "O conteúdo do evento não corresponde ao seu hash."}
        anterior = ev["hash"]
    return {"ok": True, "total": total, "primeiro_inconsistente": None, "motivo": None}


# Seção 10: tela de trilha de auditoria (filtros e paginação PAR-07).
def listar(con, entidade=None, entidade_id=None, acao=None, pagina=1, por_pagina=20):
    filtros, params = [], []
    if entidade:
        filtros.append("e.entidade = ?")
        params.append(entidade)
    if entidade_id:
        filtros.append("e.entidade_id = ?")
        params.append(str(entidade_id))
    if acao:
        filtros.append("e.acao LIKE ?")
        params.append(f"%{acao}%")
    where = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    total = um(con, f"SELECT COUNT(*) AS n FROM evento_auditoria e {where}", params)["n"]
    linhas = todos(
        con,
        f"SELECT e.*, u.nome AS usuario_nome FROM evento_auditoria e LEFT JOIN usuario u ON u.id = e.usuario_id "
        f"{where} ORDER BY e.id DESC LIMIT ? OFFSET ?",
        params + [por_pagina, (pagina - 1) * por_pagina])
    return linhas, total
