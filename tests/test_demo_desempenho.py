"""RF-43 / Seção 11 (dados de demonstração) e RNF-01 / RF-15 (desempenho com 10.000 lotes e 50 organizações)."""
import random
import time

import pytest

from rastreio.db import conectar, transacao, um
from rastreio.demo import carregar
from rastreio.dominio import regras
from rastreio.servicos import auditoria, comercio, lotes, paineis


@pytest.fixture
def demo(app):
    con = conectar(app.config["BANCO"])
    carregar(con, saida=lambda *_: None)
    yield con
    con.close()


def test_carga_pode_ser_repetida_sem_duplicar(app, demo):
    contagens = {t: um(demo, f"SELECT COUNT(*) AS n FROM {t}")["n"]
                 for t in ("organizacao", "usuario", "material", "lote", "reserva", "comprovante", "meta")}
    assert carregar(demo, saida=lambda *_: None) is False
    assert contagens == {t: um(demo, f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in contagens}


def test_secao_11_conteudo_minimo(demo):
    n = lambda sql, *p: um(demo, sql, p)["n"]
    for perfil in ("admin", "gestora", "verificador"):
        assert n("SELECT COUNT(*) AS n FROM usuario WHERE perfil = ?", perfil) == 1
    assert n("SELECT COUNT(*) AS n FROM organizacao WHERE tipo = 'cooperativa' AND status = 'ativo' AND uf = 'PR'") == 2
    assert n("SELECT COUNT(*) AS n FROM organizacao WHERE tipo = 'cooperativa' AND status = 'pendente' AND uf = 'PR'") == 1
    assert n("SELECT COUNT(*) AS n FROM organizacao WHERE tipo = 'empresa'") == 2
    assert n("SELECT COUNT(*) AS n FROM organizacao WHERE tipo = 'destinatario'") == 2
    assert n("SELECT COUNT(*) AS n FROM material WHERE ativo = 1") == 8
    from rastreio import relogio
    assert n("SELECT COUNT(*) AS n FROM meta WHERE ano = ?", relogio.hoje_local().year) >= 2
    assert n("SELECT COUNT(*) AS n FROM lote") >= 15
    # todos os CNPJs são válidos
    assert all(regras.cnpj_valido(r["cnpj"]) for r in demo.execute("SELECT cnpj FROM organizacao"))


def test_secao_11_cobre_todos_os_estados(demo):
    persistidos = {r["estado"] for r in demo.execute("SELECT DISTINCT estado FROM lote")}
    # 'Pago' é transitório (Pago -> Certificado na mesma transação, DECISOES D-17): aparece na trilha
    assert set(regras.ESTADOS) - {"Pago"} <= persistidos
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'lote.pago'")["n"] >= 1


def test_secao_11_casos_de_borda(demo):
    from decimal import Decimal
    # rejeito acima de PAR-01
    assert any(regras.rejeito_excede_limite(r["peso_bruto_g"], r["rejeito_g"], Decimal(30))
               for r in demo.execute("SELECT * FROM lote WHERE estado = 'Rascunho'"))
    # origem importada rejeitada
    assert um(demo, "SELECT COUNT(*) AS n FROM lote WHERE origem = 'importada' AND estado = 'Rejeitado' "
                    "AND motivo_rejeicao = 'origem importada'")["n"] == 1
    # tentativa de NF-e repetida: rascunho cuja submissão é barrada
    repetido = [r for r in demo.execute("SELECT * FROM lote WHERE estado = 'Rascunho'") if lotes.conflitos_unicidade(demo, r)]
    assert repetido and repetido[0]["observacoes"].startswith("CASO DE BORDA: NF-e repetida")
    # divergência acima de PAR-02 homologada com o menor peso e justificativa
    div = um(demo, "SELECT * FROM lote WHERE justificativa_divergencia IS NOT NULL")
    assert regras.divergencia_excede(div["peso_liquido_g"], div["peso_confirmado_g"], Decimal(5))
    assert div["peso_homologado_g"] == min(div["peso_liquido_g"], div["peso_confirmado_g"])
    # reserva prestes a expirar (menos de 1 hora)
    from rastreio import relogio
    pend = um(demo, "SELECT * FROM reserva WHERE estado = 'pendente'")
    restante = (relogio.de_iso(pend["expira_em"]) - relogio.agora()).total_seconds()
    assert 0 < restante <= 3600
    # comprovante cancelado
    assert um(demo, "SELECT COUNT(*) AS n FROM comprovante WHERE status = 'cancelado'")["n"] == 1
    assert auditoria.verificar_cadeia(demo)["ok"]


# ------------------------------------------------------------------ RNF-01 / RF-15
@pytest.fixture
def volume(cen):
    """10.000 lotes distribuídos entre 50 organizações (inseridos em massa diretamente no banco)."""
    con = cen.con
    orgs = []
    with transacao(con):
        for i in range(44):  # + 6 organizações do cenário = 50
            cur = con.execute("INSERT INTO organizacao (tipo, razao_social, cnpj, municipio, uf, status, criada_em) "
                              "VALUES ('cooperativa', ?, ?, 'Cidade', 'PR', 'ativo', '2026-01-01')",
                              (f"Coop {i}", regras.gerar_cnpj(f"5{i:011d}")))
            orgs.append(cur.lastrowid)
        orgs += [cen.coop, cen.coop_b]
        estados = ["Rascunho", "Submetido", "Homologado", "Publicado", "Certificado", "Rejeitado"]
        rnd = random.Random(42)
        linhas = []
        for i in range(10_000):
            estado = estados[i % len(estados)]
            bruto = rnd.randint(100_000, 5_000_000)
            linhas.append((orgs[i % len(orgs)], cen.mat["Plástico PET"], cen.dest, f"2026-{1 + i % 6:02d}-{1 + i % 28:02d}",
                           bruto, bruto // 10, bruto - bruto // 10, bruto - bruto // 10 if estado not in ("Rascunho", "Submetido") else None,
                           f"{i:044d}", f"M{i:07d}", "nacional", estado,
                           150 if estado in ("Publicado", "Certificado") else None, "2026-01-01", "2026-01-01"))
        con.executemany("INSERT INTO lote (cooperativa_id, material_id, destinatario_id, data_venda, peso_bruto_g, "
                        "rejeito_g, peso_liquido_g, peso_homologado_g, nfe, mtr, origem, estado, preco_kg_centavos, "
                        "criado_em, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    con.execute("ANALYZE")
    assert um(con, "SELECT COUNT(*) AS n FROM organizacao")["n"] == 50
    return cen


def _cronometrar(funcao):
    inicio = time.perf_counter()
    funcao()
    return time.perf_counter() - inicio


def test_desempenho_listagens_e_paineis(volume):
    cen = volume
    medicoes = {
        "listar (gestora, todos)": lambda: lotes.listar(cen.con, cen.gestora, {}, pagina=1),
        "listar (filtro estado+material+período)": lambda: lotes.listar(
            cen.con, cen.gestora, {"estado": "Publicado", "material_id": cen.mat["Plástico PET"], "de": "01/02/2026",
                                   "ate": "30/04/2026"}, pagina=3),
        "listar (cooperativa, última página)": lambda: lotes.listar(cen.con, cen.operador, {}, pagina=10),
        "busca textual": lambda: lotes.listar(cen.con, cen.gestora, {"busca": "M00099"}),
        "vitrine": lambda: comercio.vitrine(cen.con, cen.empresa, {"ordem": "preco"}),
        "painel cooperativa": lambda: paineis.painel_cooperativa(cen.con, cen.operador),
        "painel gestora": lambda: paineis.painel_gestora(cen.con, cen.gestora),
        "painel empresa": lambda: paineis.painel_empresa(cen.con, cen.empresa),
    }
    assert lotes.listar(cen.con, cen.gestora, {})[1] == 10_000
    assert comercio.vitrine(cen.con, cen.empresa)[1] == 10_000 // 6 + 1
    tempos = {nome: _cronometrar(f) for nome, f in medicoes.items()}
    print("\nRNF-01 (ms): " + ", ".join(f"{k}={v * 1000:.1f}" for k, v in tempos.items()))
    assert all(t < 2.0 for t in tempos.values()), tempos


def test_desempenho_pela_tela(app, volume):
    """Mede a requisição HTTP completa da listagem e da vitrine (servidor de teste, sem navegador)."""
    import re
    c = app.test_client()
    html = c.get("/entrar").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    c.post("/entrar", data={"email": "gestora@t.br", "senha": "Senha@123", "csrf_token": token})
    for url in ("/lotes", "/lotes?estado=Certificado&pagina=50", "/vitrine", "/painel"):
        inicio = time.perf_counter()
        r = c.get(url)
        duracao = time.perf_counter() - inicio
        assert r.status_code == 200 and duracao < 2.0, (url, duracao)


def test_carga_demo_audita_todas_as_alteracoes(demo):
    """RNF-09: aceite do termo e materiais dos destinatários da carga também geram eventos."""
    usuarios = um(demo, "SELECT COUNT(*) AS n FROM usuario")["n"]
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'usuario.aceite_termo'")["n"] == usuarios
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'demo.destinatario_materiais'")["n"] == 2
