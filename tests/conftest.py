"""Fixtures dos testes. Cada teste usa um banco SQLite novo em pasta temporária."""
from datetime import datetime, timedelta, timezone

import pytest

from rastreio import relogio
from rastreio.app import criar_app
from rastreio.db import conectar, transacao
from rastreio.dominio import regras
from rastreio.servicos import autenticacao, cadastros, comercio, lotes, verificacao

autenticacao.ROUNDS_BCRYPT = 4  # acelera os testes; produção usa 12
SENHA = "Senha@123"


@pytest.fixture(autouse=True)
def _relogio_livre():
    yield
    relogio.liberar()


@pytest.fixture
def app(tmp_path):
    app = criar_app({"PASTA_DADOS": str(tmp_path), "EXPIRACAO_AUTOMATICA": False, "TESTING": True,
                     "SECRET_KEY": "chave-de-teste"})
    yield app


@pytest.fixture
def con(app):
    c = conectar(app.config["BANCO"])
    yield c
    c.close()


class Relogio:
    """Relógio controlável para testar prazos (RF-25, RF-01, sessão)."""

    def __init__(self):
        self.agora = datetime(2026, 6, 15, 15, 0, tzinfo=timezone.utc)
        relogio.fixar(lambda: self.agora)

    def avancar(self, **kwargs):
        self.agora += timedelta(**kwargs)


@pytest.fixture
def tempo():
    return Relogio()


class Cenario:
    """Organizações e usuários mínimos para os testes de serviço."""

    def __init__(self, con):
        self.con = con
        with transacao(con):
            for nome, grupo in [("Papel/papelão", "Papel"), ("Plástico PET", "Plástico"), ("PEAD", "Plástico"),
                                ("PP", "Plástico"), ("Filme plástico", "Plástico"), ("Vidro", "Vidro"),
                                ("Alumínio", "Metal"), ("Aço", "Metal")]:
                con.execute("INSERT INTO material (nome, grupo, ativo) VALUES (?, ?, 1)", (nome, grupo))
            cur = con.execute("INSERT INTO organizacao (tipo, razao_social, cnpj, status, criada_em) "
                              "VALUES ('gestora', 'Gestora Teste', ?, 'ativo', '2026-01-01')",
                              (regras.gerar_cnpj("110000000001"),))
            self.gestora_org = cur.lastrowid
        self.mat = {r["nome"]: r["id"] for r in con.execute("SELECT * FROM material")}
        self.admin = self.usuario("admin@t.br", "admin", None)
        self.gestora = self.usuario("gestora@t.br", "gestora", self.gestora_org)
        self.verificador = self.usuario("ver@t.br", "verificador", None)
        self.verificador2 = self.usuario("ver2@t.br", "verificador", None)
        self.coop = self.org("cooperativa", "Coop A", "120000000001", ativa=True)
        self.coop_b = self.org("cooperativa", "Coop B", "130000000001", ativa=True)
        self.empresa_org = self.org("empresa", "Empresa X", "140000000001")
        self.empresa_org_b = self.org("empresa", "Empresa Y", "150000000001")
        self.dest = self.org("destinatario", "Recicladora", "160000000001",
                             materiais=[self.mat["Plástico PET"], self.mat["Papel/papelão"], self.mat["Alumínio"]])
        self.operador = self.usuario("op@t.br", "operador", self.coop)
        self.operador_b = self.usuario("opb@t.br", "operador", self.coop_b)
        self.empresa = self.usuario("emp@t.br", "empresa", self.empresa_org)
        self.empresa_b = self.usuario("empb@t.br", "empresa", self.empresa_org_b)
        self._seq = 0

    def org(self, tipo, nome, base, ativa=False, materiais=None):
        dados = {"razao_social": nome, "cnpj": regras.gerar_cnpj(base), "email": f"{base}@t.br",
                 "municipio": "Curitiba", "uf": "PR", "setor": "Bebidas"}
        oid = cadastros.criar_organizacao(self.con, self.gestora if hasattr(self, "gestora") else None, tipo, dados,
                                          materiais) if hasattr(self, "gestora") else None
        if ativa:
            cadastros.alterar_status_cooperativa(self.con, self.gestora, oid, "ativo")
        return oid

    def usuario(self, email, perfil, org):
        uid = cadastros.criar_usuario(self.con, None, f"Usuário {perfil}", email, perfil, org, SENHA,
                                      _sem_controle=True)
        with transacao(self.con):
            self.con.execute("UPDATE usuario SET aceite_termo_em = '2026-01-01T00:00:00+00:00' WHERE id = ?", (uid,))
        return autenticacao.carregar_usuario(self.con, uid)

    def recarregar(self, u):
        return autenticacao.carregar_usuario(self.con, u["id"])

    def nfe(self):
        self._seq += 1
        return f"{self._seq:044d}"

    def dados_lote(self, **extra):
        self._seq += 1
        dados = {"data_venda": "2026-03-10", "material_id": self.mat["Plástico PET"], "peso_bruto": "1.000,000",
                 "rejeito": "100,000", "destinatario_id": self.dest, "nfe": f"{self._seq:044d}",
                 "mtr": f"MTR-{self._seq:05d}", "origem": "nacional", "observacoes": ""}
        dados.update(extra)
        return dados

    def lote(self, operador=None, **extra):
        return lotes.criar_rascunho(self.con, operador or self.operador, self.dados_lote(**extra))

    def lote_submetido(self, **extra):
        lid = self.lote(**extra)
        lotes.submeter(self.con, self.operador, lid)
        return lid

    def lote_homologado(self, peso="900", **extra):
        lid = self.lote_submetido(**extra)
        verificacao.abrir(self.con, self.verificador, lid)
        verificacao.homologar(self.con, self.verificador, lid, peso)
        return lid

    def lote_publicado(self, preco="2,00", **extra):
        lid = self.lote_homologado(**extra)
        comercio.publicar(self.con, self.operador, lid, preco)
        return lid

    def lote_certificado(self, empresa=None, **extra):
        empresa = empresa or self.empresa
        lid = self.lote_publicado(**extra)
        rid = comercio.reservar(self.con, empresa, lid)
        comercio.aceitar(self.con, self.operador, rid)
        r = comercio.obter_reserva(self.con, rid)
        comercio.informar_pagamento(self.con, empresa, rid, "2026-03-20",
                                    regras.formatar_brl(r["valor_total_centavos"]).replace("R$ ", ""))
        cid = comercio.confirmar_pagamento(self.con, self.operador, rid)
        return lid, rid, cid

    def estado(self, lid):
        return lotes.obter_lote(self.con, lid)["estado"]


@pytest.fixture
def cen(con, tempo):
    return Cenario(con)
