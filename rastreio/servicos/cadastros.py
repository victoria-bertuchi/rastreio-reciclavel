"""Cadastros: organizações, materiais, usuários e metas (RF-03 a RF-08, RF-42)."""
import re
import secrets

from .. import relogio
from ..db import transacao, um, todos
from ..dominio import regras
from ..dominio.erros import ErroNegocio, ErroValidacao, NaoEncontrado
from . import auditoria, autenticacao, notificacoes
from .acesso import exigir_perfil, exigir_organizacao, negar

UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE",
       "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]
TIPOS_ORG = {"cooperativa": "Cooperativa", "empresa": "Empresa", "destinatario": "Destinatário",
             "gestora": "Gestora"}
STATUS_COOP = {"pendente": "Pendente", "ativo": "Ativo", "suspenso": "Suspenso"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validar_email(email, erros, campo="email", obrigatorio=True):
    email = (email or "").strip().lower()
    if not email:
        if obrigatorio:
            erros[campo] = "Informe o e-mail."
        return email
    if not EMAIL_RE.match(email) or len(email) > 254:
        erros[campo] = "Informe um e-mail válido (ex.: nome@dominio.com.br)."
    return email


# ---------------------------------------------------------------------------
# Organizações
# ---------------------------------------------------------------------------
# RF-03 / RF-04 / RF-05: validações comuns do cadastro de organizações.
def _validar_organizacao(con, dados, tipo, id_atual=None):
    erros = {}
    razao = (dados.get("razao_social") or "").strip()
    if len(razao) < 3:
        erros["razao_social"] = "Informe a razão social (mínimo de 3 caracteres)."
    cnpj = regras.somente_digitos(dados.get("cnpj"))
    # RF-03 / RF-04: CNPJ com dígitos verificadores válidos; duplicado é recusado (também por UNIQUE no banco).
    if not regras.cnpj_valido(cnpj):
        erros["cnpj"] = "CNPJ inválido: confira os 14 dígitos e os dígitos verificadores."
    else:
        existente = um(con, "SELECT id FROM organizacao WHERE cnpj = ?", (cnpj,))
        if existente and existente["id"] != id_atual:
            erros["cnpj"] = "Já existe uma organização cadastrada com este CNPJ."
    email = _validar_email(dados.get("email"), erros)
    municipio = (dados.get("municipio") or "").strip()
    uf = (dados.get("uf") or "").strip().upper()
    setor = (dados.get("setor") or "").strip()
    if tipo in ("cooperativa", "destinatario"):
        if not municipio:
            erros["municipio"] = "Informe o município."
        if uf not in UFS:
            erros["uf"] = "Selecione a UF."
    else:
        if uf and uf not in UFS:
            erros["uf"] = "Selecione uma UF válida."
    if tipo == "empresa" and not setor:
        erros["setor"] = "Informe o setor da empresa."
    if erros:
        raise ErroValidacao(erros)
    return {"razao_social": razao, "cnpj": cnpj, "email": email, "municipio": municipio or None,
            "uf": uf or None, "setor": setor or None}


# RF-03 / RF-04 / RF-05: cadastro de Cooperativa, Empresa e Destinatário (DECISOES D-04).
def criar_organizacao(con, usuario, tipo, dados, materiais_aceitos=None):
    """Cooperativas nascem com status 'pendente' (credenciamento pela Gestora, RF-03)."""
    exigir_perfil(con, usuario, "gestora", "admin", recurso="organizacao.criar")
    if tipo not in ("cooperativa", "empresa", "destinatario"):
        raise ErroNegocio("Tipo de organização inválido.")
    valores = _validar_organizacao(con, dados, tipo)
    # RF-05: o destinatário precisa ter materiais aceitos.
    if tipo == "destinatario" and not materiais_aceitos:
        raise ErroValidacao({"materiais": "Selecione ao menos um material aceito pelo destinatário."})
    valores.update(tipo=tipo, status="pendente" if tipo == "cooperativa" else "ativo",
                   criada_em=relogio.agora_iso())
    with transacao(con):
        cur = con.execute(
            "INSERT INTO organizacao (tipo, razao_social, cnpj, municipio, uf, email, setor, status, criada_em) "
            "VALUES (:tipo, :razao_social, :cnpj, :municipio, :uf, :email, :setor, :status, :criada_em)", valores)
        org_id = cur.lastrowid
        if tipo == "destinatario":
            _gravar_materiais_aceitos(con, org_id, materiais_aceitos)
            valores["materiais_aceitos"] = sorted(int(m) for m in materiais_aceitos)
        auditoria.registrar(con, usuario["id"], "organizacao.criar", "organizacao", org_id, None, valores)
    return org_id


def _gravar_materiais_aceitos(con, org_id, materiais):
    con.execute("DELETE FROM destinatario_material WHERE destinatario_id = ?", (org_id,))
    for m in {int(x) for x in materiais}:
        if not um(con, "SELECT id FROM material WHERE id = ?", (m,)):
            raise ErroNegocio("Material inválido.", campo="materiais")
        con.execute("INSERT INTO destinatario_material (destinatario_id, material_id) VALUES (?, ?)", (org_id, m))


def editar_organizacao(con, usuario, org_id, dados, materiais_aceitos=None):
    exigir_perfil(con, usuario, "gestora", "admin", recurso="organizacao.editar")
    org = obter_organizacao(con, org_id)
    valores = _validar_organizacao(con, dados, org["tipo"], id_atual=org_id)
    if org["tipo"] == "destinatario" and not materiais_aceitos:
        raise ErroValidacao({"materiais": "Selecione ao menos um material aceito pelo destinatário."})
    with transacao(con):
        con.execute("UPDATE organizacao SET razao_social=:razao_social, cnpj=:cnpj, municipio=:municipio, uf=:uf, "
                    "email=:email, setor=:setor WHERE id=:id", dict(valores, id=org_id))
        antes = dict(org)
        if org["tipo"] == "destinatario":
            antes["materiais_aceitos"] = materiais_do_destinatario(con, org_id)
            _gravar_materiais_aceitos(con, org_id, materiais_aceitos)
            valores["materiais_aceitos"] = sorted(int(m) for m in materiais_aceitos)
        auditoria.registrar(con, usuario["id"], "organizacao.editar", "organizacao", org_id, antes, valores)


# RF-03 / Seção 5.1: credenciamento; só a Gestora altera o status (pendente, ativo, suspenso).
def alterar_status_cooperativa(con, usuario, org_id, status):
    """RF-03: só a Gestora altera o status da Cooperativa."""
    exigir_perfil(con, usuario, "gestora", recurso="organizacao.status")
    org = obter_organizacao(con, org_id)
    if org["tipo"] != "cooperativa":
        raise ErroNegocio("Somente cooperativas têm status de credenciamento.")
    if status not in STATUS_COOP:
        raise ErroNegocio("Status inválido. Use pendente, ativo ou suspenso.", campo="status")
    if status == org["status"]:
        return
    with transacao(con):
        con.execute("UPDATE organizacao SET status = ? WHERE id = ?", (status, org_id))
        auditoria.registrar(con, usuario["id"], "organizacao.status", "organizacao", org_id,
                            {"status": org["status"]}, {"status": status})
        notificacoes.notificar_organizacao(con, org_id, f"O status da cooperativa foi alterado para "
                                                        f"'{STATUS_COOP[status]}' pela Gestora.")


def obter_organizacao(con, org_id):
    org = um(con, "SELECT * FROM organizacao WHERE id = ?", (org_id,))
    if org is None:
        raise NaoEncontrado("Organização não encontrada.")
    return org


def listar_organizacoes(con, tipo=None):
    if tipo:
        return todos(con, "SELECT * FROM organizacao WHERE tipo = ? ORDER BY razao_social", (tipo,))
    return todos(con, "SELECT * FROM organizacao ORDER BY tipo, razao_social")


def materiais_do_destinatario(con, dest_id):
    return [r["material_id"] for r in
            todos(con, "SELECT material_id FROM destinatario_material WHERE destinatario_id = ? ORDER BY 1",
                  (dest_id,))]


def destinatarios_com_materiais(con):
    dests = todos(con, "SELECT * FROM organizacao WHERE tipo = 'destinatario' ORDER BY razao_social")
    return [dict(d, materiais=materiais_do_destinatario(con, d["id"])) for d in dests]


# ---------------------------------------------------------------------------
# Materiais (RF-06)
# ---------------------------------------------------------------------------
def listar_materiais(con, somente_ativos=False):
    sql = "SELECT * FROM material" + (" WHERE ativo = 1" if somente_ativos else "") + " ORDER BY id"
    return todos(con, sql)


# RF-06: catálogo de materiais editável pelo Admin.
def salvar_material(con, usuario, nome, grupo, material_id=None):
    exigir_perfil(con, usuario, "admin", recurso="material.salvar")
    nome, grupo = (nome or "").strip(), (grupo or "").strip()
    erros = {}
    if len(nome) < 2:
        erros["nome"] = "Informe o nome do material."
    if len(grupo) < 2:
        erros["grupo"] = "Informe o grupo do material (ex.: Plástico)."
    existente = um(con, "SELECT id FROM material WHERE lower(nome) = lower(?)", (nome,))
    if existente and existente["id"] != material_id:
        erros["nome"] = "Já existe um material com este nome."
    if erros:
        raise ErroValidacao(erros)
    with transacao(con):
        if material_id is None:
            cur = con.execute("INSERT INTO material (nome, grupo, ativo) VALUES (?, ?, 1)", (nome, grupo))
            material_id = cur.lastrowid
            auditoria.registrar(con, usuario["id"], "material.criar", "material", material_id, None,
                                {"nome": nome, "grupo": grupo, "ativo": 1})
        else:
            antes = um(con, "SELECT * FROM material WHERE id = ?", (material_id,))
            if antes is None:
                raise NaoEncontrado("Material não encontrado.")
            con.execute("UPDATE material SET nome = ?, grupo = ? WHERE id = ?", (nome, grupo, material_id))
            auditoria.registrar(con, usuario["id"], "material.editar", "material", material_id, dict(antes),
                                {"nome": nome, "grupo": grupo})
    return material_id


# RF-06: inativar não apaga; o histórico dos lotes é mantido.
def alterar_ativo_material(con, usuario, material_id, ativo):
    """Material inativo não aparece em novos lotes e mantém o histórico (não é excluído)."""
    exigir_perfil(con, usuario, "admin", recurso="material.ativo")
    antes = um(con, "SELECT * FROM material WHERE id = ?", (material_id,))
    if antes is None:
        raise NaoEncontrado("Material não encontrado.")
    with transacao(con):
        con.execute("UPDATE material SET ativo = ? WHERE id = ?", (1 if ativo else 0, material_id))
        auditoria.registrar(con, usuario["id"], "material.ativo", "material", material_id,
                            {"ativo": antes["ativo"]}, {"ativo": 1 if ativo else 0})


# ---------------------------------------------------------------------------
# Usuários (RF-07, RF-42)
# ---------------------------------------------------------------------------
PERFIL_ORGANIZACAO = {"operador": "cooperativa", "empresa": "empresa", "gestora": "gestora"}


def listar_usuarios(con):
    return todos(con, "SELECT u.*, o.razao_social AS organizacao_nome FROM usuario u "
                      "LEFT JOIN organizacao o ON o.id = u.organizacao_id ORDER BY u.perfil, u.nome")


# RF-07: o Admin cria usuários. Seção 4: um perfil e uma organização por usuário. RNF-10: só nome e e-mail.
def criar_usuario(con, usuario, nome, email, perfil, organizacao_id, senha, _sem_controle=False):
    if not _sem_controle:
        exigir_perfil(con, usuario, "admin", recurso="usuario.criar")
    erros = {}
    nome = (nome or "").strip()
    if len(nome) < 2:
        erros["nome"] = "Informe o nome."
    email = _validar_email(email, erros)
    if email and um(con, "SELECT id FROM usuario WHERE email = ?", (email,)):
        erros["email"] = "Já existe um usuário com este e-mail."
    if perfil not in ("admin", "gestora", "verificador", "operador", "empresa"):
        erros["perfil"] = "Selecione um perfil válido."
    org_id = None
    if perfil in PERFIL_ORGANIZACAO:
        try:
            org_id = int(organizacao_id or 0)
        except ValueError:
            org_id = 0
        org = um(con, "SELECT * FROM organizacao WHERE id = ?", (org_id,))
        if org is None or org["tipo"] != PERFIL_ORGANIZACAO[perfil]:
            erros["organizacao_id"] = (f"O perfil exige uma organização do tipo "
                                       f"{TIPOS_ORG[PERFIL_ORGANIZACAO[perfil]]}.")
    try:
        autenticacao.validar_senha_nova(senha)
    except ErroNegocio as e:
        erros["senha"] = e.mensagem
    if erros:
        raise ErroValidacao(erros)
    with transacao(con):
        dados = {"nome": nome, "email": email, "perfil": perfil, "organizacao_id": org_id,
                 "senha_hash": autenticacao.gerar_hash(senha), "criado_em": relogio.agora_iso()}
        cur = con.execute("INSERT INTO usuario (nome, email, senha_hash, perfil, organizacao_id, ativo, criado_em) "
                          "VALUES (:nome, :email, :senha_hash, :perfil, :organizacao_id, 1, :criado_em)", dados)
        auditoria.registrar(con, usuario["id"] if usuario else None, "usuario.criar", "usuario", cur.lastrowid,
                            None, auditoria.sem_dados_pessoais(dados))
    return cur.lastrowid


def _obter_usuario(con, usuario_id):
    alvo = um(con, "SELECT * FROM usuario WHERE id = ?", (usuario_id,))
    if alvo is None:
        raise NaoEncontrado("Usuário não encontrado.")
    return alvo


# RF-07: desativar/reativar usuário.
def alterar_ativo_usuario(con, usuario, usuario_id, ativo):
    """RF-07: usuário desativado não entra; não é possível desativar o último Admin."""
    exigir_perfil(con, usuario, "admin", recurso="usuario.ativo")
    with transacao(con):
        alvo = _obter_usuario(con, usuario_id)
        # RF-07: "Não é possível desativar o último Admin".
        if not ativo and alvo["perfil"] == "admin" and alvo["ativo"]:
            n = um(con, "SELECT COUNT(*) AS n FROM usuario WHERE perfil = 'admin' AND ativo = 1")["n"]
            if n <= 1:
                raise ErroNegocio("Não é possível desativar o último Admin ativo.")
        con.execute("UPDATE usuario SET ativo = ? WHERE id = ?", (1 if ativo else 0, usuario_id))
        auditoria.registrar(con, usuario["id"], "usuario.ativo", "usuario", usuario_id,
                            {"ativo": alvo["ativo"]}, {"ativo": 1 if ativo else 0})


# RF-07: redefinição de senha pelo Admin.
def redefinir_senha(con, usuario, usuario_id, nova_senha=None):
    """RF-07: o Admin redefine a senha. Sem senha informada, gera uma temporária e a devolve."""
    exigir_perfil(con, usuario, "admin", recurso="usuario.senha")
    alvo = _obter_usuario(con, usuario_id)
    if alvo["anonimizado"]:
        raise ErroNegocio("Usuário anonimizado não pode ter a senha redefinida.")
    senha = nova_senha or secrets.token_urlsafe(9)
    autenticacao.validar_senha_nova(senha)
    with transacao(con):
        con.execute("UPDATE usuario SET senha_hash = ?, falhas_login = 0, bloqueado_ate = NULL WHERE id = ?",
                    (autenticacao.gerar_hash(senha), usuario_id))
        auditoria.registrar(con, usuario["id"], "usuario.redefinir_senha", "usuario", usuario_id)
    return senha


# RF-42 / RN-13: anonimização a pedido do titular; a auditoria é preservada.
def anonimizar_usuario(con, usuario, usuario_id):
    """RF-42: nome e e-mail substituídos; trilha de auditoria preservada (RN-13)."""
    exigir_perfil(con, usuario, "admin", recurso="usuario.anonimizar")
    with transacao(con):
        alvo = _obter_usuario(con, usuario_id)
        if alvo["anonimizado"]:
            raise ErroNegocio("Este usuário já foi anonimizado.")
        if alvo["perfil"] == "admin" and alvo["ativo"]:
            n = um(con, "SELECT COUNT(*) AS n FROM usuario WHERE perfil = 'admin' AND ativo = 1")["n"]
            if n <= 1:
                raise ErroNegocio("Não é possível anonimizar o último Admin ativo.")
        con.execute("UPDATE usuario SET nome = ?, email = ?, senha_hash = ?, ativo = 0, anonimizado = 1 WHERE id = ?",
                    (f"Usuário anonimizado #{usuario_id}", f"anonimizado-{usuario_id}@anonimizado.invalid",
                     autenticacao.gerar_hash(secrets.token_urlsafe(24)), usuario_id))
        auditoria.registrar(con, usuario["id"], "usuario.anonimizar", "usuario", usuario_id,
                            {"anonimizado": 0, "ativo": alvo["ativo"]}, {"anonimizado": 1, "ativo": 0})


# ---------------------------------------------------------------------------
# Metas (RF-08)
# ---------------------------------------------------------------------------
# RN-12: a Empresa vê só as próprias metas; Gestora e Admin veem todas.
def listar_metas(con, usuario, empresa_id=None):
    if usuario["perfil"] == "empresa":
        empresa_id = usuario["organizacao_id"]
    elif usuario["perfil"] not in ("gestora", "admin"):
        negar(con, usuario, "meta.listar")
    sql = ("SELECT m.*, mat.nome AS material_nome, o.razao_social AS empresa_nome FROM meta m "
           "JOIN material mat ON mat.id = m.material_id JOIN organizacao o ON o.id = m.empresa_id")
    if empresa_id:
        return todos(con, sql + " WHERE m.empresa_id = ? ORDER BY m.ano DESC, mat.nome", (empresa_id,))
    return todos(con, sql + " ORDER BY o.razao_social, m.ano DESC, mat.nome")


# RF-08: uma meta por empresa, material e ano; massa-alvo maior que zero (DECISOES D-20).
def definir_meta(con, usuario, ano, material_id, massa_alvo_kg, meta_id=None):
    """Uma meta por empresa, material e ano; valor maior que zero. A Empresa define as próprias metas."""
    exigir_perfil(con, usuario, "empresa", recurso="meta.definir")
    empresa_id = usuario["organizacao_id"]
    erros = {}
    try:
        ano = int(ano)
        if not 2000 <= ano <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        erros["ano"] = "Informe um ano válido (ex.: 2026)."
    try:
        massa_g = regras.kg_para_gramas(massa_alvo_kg, "a massa-alvo")
        if massa_g <= 0:
            erros["massa_alvo"] = "A massa-alvo deve ser maior que zero."
    except ErroNegocio as e:
        erros["massa_alvo"] = e.mensagem
        massa_g = None
    material = um(con, "SELECT * FROM material WHERE id = ?", (material_id,))
    if material is None:
        erros["material_id"] = "Selecione o material."
    if erros:
        raise ErroValidacao(erros)
    with transacao(con):
        existente = um(con, "SELECT * FROM meta WHERE empresa_id = ? AND material_id = ? AND ano = ?",
                       (empresa_id, material["id"], ano))
        if meta_id:
            atual = um(con, "SELECT * FROM meta WHERE id = ?", (meta_id,))
            if atual is None:
                raise NaoEncontrado("Meta não encontrada.")
            if atual["empresa_id"] != empresa_id:
                negar(con, usuario, f"meta:{meta_id}")
            if existente and existente["id"] != int(meta_id):
                raise ErroValidacao({"material_id": "Já existe meta para este material e ano."})
            con.execute("UPDATE meta SET ano = ?, material_id = ?, massa_alvo_g = ? WHERE id = ?",
                        (ano, material["id"], massa_g, meta_id))
            auditoria.registrar(con, usuario["id"], "meta.editar", "meta", meta_id, dict(atual),
                                {"ano": ano, "material_id": material["id"], "massa_alvo_g": massa_g})
            return int(meta_id)
        if existente:
            raise ErroValidacao({"material_id": "Já existe meta para este material e ano. Edite a meta existente."})
        cur = con.execute("INSERT INTO meta (empresa_id, material_id, ano, massa_alvo_g) VALUES (?, ?, ?, ?)",
                          (empresa_id, material["id"], ano, massa_g))
        auditoria.registrar(con, usuario["id"], "meta.criar", "meta", cur.lastrowid, None,
                            {"empresa_id": empresa_id, "material_id": material["id"], "ano": ano,
                             "massa_alvo_g": massa_g})
        return cur.lastrowid
