"""RF-01 a RF-08, RF-40, RF-41, RF-42, RN-13 (anonimização), RNF-02 (hash de senha)."""
import pytest

from rastreio.db import um
from rastreio.dominio import regras
from rastreio.dominio.erros import AcessoNegado, ErroNegocio, ErroValidacao
from rastreio.servicos import auditoria, autenticacao, cadastros, parametros
from rastreio.servicos.autenticacao import MENSAGEM_GENERICA
from conftest import SENHA


# ------------------------------------------------------------------ RF-01 / RNF-02
def test_login_valido_e_senha_com_bcrypt(cen):
    u = autenticacao.autenticar(cen.con, "OP@t.br", SENHA)
    assert u["id"] == cen.operador["id"]
    assert u["senha_hash"].startswith("$2b$") and SENHA not in u["senha_hash"]


def test_login_invalido_mensagem_generica(cen):
    for email, senha in (("op@t.br", "errada"), ("naoexiste@t.br", SENHA)):
        with pytest.raises(ErroNegocio) as e:
            autenticacao.autenticar(cen.con, email, senha)
        assert e.value.mensagem == MENSAGEM_GENERICA


def test_bloqueio_apos_falhas_e_liberacao(cen, tempo):
    for _ in range(4):
        with pytest.raises(ErroNegocio):
            autenticacao.autenticar(cen.con, "op@t.br", "errada")
    autenticacao.autenticar(cen.con, "op@t.br", SENHA)  # 4 falhas não bloqueiam; sucesso zera a contagem
    for _ in range(5):  # PAR-04 = 5 falhas seguidas
        with pytest.raises(ErroNegocio):
            autenticacao.autenticar(cen.con, "op@t.br", "errada")
    with pytest.raises(ErroNegocio) as e:  # bloqueado mesmo com a senha certa
        autenticacao.autenticar(cen.con, "op@t.br", SENHA)
    assert e.value.mensagem == MENSAGEM_GENERICA
    tempo.avancar(minutes=14, seconds=59)
    with pytest.raises(ErroNegocio):
        autenticacao.autenticar(cen.con, "op@t.br", SENHA)
    tempo.avancar(seconds=2)  # PAR-05 = 15 minutos
    assert autenticacao.autenticar(cen.con, "op@t.br", SENHA)["id"] == cen.operador["id"]


def test_bloqueio_respeita_parametros(cen, tempo):
    parametros.alterar(cen.con, cen.admin, "PAR-04", "2", True)
    parametros.alterar(cen.con, cen.admin, "PAR-05", "1", True)
    for _ in range(2):
        with pytest.raises(ErroNegocio):
            autenticacao.autenticar(cen.con, "op@t.br", "x")
    with pytest.raises(ErroNegocio):
        autenticacao.autenticar(cen.con, "op@t.br", SENHA)
    tempo.avancar(minutes=1, seconds=1)
    autenticacao.autenticar(cen.con, "op@t.br", SENHA)


# ------------------------------------------------------------------ RF-03 / RF-04 / RF-05
def _org(base, **extra):
    d = {"razao_social": "Nova Coop", "cnpj": regras.gerar_cnpj(base), "email": "c@x.br", "municipio": "Curitiba",
         "uf": "PR", "setor": "Bebidas"}
    d.update(extra)
    return d


def test_cooperativa_nasce_pendente_e_cnpj_validado(cen):
    oid = cadastros.criar_organizacao(cen.con, cen.gestora, "cooperativa", _org("170000000001"))
    assert cadastros.obter_organizacao(cen.con, oid)["status"] == "pendente"
    with pytest.raises(ErroValidacao) as e:
        cadastros.criar_organizacao(cen.con, cen.gestora, "cooperativa", _org("190000000001", cnpj="11.222.333/0001-80"))
    assert "cnpj" in e.value.erros
    with pytest.raises(ErroValidacao) as e:  # duplicado
        cadastros.criar_organizacao(cen.con, cen.admin, "empresa", _org("170000000001"))
    assert "Já existe" in e.value.erros["cnpj"]


def test_cnpj_unico_tambem_no_banco(cen):
    import sqlite3
    cnpj = um(cen.con, "SELECT cnpj FROM organizacao WHERE id = ?", (cen.coop,))["cnpj"]
    with pytest.raises(sqlite3.IntegrityError):
        cen.con.execute("INSERT INTO organizacao (tipo, razao_social, cnpj, criada_em) VALUES ('empresa', 'x', ?, 'x')",
                        (cnpj,))


def test_empresa_mesmas_validacoes_de_cnpj(cen):
    with pytest.raises(ErroValidacao):
        cadastros.criar_organizacao(cen.con, cen.gestora, "empresa", _org("190000000001", cnpj="00000000000000"))


def test_so_gestora_altera_status(cen):
    for u in (cen.admin, cen.operador, cen.empresa, cen.verificador):
        with pytest.raises(AcessoNegado):
            cadastros.alterar_status_cooperativa(cen.con, u, cen.coop, "suspenso")
    cadastros.alterar_status_cooperativa(cen.con, cen.gestora, cen.coop, "suspenso")
    assert cadastros.obter_organizacao(cen.con, cen.coop)["status"] == "suspenso"
    ev = um(cen.con, "SELECT * FROM evento_auditoria WHERE acao = 'acesso.negado' ORDER BY id DESC LIMIT 1")
    assert ev is not None


def test_destinatario_exige_materiais(cen):
    with pytest.raises(ErroValidacao):
        cadastros.criar_organizacao(cen.con, cen.gestora, "destinatario", _org("180000000001"), [])


def test_operador_nao_cadastra_organizacao(cen):
    with pytest.raises(AcessoNegado):
        cadastros.criar_organizacao(cen.con, cen.operador, "empresa", _org("180000000001"))


# ------------------------------------------------------------------ RF-06
def test_material_inativo_preserva_historico(cen):
    lid = cen.lote()
    cadastros.alterar_ativo_material(cen.con, cen.admin, cen.mat["Plástico PET"], False)
    assert all(m["nome"] != "Plástico PET" for m in cadastros.listar_materiais(cen.con, somente_ativos=True))
    assert um(cen.con, "SELECT material_id FROM lote WHERE id = ?", (lid,))["material_id"] == cen.mat["Plástico PET"]
    with pytest.raises(AcessoNegado):
        cadastros.alterar_ativo_material(cen.con, cen.gestora, cen.mat["Vidro"], False)


def test_material_nome_unico(cen):
    with pytest.raises(ErroValidacao):
        cadastros.salvar_material(cen.con, cen.admin, "vidro", "Vidro")
    mid = cadastros.salvar_material(cen.con, cen.admin, "Isopor", "Plástico")
    cadastros.salvar_material(cen.con, cen.admin, "EPS", "Plástico", mid)


# ------------------------------------------------------------------ RF-07
def test_usuario_desativado_nao_entra(cen):
    cadastros.alterar_ativo_usuario(cen.con, cen.admin, cen.operador["id"], False)
    with pytest.raises(ErroNegocio) as e:
        autenticacao.autenticar(cen.con, "op@t.br", SENHA)
    assert e.value.mensagem == MENSAGEM_GENERICA


def test_nao_desativa_ultimo_admin(cen):
    with pytest.raises(ErroNegocio):
        cadastros.alterar_ativo_usuario(cen.con, cen.admin, cen.admin["id"], False)
    outro = cadastros.criar_usuario(cen.con, cen.admin, "Admin 2", "a2@t.br", "admin", None, SENHA)
    cadastros.alterar_ativo_usuario(cen.con, cen.admin, cen.admin["id"], False)
    with pytest.raises(ErroNegocio):
        cadastros.alterar_ativo_usuario(cen.con, cen.admin, outro, False)


def test_redefinir_senha(cen):
    nova = cadastros.redefinir_senha(cen.con, cen.admin, cen.empresa["id"])
    assert autenticacao.autenticar(cen.con, "emp@t.br", nova)
    with pytest.raises(AcessoNegado):
        cadastros.redefinir_senha(cen.con, cen.gestora, cen.empresa["id"])


def test_usuario_exige_organizacao_do_tipo_certo(cen):
    with pytest.raises(ErroValidacao) as e:
        cadastros.criar_usuario(cen.con, cen.admin, "X", "x@t.br", "operador", cen.empresa_org, SENHA)
    assert "organizacao_id" in e.value.erros
    with pytest.raises(ErroValidacao):
        cadastros.criar_usuario(cen.con, cen.admin, "X", "op@t.br", "verificador", None, "curta")


# ------------------------------------------------------------------ RF-08
def test_meta_unica_e_maior_que_zero(cen):
    cadastros.definir_meta(cen.con, cen.empresa, 2026, cen.mat["Vidro"], "1.000")
    with pytest.raises(ErroValidacao):
        cadastros.definir_meta(cen.con, cen.empresa, 2026, cen.mat["Vidro"], "500")
    with pytest.raises(ErroValidacao):
        cadastros.definir_meta(cen.con, cen.empresa, 2026, cen.mat["Aço"], "0")
    cadastros.definir_meta(cen.con, cen.empresa_b, 2026, cen.mat["Vidro"], "10")  # outra empresa pode
    with pytest.raises(AcessoNegado):
        cadastros.definir_meta(cen.con, cen.operador, 2026, cen.mat["Aço"], "10")
    metas = cadastros.listar_metas(cen.con, cen.empresa)
    assert len(metas) == 1  # RN-12: só as da própria empresa


# ------------------------------------------------------------------ RF-40
def test_parametro_exige_confirmacao_faixa_e_auditoria(cen):
    with pytest.raises(ErroNegocio):
        parametros.alterar(cen.con, cen.admin, "PAR-01", "25", False)
    with pytest.raises(ErroNegocio):
        parametros.alterar(cen.con, cen.admin, "PAR-01", "150", True)
    with pytest.raises(ErroNegocio):
        parametros.alterar(cen.con, cen.admin, "PAR-03", "2,5", True)
    with pytest.raises(AcessoNegado):
        parametros.alterar(cen.con, cen.gestora, "PAR-01", "25", True)
    parametros.alterar(cen.con, cen.admin, "PAR-01", "25", True)
    assert str(parametros.obter(cen.con, "PAR-01")) == "25"
    ev = um(cen.con, "SELECT * FROM evento_auditoria WHERE acao = 'parametro.alterar' ORDER BY id DESC")
    assert '"30"' in ev["antes"] and '"25"' in ev["depois"]


def test_parametro_fatores(cen):
    parametros.alterar(cen.con, cen.admin, "PAR-09", '{"Vidro": "0,5"}', True)
    assert str(parametros.obter(cen.con, "PAR-09")["Vidro"]) == "0.5"
    with pytest.raises(ErroNegocio):
        parametros.alterar(cen.con, cen.admin, "PAR-09", "não é json", True)


# ------------------------------------------------------------------ RF-41
def test_aceite_do_termo(cen):
    u = dict(cen.empresa, aceite_termo_em=None)
    autenticacao.aceitar_termo(cen.con, u)
    assert cen.recarregar(cen.empresa)["aceite_termo_em"]


# ------------------------------------------------------------------ RF-42 / RN-13 / RNF-10
def test_anonimizacao_preserva_auditoria(cen):
    antes = um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE usuario_id = ?", (cen.empresa["id"],))["n"]
    cadastros.anonimizar_usuario(cen.con, cen.admin, cen.empresa["id"])
    u = cen.recarregar(cen.empresa)
    assert u["nome"].startswith("Usuário anonimizado") and "emp@t.br" != u["email"] and not u["ativo"]
    depois = um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE usuario_id = ?",
                (cen.empresa["id"],))["n"]
    assert depois == antes
    assert auditoria.verificar_cadeia(cen.con)["ok"]
    # a trilha não guarda o e-mail nem o nome do usuário
    assert um(cen.con, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE antes LIKE '%emp@t.br%' "
                       "OR depois LIKE '%emp@t.br%'")["n"] == 0
    with pytest.raises(ErroNegocio):
        autenticacao.autenticar(cen.con, "emp@t.br", SENHA)


def test_senha_sem_politica_de_tamanho_mas_obrigatoria(cen):
    """Revisão: o documento não define tamanho mínimo de senha; ela só precisa ser informada (DECISOES D-06)."""
    uid = cadastros.criar_usuario(cen.con, cen.admin, "Curta", "curta@t.br", "verificador", None, "abc")
    assert autenticacao.autenticar(cen.con, "curta@t.br", "abc")["id"] == uid
    with pytest.raises(ErroValidacao) as e:
        cadastros.criar_usuario(cen.con, cen.admin, "Vazia", "vazia@t.br", "verificador", None, "   ")
    assert "senha" in e.value.erros


def test_inicializacao_dos_parametros_gera_auditoria(cen):
    """RNF-09: a gravação dos valores padrão da Seção 12 aparece na trilha."""
    ev = um(cen.con, "SELECT * FROM evento_auditoria WHERE acao = 'parametro.inicializar'")
    assert ev is not None and '"PAR-01": "30"' in ev["depois"]
