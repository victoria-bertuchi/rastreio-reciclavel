"""Controle de acesso por perfil (RF-02) e visibilidade por organização (RN-12)."""
from ..dominio.erros import AcessoNegado
from . import auditoria

ROTULOS_PERFIL = {
    "admin": "Admin",
    "gestora": "Gestora",
    "verificador": "Verificador",
    "operador": "Operador (Cooperativa)",
    "empresa": "Empresa",
}


# RF-02: acesso negado gera evento de auditoria e erro 403 em pt-BR.
def negar(con, usuario, recurso, mensagem=None):
    """Registra o evento de auditoria do acesso negado e lança AcessoNegado (HTTP 403)."""
    erro = AcessoNegado(mensagem or "Você não tem permissão para acessar este recurso.")
    erro.auditado = False
    if not con.in_transaction:
        auditoria.registrar(con, usuario["id"] if usuario else None, "acesso.negado", "recurso", recurso,
                            None, {"perfil": usuario["perfil"] if usuario else None})
        erro.auditado = True
    raise erro


# RF-02 / Seção 4: controle de acesso por perfil.
def exigir_perfil(con, usuario, *perfis, recurso=None):
    if usuario is None or usuario["perfil"] not in perfis:
        negar(con, usuario, recurso or "perfil:" + "|".join(perfis))


# RN-12: Gestora e Admin têm visão global; os demais, só a própria organização.
def exigir_organizacao(con, usuario, organizacao_id, recurso):
    """RN-12: o usuário só acessa dados da própria organização."""
    if usuario["perfil"] in ("gestora", "admin"):
        return
    if usuario.get("organizacao_id") != organizacao_id:
        negar(con, usuario, recurso)
