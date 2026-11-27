"""Autenticação por e-mail e senha com bloqueio por tentativas (RF-01, RNF-02)."""
from datetime import timedelta

import bcrypt

from .. import relogio
from ..db import transacao, um
from ..dominio.erros import ErroNegocio
from . import auditoria, parametros

# RF-01: "Inválida mostra mensagem genérica" (a mesma para todos os casos, DECISOES D-26).
MENSAGEM_GENERICA = "E-mail ou senha inválidos, ou acesso temporariamente bloqueado. Verifique os dados e tente novamente."
ROUNDS_BCRYPT = 12  # custo adaptativo do bcrypt (RNF-02); os testes usam um custo menor


# RNF-02: senhas com hash adaptativo bcrypt.
def gerar_hash(senha):
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt(rounds=ROUNDS_BCRYPT)).decode("ascii")


def senha_confere(senha, senha_hash):
    try:
        return bcrypt.checkpw(senha.encode("utf-8"), senha_hash.encode("ascii"))
    except ValueError:
        return False


def validar_senha_nova(senha):
    # O documento não define política de senha; só se exige que ela seja informada (DECISOES D-06).
    if not (senha or "").strip():
        raise ErroNegocio("Informe a senha.", campo="senha")


# Hash usado para gastar o mesmo tempo quando o e-mail não existe (evita descobrir e-mails pelo tempo de resposta).
_HASH_FICTICIO = None


# RF-01: autenticação por e-mail e senha, com bloqueio após PAR-04 falhas seguidas por PAR-05 minutos.
def autenticar(con, email, senha):
    """Retorna o usuário (dict) ou lança ErroNegocio com mensagem genérica."""
    global _HASH_FICTICIO
    email = (email or "").strip().lower()
    usuario = um(con, "SELECT * FROM usuario WHERE email = ?", (email,))
    agora = relogio.agora()
    if usuario is None:
        if _HASH_FICTICIO is None:
            _HASH_FICTICIO = gerar_hash("senha-ficticia-para-tempo-constante")
        senha_confere(senha or "", _HASH_FICTICIO)
        auditoria.registrar(con, None, "login.falha", "usuario", None, None, {"motivo": "e-mail desconhecido"})
        raise ErroNegocio(MENSAGEM_GENERICA)

    bloqueado_ate = relogio.de_iso(usuario["bloqueado_ate"])
    # RF-01: durante o bloqueio, nem a senha correta é aceita.
    if bloqueado_ate and bloqueado_ate > agora:
        auditoria.registrar(con, usuario["id"], "login.bloqueado", "usuario", usuario["id"], None,
                            {"bloqueado_ate": usuario["bloqueado_ate"]})
        raise ErroNegocio(MENSAGEM_GENERICA)

    # RF-07: usuário desativado não entra. RF-01: contagem de falhas seguidas.
    if not usuario["ativo"] or not senha_confere(senha or "", usuario["senha_hash"]):
        with transacao(con):
            # Bloqueio vencido: a contagem recomeça.
            falhas = 0 if bloqueado_ate else usuario["falhas_login"]
            falhas += 1
            limite = parametros.obter(con, "PAR-04")
            novo_bloqueio = None
            # RF-01: atingiu PAR-04 falhas -> bloqueio por PAR-05 minutos.
            if falhas >= limite:
                novo_bloqueio = (agora + timedelta(minutes=parametros.obter(con, "PAR-05"))).isoformat()
                falhas = 0
            con.execute("UPDATE usuario SET falhas_login = ?, bloqueado_ate = ? WHERE id = ?",
                        (falhas, novo_bloqueio, usuario["id"]))
            auditoria.registrar(con, usuario["id"], "login.falha", "usuario", usuario["id"],
                                {"falhas_login": usuario["falhas_login"]},
                                {"falhas_login": falhas, "bloqueado_ate": novo_bloqueio,
                                 "motivo": "usuário desativado" if not usuario["ativo"] else "senha incorreta"})
        raise ErroNegocio(MENSAGEM_GENERICA)

    with transacao(con):
        # RF-01: login correto zera as falhas seguidas.
        con.execute("UPDATE usuario SET falhas_login = 0, bloqueado_ate = NULL WHERE id = ?", (usuario["id"],))
        auditoria.registrar(con, usuario["id"], "login.sucesso", "usuario", usuario["id"])
    return dict(um(con, "SELECT * FROM usuario WHERE id = ?", (usuario["id"],)))


# RF-41: aceite do termo de uso e privacidade (LGPD) no primeiro acesso.
def aceitar_termo(con, usuario):
    """RF-41: registra o aceite do termo de uso e privacidade."""
    with transacao(con):
        quando = relogio.agora_iso()
        con.execute("UPDATE usuario SET aceite_termo_em = ? WHERE id = ?", (quando, usuario["id"]))
        auditoria.registrar(con, usuario["id"], "usuario.aceite_termo", "usuario", usuario["id"],
                            {"aceite_termo_em": usuario.get("aceite_termo_em")}, {"aceite_termo_em": quando})


def carregar_usuario(con, usuario_id):
    linha = um(con, "SELECT u.*, o.razao_social AS organizacao_nome, o.tipo AS organizacao_tipo, "
                    "o.status AS organizacao_status FROM usuario u LEFT JOIN organizacao o ON o.id = u.organizacao_id "
                    "WHERE u.id = ?", (usuario_id,))
    return dict(linha) if linha else None
