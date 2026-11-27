"""Notificações internas de mudança de estado (RF-39)."""
from .. import relogio
from ..db import todos, um, transacao
from . import auditoria
from .acesso import negar


# RF-39: notificação interna de mudança de estado.
def notificar_usuario(con, usuario_id, mensagem):
    con.execute("INSERT INTO notificacao (usuario_id, mensagem, lida, criada_em) VALUES (?, ?, 0, ?)",
                (usuario_id, mensagem, relogio.agora_iso()))


def notificar_organizacao(con, organizacao_id, mensagem):
    for u in todos(con, "SELECT id FROM usuario WHERE organizacao_id = ? AND ativo = 1", (organizacao_id,)):
        notificar_usuario(con, u["id"], mensagem)


# RF-39: lista com lido e não lido, só do próprio usuário.
def listar(con, usuario):
    return todos(con, "SELECT * FROM notificacao WHERE usuario_id = ? ORDER BY lida, id DESC LIMIT 200",
                 (usuario["id"],))


def nao_lidas(con, usuario):
    return um(con, "SELECT COUNT(*) AS n FROM notificacao WHERE usuario_id = ? AND lida = 0",
              (usuario["id"],))["n"]


# RF-39: "visível só ao destinatário" (outro usuário recebe 403).
def marcar_lida(con, usuario, notificacao_id, lida=True):
    n = um(con, "SELECT * FROM notificacao WHERE id = ?", (notificacao_id,))
    if n is None or n["usuario_id"] != usuario["id"]:
        negar(con, usuario, f"notificacao:{notificacao_id}")
    with transacao(con):
        con.execute("UPDATE notificacao SET lida = ? WHERE id = ?", (1 if lida else 0, notificacao_id))
        auditoria.registrar(con, usuario["id"], "notificacao.marcar", "notificacao", notificacao_id,
                            {"lida": n["lida"]}, {"lida": 1 if lida else 0})
