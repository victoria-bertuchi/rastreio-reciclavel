"""Testes da camada web (telas da Seção 10): RF-01, RF-02, RF-29, RF-30, RF-36, RF-41, RNF-02, RNF-05, RNF-11."""
import re

import pytest

from rastreio import relogio
from rastreio.db import conectar, um
from rastreio.demo import SENHA_DEMO, carregar


@pytest.fixture
def demo(app):
    con = conectar(app.config["BANCO"])
    carregar(con, saida=lambda *_: None)
    yield con
    con.close()


def csrf(cliente, url="/entrar"):
    html = cliente.get(url).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def entrar(cliente, email, senha=SENHA_DEMO):
    token = csrf(cliente)
    return cliente.post("/entrar", data={"email": email, "senha": senha, "csrf_token": token})


def post(cliente, url, dados=None, origem="/painel"):
    dados = dict(dados or {})
    dados["csrf_token"] = csrf(cliente, origem)
    return cliente.post(url, data=dados)


USUARIOS = {
    "admin": "admin@rastreio.demo", "gestora": "gestora@rastreio.demo", "verificador": "verificador@rastreio.demo",
    "operador": "operador.curitiba@rastreio.demo", "operador2": "operador.londrina@rastreio.demo",
    "empresa": "empresa.bebidas@rastreio.demo", "empresa2": "empresa.higiene@rastreio.demo",
}

PAGINAS = {
    "admin": ["/painel", "/lotes", "/verificacao", "/vitrine", "/reservas", "/comprovantes", "/metas", "/organizacoes",
              "/organizacoes?tipo=cooperativa", "/organizacoes/nova?tipo=destinatario", "/usuarios", "/materiais",
              "/materiais?editar=1", "/parametros", "/relatorios", "/auditoria", "/notificacoes", "/lotes/1",
              "/relatorios/lotes.csv", "/relatorios/gestora.csv", "/relatorios/comprovantes.csv"],
    "gestora": ["/painel", "/painel?de=2026-01-01&ate=2026-12-31", "/lotes", "/lotes?estado=Certificado", "/verificacao",
                "/vitrine", "/reservas", "/comprovantes", "/metas", "/organizacoes", "/organizacoes/2/editar",
                "/relatorios", "/auditoria", "/auditoria?entidade=lote&entidade_id=3", "/notificacoes"],
    "verificador": ["/painel", "/lotes", "/verificacao", "/notificacoes", "/lotes/3"],
    "operador": ["/painel", "/lotes", "/lotes?busca=CASO", "/lotes/novo", "/lotes/importar", "/lotes/modelo.csv",
                 "/vitrine", "/vitrine?ordem=preco", "/reservas", "/comprovantes", "/relatorios", "/notificacoes",
                 "/lotes/1", "/lotes/1/editar", "/relatorios/lotes.csv?separador=virgula"],
    "empresa": ["/painel", "/painel?ano=2026", "/vitrine", "/reservas", "/comprovantes", "/metas", "/relatorios",
                "/notificacoes", "/relatorios/comprovantes.csv?separador=tab"],
}


@pytest.mark.parametrize("perfil", list(PAGINAS))
def test_todas_as_telas_abrem_para_cada_perfil(app, demo, perfil):
    c = app.test_client()
    assert entrar(c, USUARIOS[perfil]).status_code == 302
    for url in PAGINAS[perfil]:
        r = c.get(url)
        assert r.status_code == 200, (perfil, url, r.status_code, r.get_data(as_text=True)[:500])
        if "csv" not in url:
            html = r.get_data(as_text=True)
            assert 'lang="pt-BR"' in html and "Simulação" in html or "SIMULAÇÃO" in html


@pytest.mark.parametrize("perfil,url", [("empresa", "/lotes"), ("empresa", "/lotes/1"), ("operador", "/usuarios"),
                                        ("operador", "/parametros"), ("verificador", "/vitrine"),
                                        ("gestora", "/usuarios"), ("empresa", "/auditoria"),
                                        ("operador2", "/lotes/1"), ("empresa2", "/relatorios/lotes.csv")])
def test_acesso_negado_403_em_portugues_e_auditado(app, demo, perfil, url):
    c = app.test_client()
    entrar(c, USUARIOS[perfil])
    antes = um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"]
    r = c.get(url)
    assert r.status_code == 403
    assert "Você não tem permissão" in r.get_data(as_text=True)
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"] == antes + 1


def test_post_negado_tambem_e_auditado(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["operador2"])
    lote = um(demo, "SELECT l.id FROM lote l JOIN organizacao o ON o.id = l.cooperativa_id "
                    "WHERE o.municipio = 'Curitiba' AND l.estado = 'Rascunho' LIMIT 1")["id"]
    antes = um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"]
    r = post(c, f"/lotes/{lote}/submeter")
    assert r.status_code == 403
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"] == antes + 1


def test_login_invalido_mensagem_generica(app, demo):
    c = app.test_client()
    r = entrar(c, USUARIOS["admin"], "senha-errada")
    assert r.status_code == 401
    assert "E-mail ou senha inválidos" in r.get_data(as_text=True)
    r = entrar(c, "ninguem@x.br", "x")
    assert "E-mail ou senha inválidos" in r.get_data(as_text=True)


def test_rotas_exigem_login(app, demo):
    c = app.test_client()
    r = c.get("/lotes")
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]


def test_csrf_obrigatorio(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    r = c.post("/lotes/1/submeter", data={})
    assert r.status_code == 400 and "formulário expirou" in r.get_data(as_text=True)
    r = c.post("/lotes/1/submeter", data={"csrf_token": "forjado"})
    assert r.status_code == 400


def test_sessao_expira_por_inatividade(app, demo, tempo):
    c = app.test_client()
    entrar(c, USUARIOS["empresa"])
    assert c.get("/painel").status_code == 200
    tempo.avancar(minutes=29)
    assert c.get("/painel").status_code == 200  # renova a atividade
    tempo.avancar(minutes=31)  # PAR-06 = 30 min sem uso
    r = c.get("/painel")
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]


def test_termo_obrigatorio_no_primeiro_acesso(app, demo):
    from rastreio.servicos import cadastros
    admin = dict(um(demo, "SELECT * FROM usuario WHERE perfil = 'admin'"))
    cadastros.criar_usuario(demo, admin, "Novo", "novo@x.br", "verificador", None, "SenhaNova1")
    c = app.test_client()
    entrar(c, "novo@x.br", "SenhaNova1")
    r = c.get("/lotes")
    assert r.status_code == 302 and r.headers["Location"].endswith("/termo")
    assert post(c, "/termo", {}, "/termo").status_code == 400
    assert post(c, "/termo", {"aceito": "sim"}, "/termo").status_code == 302
    assert c.get("/lotes").status_code == 200


def test_cabecalhos_de_seguranca_e_escape_xss(app, demo):
    from rastreio.servicos import lotes, autenticacao
    op = autenticacao.carregar_usuario(demo, um(demo, "SELECT id FROM usuario WHERE email = ?",
                                                (USUARIOS["operador"],))["id"])
    lote = dict(lotes.obter_lote(demo, 1))
    dados = {"data_venda": lote["data_venda"], "material_id": lote["material_id"], "peso_bruto": "10",
             "rejeito": "1", "destinatario_id": lote["destinatario_id"], "nfe": "7" * 44, "mtr": "XSS-1",
             "origem": "nacional", "observacoes": "<script>alert('x')</script>"}
    lid = lotes.criar_rascunho(demo, op, dados)
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    r = c.get(f"/lotes/{lid}")
    html = r.get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"


def test_fluxo_completo_pela_interface(app, demo):
    """Rascunho -> Submetido -> Em verificação -> Homologado -> Publicado -> Reservado -> Pago -> Certificado."""
    op, ver, emp = app.test_client(), app.test_client(), app.test_client()
    entrar(op, USUARIOS["operador"])
    entrar(ver, USUARIOS["verificador"])
    entrar(emp, USUARIOS["empresa"])
    dest = um(demo, "SELECT id FROM organizacao WHERE tipo = 'destinatario' ORDER BY id LIMIT 1")["id"]
    pet = um(demo, "SELECT id FROM material WHERE nome = 'Plástico PET'")["id"]
    hoje = relogio.hoje_local().isoformat()
    r = post(op, "/lotes/novo", {"data_venda": hoje, "material_id": pet, "peso_bruto": "1.000,000", "rejeito": "50",
                                 "destinatario_id": dest, "nfe": "5" * 44, "mtr": "MTR-UI-1", "origem": "nacional"},
             "/lotes/novo")
    assert r.status_code == 302
    lid = int(r.headers["Location"].rsplit("/", 1)[1])
    assert post(op, f"/lotes/{lid}/submeter").status_code == 302
    assert post(ver, f"/verificacao/{lid}/abrir", origem="/verificacao").status_code == 302
    assert "Em verificação" in op.get(f"/lotes/{lid}").get_data(as_text=True)
    post(ver, f"/verificacao/{lid}/homologar", {"peso_confirmado": "950"}, f"/lotes/{lid}")
    post(op, f"/lotes/{lid}/publicar", {"preco": "2,00"}, f"/lotes/{lid}")
    vitrine = emp.get("/vitrine").get_data(as_text=True)
    assert f"/vitrine/{lid}" in vitrine and "5" * 44 not in vitrine  # RF-22: sem NF-e
    assert "5" * 44 not in emp.get(f"/vitrine/{lid}").get_data(as_text=True)
    post(emp, f"/vitrine/{lid}/reservar", origem=f"/vitrine/{lid}")
    rid = um(demo, "SELECT id FROM reserva WHERE lote_id = ?", (lid,))["id"]
    post(op, f"/reservas/{rid}/aceitar", origem="/reservas")
    post(emp, f"/reservas/{rid}/pagamento", {"data_pagamento": hoje, "valor": "1.900,00"}, "/reservas")
    r = post(op, f"/reservas/{rid}/confirmar", origem="/reservas")
    assert r.status_code == 302
    cp = um(demo, "SELECT * FROM comprovante WHERE lote_id = ?", (lid,))
    assert cp["massa_liquida_g"] == 950_000  # 950 kg declarados; confirmado 950 (sem divergência)
    html = emp.get(f"/comprovantes/{cp['id']}").get_data(as_text=True)
    assert cp["hash"] in html and "SIMULAÇÃO ACADÊMICA" in html
    impresso = emp.get(f"/comprovantes/{cp['id']}/imprimir").get_data(as_text=True)  # RF-30
    for trecho in (cp["id"], cp["hash"], "950,000 kg", "R$ 1.900,00", "SIMULAÇÃO"):
        assert trecho in impresso
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (lid,))["estado"] == "Certificado"
    # outra empresa não vê o comprovante
    outra = app.test_client()
    entrar(outra, USUARIOS["empresa2"])
    assert outra.get(f"/comprovantes/{cp['id']}").status_code == 403


def test_homologado_com_peso_divergente_mostra_aviso(app, demo):
    """Divergência de 950 para 900 (5,3%) pede justificativa: o formulário retorna a mensagem."""
    ver = app.test_client()
    entrar(ver, USUARIOS["verificador"])
    lote = um(demo, "SELECT id FROM lote WHERE estado = 'Submetido' ORDER BY id LIMIT 1")["id"]
    post(ver, f"/verificacao/{lote}/abrir", origem="/verificacao")
    r = post(ver, f"/verificacao/{lote}/homologar", {"peso_confirmado": "1"}, f"/lotes/{lote}")
    assert r.status_code == 302
    html = ver.get(f"/lotes/{lote}").get_data(as_text=True)
    assert "Informe uma justificativa" in html


def test_formulario_com_erro_mantem_dados_e_indica_campos(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    r = post(c, "/lotes/novo", {"peso_bruto": "abc", "nfe": "123", "observacoes": "manter"}, "/lotes/novo")
    html = r.get_data(as_text=True)
    assert r.status_code == 400
    assert "Corrija os campos indicados" in html and 'aria-invalid="true"' in html and "manter" in html
    assert "44 dígitos" in html


def test_consulta_publica_sem_login(app, demo):
    cid = um(demo, "SELECT id FROM comprovante WHERE status = 'valido' LIMIT 1")["id"]
    cancelado = um(demo, "SELECT id FROM comprovante WHERE status = 'cancelado' LIMIT 1")["id"]
    c = app.test_client()
    html = c.get(f"/consulta?id={cid}").get_data(as_text=True)
    assert "VÁLIDO" in html and "R$" not in html.split("Consulta pública")[1].split("rodape")[0]
    assert "@" not in html.split("<main")[1].split("</main>")[0]
    assert "CANCELADO" in c.get(f"/consulta?id={cancelado}").get_data(as_text=True)
    assert c.get("/consulta?id=NAOEXISTE").status_code == 404


def test_parametro_pela_tela_exige_confirmacao(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["admin"])
    r = post(c, "/parametros", {"chave": "PAR-07", "valor": "10"}, "/parametros")
    assert r.status_code == 400 and "Confirme" in r.get_data(as_text=True)
    r = post(c, "/parametros", {"chave": "PAR-07", "valor": "10", "confirmar": "sim"}, "/parametros")
    assert r.status_code == 302
    assert um(demo, "SELECT valor FROM parametro WHERE chave = 'PAR-07'")["valor"] == "10"


def test_csv_lotes_utf8_e_separador(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    r = c.get("/relatorios/lotes.csv?separador=virgula")
    assert r.mimetype == "text/csv" and "charset=utf-8" in r.headers["Content-Type"]
    texto = r.data.decode("utf-8")
    assert texto.startswith("﻿ID,Estado")
    assert "Londrina" not in texto  # RN-12: só lotes da própria cooperativa


def test_auditoria_verificar_pela_tela(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["gestora"])
    r = post(c, "/auditoria/verificar", origem="/auditoria")
    assert r.status_code == 302
    assert "Cadeia íntegra" in c.get("/auditoria").get_data(as_text=True)


def test_notificacoes_visiveis_so_ao_destinatario(app, demo):
    nid = um(demo, "SELECT n.id FROM notificacao n JOIN usuario u ON u.id = n.usuario_id WHERE u.email = ?",
             (USUARIOS["empresa"],))["id"]
    c = app.test_client()
    entrar(c, USUARIOS["empresa2"])
    assert post(c, f"/notificacoes/{nid}/lida", {"lida": "1"}).status_code == 403
    c2 = app.test_client()
    entrar(c2, USUARIOS["empresa"])
    assert post(c2, f"/notificacoes/{nid}/lida", {"lida": "1"}).status_code == 302
    assert um(demo, "SELECT lida FROM notificacao WHERE id = ?", (nid,))["lida"] == 1


def test_erro_inesperado_vai_para_o_log_sem_detalhes_ao_usuario(app, demo, monkeypatch, tmp_path):
    from rastreio.servicos import paineis

    def quebra(*a, **k):
        raise ZeroDivisionError("detalhe interno secreto")
    monkeypatch.setattr(paineis, "painel_empresa", quebra)
    c = app.test_client()
    entrar(c, USUARIOS["empresa"])
    r = c.get("/painel")
    assert r.status_code == 500
    assert "detalhe interno secreto" not in r.get_data(as_text=True)
    log = (tmp_path / "logs" / "erros.log").read_text(encoding="utf-8")
    assert "detalhe interno secreto" in log and "usuário=" in log


def test_upload_anexo_pela_tela(app, demo):
    import io
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    lid = um(demo, "SELECT l.id FROM lote l JOIN usuario u ON u.organizacao_id = l.cooperativa_id "
                   "WHERE u.email = ? AND l.estado = 'Rascunho' LIMIT 1", (USUARIOS["operador"],))["id"]
    token = csrf(c, f"/lotes/{lid}")
    r = c.post(f"/lotes/{lid}/anexos", data={"csrf_token": token, "tipo": "nfe",
                                             "arquivo": (io.BytesIO(b"%PDF-1.4 x"), "nota.pdf")},
               content_type="multipart/form-data")
    assert r.status_code == 302
    aid = um(demo, "SELECT id FROM anexo WHERE lote_id = ?", (lid,))["id"]
    assert c.get(f"/anexos/{aid}").data.startswith(b"%PDF")
    outro = app.test_client()
    entrar(outro, USUARIOS["operador2"])
    assert outro.get(f"/anexos/{aid}").status_code == 403


def test_importacao_csv_pela_tela(app, demo):
    import io
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    modelo = c.get("/lotes/modelo.csv").data
    token = csrf(c, "/lotes/importar")
    r = c.post("/lotes/importar", data={"csrf_token": token, "arquivo": (io.BytesIO(modelo), "lotes.csv")},
               content_type="multipart/form-data")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Relatório de erros" in html  # CNPJ de exemplo não é de destinatário cadastrado


def test_formularios_de_cadastro_pela_tela(app, demo):
    from rastreio.dominio import regras
    adm, ges = app.test_client(), app.test_client()
    entrar(adm, USUARIOS["admin"])
    entrar(ges, USUARIOS["gestora"])
    # organização: erro mostra mensagens; sucesso redireciona
    r = post(ges, "/organizacoes/nova", {"tipo": "cooperativa", "razao_social": "X", "cnpj": "123"},
             "/organizacoes/nova?tipo=cooperativa")
    assert r.status_code == 400 and "CNPJ inválido" in r.get_data(as_text=True)
    cnpj = regras.gerar_cnpj("990000000001")
    r = post(ges, "/organizacoes/nova", {"tipo": "destinatario", "razao_social": "Dest Nova", "cnpj": cnpj,
                                         "email": "d@x.br", "municipio": "Cascavel", "uf": "PR", "materiais": ["1"]},
             "/organizacoes/nova?tipo=destinatario")
    assert r.status_code == 302
    oid = um(demo, "SELECT id FROM organizacao WHERE cnpj = ?", (cnpj,))["id"]
    r = post(ges, f"/organizacoes/{oid}/editar", {"razao_social": "Dest Nova 2", "cnpj": cnpj, "email": "d@x.br",
                                                  "municipio": "Cascavel", "uf": "PR", "materiais": ["1", "2"]},
             f"/organizacoes/{oid}/editar")
    assert r.status_code == 302
    pendente = um(demo, "SELECT id FROM organizacao WHERE tipo = 'cooperativa' AND status = 'pendente'")["id"]
    assert post(adm, f"/organizacoes/{pendente}/status", {"status": "ativo"}, "/organizacoes").status_code == 403
    assert post(ges, f"/organizacoes/{pendente}/status", {"status": "ativo"}, "/organizacoes").status_code == 302
    # usuários
    r = post(adm, "/usuarios", {"nome": "", "email": "ruim", "perfil": "operador", "senha": "1"}, "/usuarios")
    assert r.status_code == 400 and "Corrija" in r.get_data(as_text=True)
    r = post(adm, "/usuarios", {"nome": "Vera", "email": "vera@x.br", "perfil": "verificador", "senha": "SenhaBoa1"},
             "/usuarios")
    assert r.status_code == 302
    uid = um(demo, "SELECT id FROM usuario WHERE email = 'vera@x.br'")["id"]
    assert post(adm, f"/usuarios/{uid}/senha", {}, "/usuarios").status_code == 302
    assert post(adm, f"/usuarios/{uid}/ativo", {"ativo": "0"}, "/usuarios").status_code == 302
    assert post(adm, f"/usuarios/{uid}/anonimizar", {}, "/usuarios").status_code == 302
    assert um(demo, "SELECT anonimizado FROM usuario WHERE id = ?", (uid,))["anonimizado"] == 0
    assert post(adm, f"/usuarios/{uid}/anonimizar", {"confirmar": "sim"}, "/usuarios").status_code == 302
    assert um(demo, "SELECT anonimizado FROM usuario WHERE id = ?", (uid,))["anonimizado"] == 1
    # materiais
    assert post(adm, "/materiais", {"nome": "", "grupo": ""}, "/materiais").status_code == 400
    assert post(adm, "/materiais", {"nome": "Isopor", "grupo": "Plástico"}, "/materiais").status_code == 302
    mid = um(demo, "SELECT id FROM material WHERE nome = 'Isopor'")["id"]
    assert post(adm, f"/materiais/{mid}/ativo", {"ativo": "0"}, "/materiais").status_code == 302


def test_metas_pela_tela(app, demo):
    c = app.test_client()
    entrar(c, USUARIOS["empresa"])
    aco = um(demo, "SELECT id FROM material WHERE nome = 'Aço'")["id"]
    assert post(c, "/metas", {"ano": "2026", "material_id": aco, "massa_alvo": "0"}, "/metas").status_code == 400
    assert post(c, "/metas", {"ano": "2026", "material_id": aco, "massa_alvo": "1.000"}, "/metas").status_code == 302
    mid = um(demo, "SELECT id FROM meta WHERE material_id = ? AND ano = 2026", (aco,))["id"]
    assert "1000,000" in c.get(f"/metas?editar={mid}").get_data(as_text=True)
    assert post(c, "/metas", {"id": mid, "ano": "2026", "material_id": aco, "massa_alvo": "2.000"},
                "/metas").status_code == 302
    assert um(demo, "SELECT massa_alvo_g FROM meta WHERE id = ?", (mid,))["massa_alvo_g"] == 2_000_000


def test_acoes_de_comercio_pela_tela(app, demo):
    op, emp, ges = app.test_client(), app.test_client(), app.test_client()
    entrar(op, USUARIOS["operador"])
    entrar(emp, USUARIOS["empresa"])
    entrar(ges, USUARIOS["gestora"])
    coop = um(demo, "SELECT organizacao_id FROM usuario WHERE email = ?", (USUARIOS["operador"],))["organizacao_id"]
    pub = um(demo, "SELECT id FROM lote WHERE estado = 'Publicado' AND cooperativa_id = ?", (coop,))["id"]
    assert post(op, f"/lotes/{pub}/despublicar", origem=f"/lotes/{pub}").status_code == 302
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (pub,))["estado"] == "Homologado"
    post(op, f"/lotes/{pub}/publicar", {"preco": "0"}, f"/lotes/{pub}")
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (pub,))["estado"] == "Homologado"
    post(op, f"/lotes/{pub}/publicar", {"preco": "3,00"}, f"/lotes/{pub}")
    post(emp, f"/vitrine/{pub}/reservar", origem=f"/vitrine/{pub}")
    rid = um(demo, "SELECT id FROM reserva WHERE lote_id = ? AND estado = 'pendente'", (pub,))["id"]
    r = post(emp, f"/vitrine/{pub}/reservar", origem="/vitrine")  # segunda tentativa: mensagem clara
    assert "não está mais disponível" in emp.get("/vitrine").get_data(as_text=True) or r.status_code == 302
    assert post(op, f"/reservas/{rid}/recusar", origem="/reservas").status_code == 302
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (pub,))["estado"] == "Publicado"
    # cancelamento de comprovante pela tela
    cid = um(demo, "SELECT id FROM comprovante WHERE status = 'valido' LIMIT 1")["id"]
    assert post(emp, f"/comprovantes/{cid}/cancelar", {"motivo": "x"}, "/painel").status_code == 403
    post(ges, f"/comprovantes/{cid}/cancelar", {"motivo": ""}, f"/comprovantes/{cid}")
    assert um(demo, "SELECT status FROM comprovante WHERE id = ?", (cid,))["status"] == "valido"
    post(ges, f"/comprovantes/{cid}/cancelar", {"motivo": "teste de cancelamento"}, f"/comprovantes/{cid}")
    assert um(demo, "SELECT status FROM comprovante WHERE id = ?", (cid,))["status"] == "cancelado"


def test_clonar_e_editar_pela_tela(app, demo):
    op, ver = app.test_client(), app.test_client()
    entrar(op, USUARIOS["operador"])
    entrar(ver, USUARIOS["verificador"])
    coop = um(demo, "SELECT organizacao_id FROM usuario WHERE email = ?", (USUARIOS["operador"],))["organizacao_id"]
    rej = um(demo, "SELECT id FROM lote WHERE estado = 'Rejeitado' AND cooperativa_id = ?", (coop,))["id"]
    html = op.get(f"/lotes/{rej}/clonar").get_data(as_text=True)
    assert "Motivo da rejeição do lote original" in html
    form = {campo: re.search(rf'name="{campo}"[^>]*value="([^"]*)"', html).group(1)
            for campo in ("data_venda", "peso_bruto", "rejeito")}
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", form["data_venda"])  # Seção 5.2: dd/mm/aaaa
    form.update(material_id=um(demo, "SELECT material_id FROM lote WHERE id = ?", (rej,))["material_id"],
                destinatario_id=um(demo, "SELECT destinatario_id FROM lote WHERE id = ?", (rej,))["destinatario_id"],
                nfe="3" * 44, mtr="MTR-CLONE-UI", origem="nacional")
    r = post(op, f"/lotes/{rej}/clonar", form, f"/lotes/{rej}/clonar")
    assert r.status_code == 302
    novo = int(r.headers["Location"].rsplit("/", 1)[1])
    assert "Clonado do lote rejeitado" in op.get(f"/lotes/{novo}").get_data(as_text=True)
    form["observacoes"] = "editado"
    assert post(op, f"/lotes/{novo}/editar", form, f"/lotes/{novo}/editar").status_code == 302
    # rejeição pela tela
    sub = um(demo, "SELECT id FROM lote WHERE estado = 'Submetido' ORDER BY id DESC LIMIT 1")["id"]
    post(ver, f"/verificacao/{sub}/abrir", origem="/verificacao")
    post(ver, f"/verificacao/{sub}/rejeitar", {"motivo": "curto"}, f"/lotes/{sub}")
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (sub,))["estado"] == "Em verificação"
    post(ver, f"/verificacao/{sub}/rejeitar", {"motivo": "Documentação incompleta do MTR"}, f"/lotes/{sub}")
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (sub,))["estado"] == "Rejeitado"


def test_submeter_nfe_repetida_pela_tela_mostra_campo_e_lote(app, demo):
    op = app.test_client()
    entrar(op, USUARIOS["operador"])
    lid = um(demo, "SELECT id FROM lote WHERE observacoes LIKE 'CASO DE BORDA: NF-e repetida%'")["id"]
    assert "A submissão será impedida" in op.get(f"/lotes/{lid}").get_data(as_text=True)
    post(op, f"/lotes/{lid}/submeter", origem=f"/lotes/{lid}")
    html = op.get(f"/lotes/{lid}").get_data(as_text=True)
    assert "O número de NF-e já está em uso no lote nº" in html
    assert um(demo, "SELECT estado FROM lote WHERE id = ?", (lid,))["estado"] == "Rascunho"
    borda = um(demo, "SELECT id FROM lote WHERE observacoes LIKE 'CASO DE BORDA: rejeito%'")["id"]
    post(op, f"/lotes/{borda}/submeter", origem=f"/lotes/{borda}")
    assert "passa do limite de 30%" in op.get(f"/lotes/{borda}").get_data(as_text=True)


def test_linha_de_comando(tmp_path, monkeypatch, capsys):
    from rastreio.__main__ import main
    monkeypatch.setenv("RASTREIO_DADOS", str(tmp_path))
    assert main(["demo"]) == 0
    assert main(["demo"]) == 0
    assert main(["auditoria"]) == 0
    assert main(["expirar"]) == 0
    saida = capsys.readouterr().out
    assert "carregados" in saida and "já carregados" in saida and "Trilha íntegra" in saida


# ------------------------------------------------------------------ correções da revisão contra o documento
def test_editar_organizacao_da_gestora_sem_permissao_da_403_auditado(app, demo):
    """RF-02: recurso não permitido retorna 403 (antes retornava 404) e gera auditoria."""
    gestora_org = um(demo, "SELECT id FROM organizacao WHERE tipo = 'gestora'")["id"]
    c = app.test_client()
    entrar(c, USUARIOS["gestora"])
    antes = um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"]
    assert c.get(f"/organizacoes/{gestora_org}/editar").status_code == 403
    assert um(demo, "SELECT COUNT(*) AS n FROM evento_auditoria WHERE acao = 'acesso.negado'")["n"] == antes + 1
    adm = app.test_client()
    entrar(adm, USUARIOS["admin"])
    assert adm.get(f"/organizacoes/{gestora_org}/editar").status_code == 200


def test_verificador_nao_ve_dados_comerciais_do_lote(app, demo):
    """RN-12: o Verificador vê o lote, mas não reservas, empresas compradoras, valores ou comprovantes."""
    lote = um(demo, "SELECT lote_id FROM comprovante WHERE status = 'valido' LIMIT 1")["lote_id"]
    cp = um(demo, "SELECT id FROM comprovante WHERE lote_id = ? AND status = 'valido'", (lote,))["id"]
    ver = app.test_client()
    entrar(ver, USUARIOS["verificador"])
    html = ver.get(f"/lotes/{lote}").get_data(as_text=True)
    assert cp not in html and "<h2>Reservas</h2>" not in html
    ges = app.test_client()
    entrar(ges, USUARIOS["gestora"])
    assert cp in ges.get(f"/lotes/{lote}").get_data(as_text=True)


def test_campos_de_data_em_formato_brasileiro(app, demo):
    """Seção 5.2 / RNF-12: nenhum campo de data depende do idioma do navegador (sem type=date)."""
    for email, urls in ((USUARIOS["operador"], ["/lotes/novo", "/lotes", "/relatorios"]),
                        (USUARIOS["gestora"], ["/painel", "/relatorios"]),
                        (USUARIOS["empresa"], ["/reservas"])):
        c = app.test_client()
        entrar(c, email)
        for url in urls:
            html = c.get(url).get_data(as_text=True)
            assert 'type="date"' not in html, url
            assert 'placeholder="dd/mm/aaaa"' in html, url
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    html = c.get("/lotes?de=2026-01-01&ate=31/12/2026").get_data(as_text=True)
    assert 'value="01/01/2026"' in html and 'value="31/12/2026"' in html


def test_lote_criado_com_data_digitada_em_dd_mm_aaaa(app, demo):
    from rastreio import relogio
    c = app.test_client()
    entrar(c, USUARIOS["operador"])
    dest = um(demo, "SELECT id FROM organizacao WHERE tipo = 'destinatario' ORDER BY id LIMIT 1")["id"]
    pet = um(demo, "SELECT id FROM material WHERE nome = 'Plástico PET'")["id"]
    hoje = relogio.hoje_local().strftime("%d/%m/%Y")
    r = post(c, "/lotes/novo", {"data_venda": hoje, "material_id": pet, "peso_bruto": "100", "rejeito": "0",
                                "destinatario_id": dest, "nfe": "6" * 44, "mtr": "mtr livre 01", "origem": "nacional"},
             "/lotes/novo")
    assert r.status_code == 302
    lid = int(r.headers["Location"].rsplit("/", 1)[1])
    assert um(demo, "SELECT data_venda, mtr FROM lote WHERE id = ?", (lid,))["data_venda"] == relogio.hoje_local().isoformat()
    assert um(demo, "SELECT mtr FROM lote WHERE id = ?", (lid,))["mtr"] == "mtr livre 01"
