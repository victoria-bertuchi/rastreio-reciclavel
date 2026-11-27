"""Rotas da aplicação (Seção 10). A lógica fica nos serviços; aqui só há tradução HTTP <-> serviço."""
import os
from functools import wraps

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)

from .. import relogio
from ..db import um, todos
from ..dominio import regras
from ..dominio.erros import ErroNegocio, ErroValidacao, NaoEncontrado
from ..servicos import (auditoria, autenticacao, cadastros, comercio, importacao, lotes, notificacoes, paineis,
                        parametros, verificacao)
from ..servicos.acesso import exigir_perfil

bp = Blueprint("web", __name__)


def con():
    return current_app.obter_con()


def usuario():
    return g.usuario


# RF-02: decorador que restringe cada rota aos perfis da Seção 4.
def perfis(*permitidos):
    """RF-02: decora rotas restritas a perfis; outro perfil recebe 403 com auditoria."""
    def decorador(f):
        @wraps(f)
        def interno(*args, **kwargs):
            exigir_perfil(con(), usuario(), *permitidos, recurso=request.path)
            return f(*args, **kwargs)
        return interno
    return decorador


def erros_de(e):
    if isinstance(e, ErroValidacao):
        return e.erros
    return {e.campo or "_geral": e.mensagem}


def pagina_atual():
    try:
        return max(1, int(request.args.get("pagina", 1)))
    except ValueError:
        return 1


def csv_resposta(conteudo, nome):
    return Response(conteudo.encode("utf-8"), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# =============================================================================
# Acesso
# =============================================================================
@bp.route("/")
def inicio():
    if usuario():
        return redirect(url_for("web.painel"))
    return redirect(url_for("web.login"))


# RF-01: tela de login.
@bp.route("/entrar", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        try:
            u = autenticacao.autenticar(con(), request.form.get("email"), request.form.get("senha"))
            session.clear()
            session["uid"] = u["id"]
            session["ultimo_acesso"] = relogio.agora_iso()
            proximo = request.args.get("proximo", "")
            if not proximo.startswith("/") or proximo.startswith("//"):
                proximo = url_for("web.painel")
            return redirect(proximo)
        except ErroNegocio as e:
            erro = e.mensagem
    return render_template("login.html", erro=erro, email=request.form.get("email", "")), (401 if erro else 200)


@bp.route("/sair", methods=["POST"])
def sair():
    if usuario():
        auditoria.registrar(con(), usuario()["id"], "logout", "usuario", usuario()["id"])
    session.clear()
    flash("Você saiu do sistema.", "sucesso")
    return redirect(url_for("web.login"))


# RF-41: termo de uso e privacidade (LGPD).
@bp.route("/termo", methods=["GET", "POST"])
def termo():
    if request.method == "POST":
        if request.form.get("aceito") != "sim":
            return render_template("termo.html", erro="Para usar o sistema é necessário aceitar o termo."), 400
        autenticacao.aceitar_termo(con(), usuario())
        flash("Termo aceito. Bem-vindo(a)!", "sucesso")
        return redirect(url_for("web.painel"))
    return render_template("termo.html")


# =============================================================================
# Painéis (RF-32 a RF-35)
# =============================================================================
# RF-32 a RF-35: painel por perfil.
@bp.route("/painel")
def painel():
    u = usuario()
    c = con()
    ctx = {}
    if u["perfil"] == "empresa":
        ano = request.args.get("ano", type=int)
        ctx["metas"] = paineis.painel_empresa(c, u, ano)
        ctx["ano"] = ano
        ctx["emissoes"] = paineis.emissoes_evitadas(c, u)
    elif u["perfil"] == "operador":
        ctx["painel"] = paineis.painel_cooperativa(c, u)
        ctx["emissoes"] = paineis.emissoes_evitadas(c, u)
    elif u["perfil"] in ("gestora", "admin"):
        de, ate = request.args.get("de"), request.args.get("ate")
        try:
            ctx["painel"] = paineis.painel_gestora(c, u, de, ate)
        except ErroNegocio as e:
            flash(e.mensagem, "erro")
            ctx["painel"] = paineis.painel_gestora(c, u)
        ctx["de"], ctx["ate"] = de or "", ate or ""
        ctx["emissoes"] = paineis.emissoes_evitadas(c, u)
    elif u["perfil"] == "verificador":
        ctx["fila"] = verificacao.fila(c, u)
    return render_template("painel.html", **ctx)


# =============================================================================
# Cadastros: organizações (RF-03 a RF-05)
# =============================================================================
# RF-03 a RF-05: cadastros de organizações.
@bp.route("/organizacoes")
@perfis("gestora", "admin")
def organizacoes():
    tipo = request.args.get("tipo") or None
    return render_template("organizacoes.html", orgs=cadastros.listar_organizacoes(con(), tipo), tipo=tipo,
                           tipos=cadastros.TIPOS_ORG, status=cadastros.STATUS_COOP)


def _form_organizacao(tipo, org=None, form=None, erros=None, materiais_sel=None):
    return render_template("organizacao_form.html", tipo=tipo, org=org, form=form or {}, erros=erros or {},
                           ufs=cadastros.UFS, tipos=cadastros.TIPOS_ORG, materiais=cadastros.listar_materiais(con()),
                           materiais_sel=materiais_sel or [])


@bp.route("/organizacoes/nova", methods=["GET", "POST"])
@perfis("gestora", "admin")
def organizacao_nova():
    tipo = request.values.get("tipo", "cooperativa")
    if tipo not in ("cooperativa", "empresa", "destinatario"):
        abort(404)
    if request.method == "POST":
        sel = request.form.getlist("materiais")
        try:
            cadastros.criar_organizacao(con(), usuario(), tipo, request.form, sel)
            flash(f"{cadastros.TIPOS_ORG[tipo]} cadastrada com sucesso.", "sucesso")
            return redirect(url_for("web.organizacoes", tipo=tipo))
        except ErroNegocio as e:
            return _form_organizacao(tipo, form=request.form, erros=erros_de(e),
                                     materiais_sel=[int(x) for x in sel]), 400
    return _form_organizacao(tipo)


@bp.route("/organizacoes/<int:org_id>/editar", methods=["GET", "POST"])
@perfis("gestora", "admin")
def organizacao_editar(org_id):
    org = cadastros.obter_organizacao(con(), org_id)
    if org["tipo"] == "gestora":
        # RF-02: a organização da Gestora só é editada pelo Admin; outro perfil recebe 403 auditado.
        exigir_perfil(con(), usuario(), "admin", recurso=request.path)
    if request.method == "POST":
        sel = request.form.getlist("materiais")
        try:
            cadastros.editar_organizacao(con(), usuario(), org_id, request.form, sel)
            flash("Organização atualizada.", "sucesso")
            return redirect(url_for("web.organizacoes", tipo=org["tipo"]))
        except ErroNegocio as e:
            return _form_organizacao(org["tipo"], org, request.form, erros_de(e), [int(x) for x in sel]), 400
    form = dict(org)
    form["cnpj"] = regras.formatar_cnpj(org["cnpj"])
    return _form_organizacao(org["tipo"], org, form, materiais_sel=cadastros.materiais_do_destinatario(con(), org_id))


# RF-03: só a Gestora altera o status da cooperativa.
@bp.route("/organizacoes/<int:org_id>/status", methods=["POST"])
@perfis("gestora")
def organizacao_status(org_id):
    cadastros.alterar_status_cooperativa(con(), usuario(), org_id, request.form.get("status"))
    flash("Status da cooperativa atualizado.", "sucesso")
    return redirect(url_for("web.organizacoes", tipo="cooperativa"))


# =============================================================================
# Usuários (RF-07, RF-42) e materiais (RF-06)
# =============================================================================
# RF-07: gestão de usuários pelo Admin.
@bp.route("/usuarios", methods=["GET", "POST"])
@perfis("admin")
def usuarios():
    erros, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            cadastros.criar_usuario(con(), usuario(), form.get("nome"), form.get("email"), form.get("perfil"),
                                    form.get("organizacao_id"), form.get("senha"))
            flash("Usuário criado.", "sucesso")
            return redirect(url_for("web.usuarios"))
        except ErroNegocio as e:
            erros = erros_de(e)
    orgs = todos(con(), "SELECT * FROM organizacao WHERE tipo IN ('cooperativa', 'empresa', 'gestora') "
                        "ORDER BY tipo, razao_social")
    return render_template("usuarios.html", usuarios=cadastros.listar_usuarios(con()), orgs=orgs, erros=erros,
                           form=form, tipos=cadastros.TIPOS_ORG), (400 if erros else 200)


@bp.route("/usuarios/<int:uid>/ativo", methods=["POST"])
@perfis("admin")
def usuario_ativo(uid):
    cadastros.alterar_ativo_usuario(con(), usuario(), uid, request.form.get("ativo") == "1")
    flash("Situação do usuário atualizada.", "sucesso")
    return redirect(url_for("web.usuarios"))


@bp.route("/usuarios/<int:uid>/senha", methods=["POST"])
@perfis("admin")
def usuario_senha(uid):
    senha = cadastros.redefinir_senha(con(), usuario(), uid, request.form.get("senha") or None)
    if request.form.get("senha"):
        flash("Senha redefinida.", "sucesso")
    else:
        flash(f"Senha temporária gerada: {senha} (anote e repasse ao usuário; ela não será mostrada de novo).",
              "sucesso")
    return redirect(url_for("web.usuarios"))


# RF-42: anonimização de dados pessoais.
@bp.route("/usuarios/<int:uid>/anonimizar", methods=["POST"])
@perfis("admin")
def usuario_anonimizar(uid):
    if request.form.get("confirmar") != "sim":
        flash("Marque a confirmação para anonimizar o usuário.", "erro")
        return redirect(url_for("web.usuarios"))
    cadastros.anonimizar_usuario(con(), usuario(), uid)
    flash("Dados pessoais do usuário anonimizados. A trilha de auditoria foi preservada.", "sucesso")
    return redirect(url_for("web.usuarios"))


# RF-06: catálogo de materiais.
@bp.route("/materiais", methods=["GET", "POST"])
@perfis("admin")
def materiais():
    erros, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            mid = form.get("id", type=int)
            cadastros.salvar_material(con(), usuario(), form.get("nome"), form.get("grupo"), mid)
            flash("Material salvo.", "sucesso")
            return redirect(url_for("web.materiais"))
        except ErroNegocio as e:
            erros = erros_de(e)
    return render_template("materiais.html", materiais=cadastros.listar_materiais(con()), erros=erros, form=form,
                           editar=request.args.get("editar", type=int)), (400 if erros else 200)


@bp.route("/materiais/<int:mid>/ativo", methods=["POST"])
@perfis("admin")
def material_ativo(mid):
    cadastros.alterar_ativo_material(con(), usuario(), mid, request.form.get("ativo") == "1")
    flash("Situação do material atualizada.", "sucesso")
    return redirect(url_for("web.materiais"))


# =============================================================================
# Metas (RF-08) e parâmetros (RF-40)
# =============================================================================
# RF-08: metas anuais da Empresa.
@bp.route("/metas", methods=["GET", "POST"])
@perfis("empresa", "gestora", "admin")
def metas():
    erros, form = {}, {"ano": relogio.hoje_local().year}
    editar = request.args.get("editar", type=int)
    if request.method == "POST":
        form = request.form
        try:
            cadastros.definir_meta(con(), usuario(), form.get("ano"), form.get("material_id"), form.get("massa_alvo"),
                                   form.get("id", type=int))
            flash("Meta salva.", "sucesso")
            return redirect(url_for("web.metas"))
        except ErroNegocio as e:
            erros = erros_de(e)
            editar = form.get("id", type=int)
    elif editar:
        meta = um(con(), "SELECT * FROM meta WHERE id = ? AND empresa_id = ?", (editar, usuario()["organizacao_id"]))
        if meta:
            form = {"id": meta["id"], "ano": meta["ano"], "material_id": meta["material_id"],
                    "massa_alvo": regras.formatar_kg(meta["massa_alvo_g"]).replace(" kg", "").replace(".", "")}
    return render_template("metas.html", metas=cadastros.listar_metas(con(), usuario()), erros=erros, form=form,
                           materiais=cadastros.listar_materiais(con(), somente_ativos=True), editar=editar), \
        (400 if erros else 200)


# RF-40: parâmetros do sistema.
@bp.route("/parametros", methods=["GET", "POST"])
@perfis("admin")
def parametros_tela():
    erros, form = {}, {}
    if request.method == "POST":
        form = request.form
        chave = form.get("chave")
        try:
            parametros.alterar(con(), usuario(), chave, form.get("valor"), form.get("confirmar") == "sim")
            flash(f"Parâmetro {chave} alterado.", "sucesso")
            return redirect(url_for("web.parametros_tela"))
        except ErroNegocio as e:
            erros = {chave: e.mensagem}
    return render_template("parametros.html", parametros=parametros.listar(con()), erros=erros, form=form), \
        (400 if erros else 200)


# =============================================================================
# Lotes (RF-09 a RF-17)
# =============================================================================
def _form_lote(lote=None, form=None, erros=None, clone_de=None, status=200):
    c = con()
    materiais = cadastros.listar_materiais(c, somente_ativos=True)
    if lote is not None and not any(m["id"] == lote["material_id"] for m in materiais):
        materiais = list(materiais) + [um(c, "SELECT * FROM material WHERE id = ?", (lote["material_id"],))]
    return render_template("lote_form.html", lote=lote, form=form or {}, erros=erros or {}, materiais=materiais,
                           destinatarios=cadastros.destinatarios_com_materiais(c), clone_de=clone_de,
                           par01=parametros.obter(c, "PAR-01")), status


# RF-15: lista de lotes com filtros e paginação.
@bp.route("/lotes")
@perfis("operador", "verificador", "gestora", "admin")
def lotes_lista():
    filtros = {k: request.args.get(k) for k in ("estado", "material_id", "destinatario_id", "cooperativa_id",
                                                "de", "ate", "busca")}
    try:
        linhas, total = lotes.listar(con(), usuario(), filtros, pagina_atual())
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
        linhas, total = lotes.listar(con(), usuario(), {}, 1)
    por_pagina = parametros.obter(con(), "PAR-07")
    return render_template("lotes.html", lotes=linhas, total=total, pagina=pagina_atual(), por_pagina=por_pagina,
                           filtros=filtros, materiais=cadastros.listar_materiais(con()),
                           destinatarios=cadastros.listar_organizacoes(con(), "destinatario"),
                           cooperativas=cadastros.listar_organizacoes(con(), "cooperativa"))


# RF-09 / RF-10: formulário de lote (rascunho).
@bp.route("/lotes/novo", methods=["GET", "POST"])
@perfis("operador")
def lote_novo():
    if request.method == "POST":
        try:
            lid = lotes.criar_rascunho(con(), usuario(), request.form)
            flash(f"Rascunho do lote nº {lid} salvo.", "sucesso")
            return redirect(url_for("web.lote_detalhe", lote_id=lid))
        except ErroNegocio as e:
            return _form_lote(form=request.form, erros=erros_de(e), status=400)
    return _form_lote(form={"origem": "nacional", "rejeito": "0"})


@bp.route("/lotes/<int:lote_id>")
@perfis("operador", "verificador", "gestora", "admin")
def lote_detalhe(lote_id):
    c = con()
    lote = lotes.obter_lote_detalhe(c, usuario(), lote_id)
    reservas = todos(c, "SELECT r.*, e.razao_social AS empresa_nome FROM reserva r JOIN organizacao e ON "
                        "e.id = r.empresa_id WHERE r.lote_id = ? ORDER BY r.id DESC", (lote_id,))
    comprovantes = todos(c, "SELECT * FROM comprovante WHERE lote_id = ? ORDER BY emitido_em DESC", (lote_id,))
    if usuario()["perfil"] == "verificador":
        # RN-12 / DECISOES D-12: o Verificador vê o lote para verificá-lo, mas não os dados comerciais
        # (reservas, empresas compradoras, valores e comprovantes), que pertencem a outras organizações.
        reservas, comprovantes = [], []
    origem = um(c, "SELECT id, motivo_rejeicao FROM lote WHERE id = ?", (lote["lote_origem_id"],)) \
        if lote["lote_origem_id"] else None
    historico, _ = auditoria.listar(c, entidade="lote", entidade_id=lote_id, por_pagina=100)
    conflitos = lotes.conflitos_unicidade(c, lote) if lote["estado"] == regras.RASCUNHO else []
    return render_template("lote_detalhe.html", lote=lote, reservas=reservas, comprovantes=comprovantes,
                           origem=origem, historico=historico, anexos=lotes.listar_anexos(c, lote_id),
                           conflitos=conflitos, par01=parametros.obter(c, "PAR-01"),
                           rejeito_excede=regras.rejeito_excede_limite(lote["peso_bruto_g"], lote["rejeito_g"],
                                                                       parametros.obter(c, "PAR-01")),
                           pode_decidir=verificacao.pode_decidir(usuario(), lote),
                           par02=parametros.obter(c, "PAR-02"))


@bp.route("/lotes/<int:lote_id>/editar", methods=["GET", "POST"])
@perfis("operador")
def lote_editar(lote_id):
    lote = lotes.obter_lote_detalhe(con(), usuario(), lote_id)
    if lote["estado"] != regras.RASCUNHO:
        flash("Somente lotes em Rascunho podem ser editados.", "erro")
        return redirect(url_for("web.lote_detalhe", lote_id=lote_id))
    if request.method == "POST":
        try:
            lotes.editar_rascunho(con(), usuario(), lote_id, request.form)
            flash("Rascunho atualizado.", "sucesso")
            return redirect(url_for("web.lote_detalhe", lote_id=lote_id))
        except ErroNegocio as e:
            return _form_lote(lote, request.form, erros_de(e), status=400)
    form = {"data_venda": lote["data_venda"], "material_id": lote["material_id"],
            "peso_bruto": regras.formatar_kg(lote["peso_bruto_g"]).replace(" kg", "").replace(".", ""),
            "rejeito": regras.formatar_kg(lote["rejeito_g"]).replace(" kg", "").replace(".", ""),
            "destinatario_id": lote["destinatario_id"], "nfe": lote["nfe"], "mtr": lote["mtr"],
            "origem": lote["origem"], "observacoes": lote["observacoes"] or ""}
    return _form_lote(lote, form)


# RF-11 / RF-12 / RF-13: submissão do lote.
@bp.route("/lotes/<int:lote_id>/submeter", methods=["POST"])
@perfis("operador")
def lote_submeter(lote_id):
    try:
        lote = lotes.submeter(con(), usuario(), lote_id)
        msg = f"Lote nº {lote_id} submetido para verificação."
        if lote["origem"] == "importada":
            msg += " Atenção: lotes de origem importada são inelegíveis e serão rejeitados automaticamente."
        flash(msg, "sucesso")
    except ErroNegocio as e:
        for m in erros_de(e).values():
            flash(m, "erro")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


# RF-17: clonar lote rejeitado.
@bp.route("/lotes/<int:lote_id>/clonar", methods=["GET", "POST"])
@perfis("operador")
def lote_clonar(lote_id):
    original = lotes.obter_lote_detalhe(con(), usuario(), lote_id)
    if original["estado"] != regras.REJEITADO:
        flash("Somente lotes rejeitados podem ser clonados.", "erro")
        return redirect(url_for("web.lote_detalhe", lote_id=lote_id))
    if request.method == "POST":
        try:
            lid = lotes.clonar_rejeitado(con(), usuario(), lote_id, request.form)
            flash(f"Novo rascunho nº {lid} criado a partir do lote nº {lote_id}.", "sucesso")
            return redirect(url_for("web.lote_detalhe", lote_id=lid))
        except ErroNegocio as e:
            return _form_lote(form=request.form, erros=erros_de(e), clone_de=original, status=400)
    return _form_lote(form=lotes.dados_para_clone(original), clone_de=original)


# RF-16: anexos de NF-e e MTR.
@bp.route("/lotes/<int:lote_id>/anexos", methods=["POST"])
@perfis("operador")
def lote_anexar(lote_id):
    arquivo = request.files.get("arquivo")
    try:
        if arquivo is None or not arquivo.filename:
            raise ErroNegocio("Selecione um arquivo PDF, PNG ou JPG.")
        lotes.anexar(con(), usuario(), lote_id, request.form.get("tipo"), arquivo.filename, arquivo.read(),
                     current_app.config["PASTA_ANEXOS"])
        flash("Anexo incluído.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


@bp.route("/anexos/<int:anexo_id>")
@perfis("operador", "verificador", "gestora", "admin")
def anexo_baixar(anexo_id):
    anexo = um(con(), "SELECT * FROM anexo WHERE id = ?", (anexo_id,))
    if anexo is None:
        raise NaoEncontrado("Anexo não encontrado.")
    lotes.obter_lote_detalhe(con(), usuario(), anexo["lote_id"])  # RN-12
    return send_from_directory(current_app.config["PASTA_ANEXOS"], anexo["arquivo"], mimetype=anexo["mime"],
                               as_attachment=True, download_name=anexo["nome_arquivo"])


# RF-14: importação de lotes por CSV.
@bp.route("/lotes/importar", methods=["GET", "POST"])
@perfis("operador")
def lotes_importar():
    resultado = None
    if request.method == "POST":
        arquivo = request.files.get("arquivo")
        try:
            if arquivo is None or not arquivo.filename:
                raise ErroNegocio("Selecione o arquivo CSV.")
            resultado = importacao.importar(con(), usuario(), arquivo.read())
        except ErroNegocio as e:
            flash(e.mensagem, "erro")
    return render_template("importar.html", resultado=resultado, colunas=importacao.COLUNAS)


@bp.route("/lotes/modelo.csv")
@perfis("operador")
def lotes_modelo_csv():
    return csv_resposta(importacao.modelo_csv(), "modelo_lotes.csv")


# RF-21: publicar lote homologado.
@bp.route("/lotes/<int:lote_id>/publicar", methods=["POST"])
@perfis("operador")
def lote_publicar(lote_id):
    try:
        comercio.publicar(con(), usuario(), lote_id, request.form.get("preco"))
        flash("Lote publicado na vitrine.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


@bp.route("/lotes/<int:lote_id>/despublicar", methods=["POST"])
@perfis("operador")
def lote_despublicar(lote_id):
    comercio.despublicar(con(), usuario(), lote_id)
    flash("Lote retirado da vitrine (voltou a Homologado).", "sucesso")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


# =============================================================================
# Verificação (RF-18 a RF-20)
# =============================================================================
# RF-18 a RF-20: fila e ações de verificação.
@bp.route("/verificacao")
@perfis("verificador", "gestora", "admin")
def verificacao_fila():
    return render_template("verificacao.html", fila=verificacao.fila(con(), usuario()))


@bp.route("/verificacao/<int:lote_id>/abrir", methods=["POST"])
@perfis("verificador")
def verificacao_abrir(lote_id):
    lote = verificacao.abrir(con(), usuario(), lote_id)
    if lote["estado"] == regras.REJEITADO:
        flash(f"Lote nº {lote_id} rejeitado automaticamente pelo sistema: origem importada (RN-03).", "aviso")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


@bp.route("/verificacao/<int:lote_id>/homologar", methods=["POST"])
@perfis("verificador")
def verificacao_homologar(lote_id):
    try:
        verificacao.homologar(con(), usuario(), lote_id, request.form.get("peso_confirmado"),
                              request.form.get("justificativa"))
        flash(f"Lote nº {lote_id} homologado.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


@bp.route("/verificacao/<int:lote_id>/rejeitar", methods=["POST"])
@perfis("verificador")
def verificacao_rejeitar(lote_id):
    try:
        verificacao.rejeitar(con(), usuario(), lote_id, request.form.get("motivo"),
                             request.form.get("peso_confirmado") or None)
        flash(f"Lote nº {lote_id} rejeitado.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.lote_detalhe", lote_id=lote_id))


# =============================================================================
# Vitrine, reservas e pagamentos (RF-21 a RF-26)
# =============================================================================
# RF-22: vitrine.
@bp.route("/vitrine")
@perfis("empresa", "operador", "gestora", "admin")
def vitrine():
    filtros = {k: request.args.get(k) for k in ("material_id", "municipio", "cooperativa_id", "preco_min",
                                                "preco_max", "ordem")}
    comercio.expirar_reservas(con())
    try:
        linhas, total = comercio.vitrine(con(), usuario(), filtros, pagina_atual())
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
        linhas, total = comercio.vitrine(con(), usuario(), {}, 1)
    return render_template("vitrine.html", lotes=linhas, total=total, filtros=filtros, pagina=pagina_atual(),
                           por_pagina=parametros.obter(con(), "PAR-07"),
                           materiais=cadastros.listar_materiais(con()),
                           municipios=comercio.municipios_vitrine(con()),
                           cooperativas=cadastros.listar_organizacoes(con(), "cooperativa"))


@bp.route("/vitrine/<int:lote_id>")
@perfis("empresa", "operador", "gestora", "admin")
def vitrine_detalhe(lote_id):
    comercio.expirar_reservas(con())
    return render_template("vitrine_detalhe.html", lote=comercio.detalhe_vitrine(con(), usuario(), lote_id),
                           par03=parametros.obter(con(), "PAR-03"))


# RF-23: reservar lote.
@bp.route("/vitrine/<int:lote_id>/reservar", methods=["POST"])
@perfis("empresa")
def vitrine_reservar(lote_id):
    try:
        comercio.reservar(con(), usuario(), lote_id)
        flash("Lote reservado. Aguarde o aceite da cooperativa.", "sucesso")
        return redirect(url_for("web.reservas"))
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
        return redirect(url_for("web.vitrine"))


@bp.route("/reservas")
@perfis("empresa", "operador", "gestora", "admin")
def reservas():
    return render_template("reservas.html", reservas=comercio.listar_reservas(con(), usuario()),
                           hoje=relogio.hoje_local().isoformat())


# RF-24: aceitar ou recusar reserva.
@bp.route("/reservas/<int:rid>/aceitar", methods=["POST"])
@perfis("operador")
def reserva_aceitar(rid):
    try:
        comercio.aceitar(con(), usuario(), rid)
        flash("Reserva aceita. A empresa foi notificada.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.reservas"))


@bp.route("/reservas/<int:rid>/recusar", methods=["POST"])
@perfis("operador")
def reserva_recusar(rid):
    try:
        comercio.recusar(con(), usuario(), rid)
        flash("Reserva recusada. O lote voltou à vitrine e a empresa foi notificada.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.reservas"))


# RF-26: informar e confirmar pagamento.
@bp.route("/reservas/<int:rid>/pagamento", methods=["POST"])
@perfis("empresa")
def reserva_pagamento(rid):
    try:
        confere = comercio.informar_pagamento(con(), usuario(), rid, request.form.get("data_pagamento"),
                                              request.form.get("valor"), request.form.get("justificativa"))
        if confere:
            flash("Pagamento informado. Aguarde a confirmação da cooperativa.", "sucesso")
        else:
            flash("Pagamento registrado com valor diferente do total: ele não gera comprovante. "
                  "Informe o valor total para que a cooperativa possa confirmar.", "aviso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.reservas"))


@bp.route("/reservas/<int:rid>/confirmar", methods=["POST"])
@perfis("operador")
def reserva_confirmar(rid):
    try:
        cid = comercio.confirmar_pagamento(con(), usuario(), rid)
        flash(f"Pagamento confirmado. Comprovante {cid} emitido.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.reservas"))


# =============================================================================
# Comprovantes (RF-27 a RF-31)
# =============================================================================
# RF-27 a RF-31: comprovantes.
@bp.route("/comprovantes")
@perfis("empresa", "operador", "gestora", "admin")
def comprovantes():
    return render_template("comprovantes.html", comprovantes=comercio.listar_comprovantes(con(), usuario()))


@bp.route("/comprovantes/<cid>")
@perfis("empresa", "operador", "gestora", "admin")
def comprovante_detalhe(cid):
    cp = comercio.obter_comprovante(con(), usuario(), cid)
    return render_template("comprovante.html", cp=cp, hash_ok=comercio.hash_confere(cp), imprimir=False)


@bp.route("/comprovantes/<cid>/imprimir")
@perfis("empresa", "operador", "gestora", "admin")
def comprovante_imprimir(cid):
    """RF-30: versão HTML imprimível (o navegador salva em PDF)."""
    cp = comercio.obter_comprovante(con(), usuario(), cid)
    return render_template("comprovante_impressao.html", cp=cp, hash_ok=comercio.hash_confere(cp))


# RF-31 / RN-14: cancelamento pela Gestora.
@bp.route("/comprovantes/<cid>/cancelar", methods=["POST"])
@perfis("gestora")
def comprovante_cancelar(cid):
    try:
        comercio.cancelar_comprovante(con(), usuario(), cid, request.form.get("motivo"))
        flash("Comprovante cancelado. O lote voltou a Homologado.", "sucesso")
    except ErroNegocio as e:
        flash(e.mensagem, "erro")
    return redirect(url_for("web.comprovante_detalhe", cid=cid))


# RF-29: consulta pública, sem login.
@bp.route("/consulta")
def consulta_publica():
    """RF-29: consulta pública, sem login."""
    cid = request.args.get("id", "").strip()
    resultado = comercio.consulta_publica(con(), cid) if cid else None
    return render_template("consulta.html", cid=cid, resultado=resultado), (404 if cid and not resultado else 200)


# =============================================================================
# Relatórios (RF-36), auditoria (RF-37, RF-38), notificações (RF-39)
# =============================================================================
# RF-36: relatórios em CSV.
@bp.route("/relatorios")
@perfis("empresa", "operador", "gestora", "admin")
def relatorios():
    return render_template("relatorios.html", separadores=paineis.SEPARADORES)


def _separador():
    return paineis.SEPARADORES.get(request.args.get("separador"), ";")


@bp.route("/relatorios/lotes.csv")
@perfis("operador", "verificador", "gestora", "admin")
def relatorio_lotes():
    filtros = {k: request.args.get(k) for k in ("estado", "material_id", "destinatario_id", "de", "ate")}
    return csv_resposta(paineis.csv_lotes(con(), usuario(), filtros, _separador()), "lotes.csv")


@bp.route("/relatorios/comprovantes.csv")
@perfis("empresa", "operador", "gestora", "admin")
def relatorio_comprovantes():
    return csv_resposta(paineis.csv_comprovantes(con(), usuario(), _separador()), "comprovantes.csv")


@bp.route("/relatorios/gestora.csv")
@perfis("gestora", "admin")
def relatorio_gestora():
    return csv_resposta(paineis.csv_painel_gestora(con(), usuario(), request.args.get("de"), request.args.get("ate"),
                                                   _separador()), "painel_gestora.csv")


# RF-37 / RF-38: trilha de auditoria e verificação de integridade.
@bp.route("/auditoria")
@perfis("gestora", "admin")
def auditoria_tela():
    filtros = {k: request.args.get(k) or None for k in ("entidade", "entidade_id", "acao")}
    eventos, total = auditoria.listar(con(), pagina=pagina_atual(), por_pagina=parametros.obter(con(), "PAR-07"),
                                      **filtros)
    return render_template("auditoria.html", eventos=eventos, total=total, pagina=pagina_atual(),
                           por_pagina=parametros.obter(con(), "PAR-07"), filtros=filtros,
                           verificacao=session.pop("verificacao_auditoria", None))


@bp.route("/auditoria/verificar", methods=["POST"])
@perfis("gestora", "admin")
def auditoria_verificar():
    resultado = auditoria.verificar_cadeia(con())
    session["verificacao_auditoria"] = resultado
    return redirect(url_for("web.auditoria_tela"))


# RF-39: notificações internas.
@bp.route("/notificacoes")
def notificacoes_tela():
    return render_template("notificacoes.html", notificacoes=notificacoes.listar(con(), usuario()))


@bp.route("/notificacoes/<int:nid>/lida", methods=["POST"])
def notificacao_lida(nid):
    notificacoes.marcar_lida(con(), usuario(), nid, request.form.get("lida", "1") == "1")
    return redirect(url_for("web.notificacoes_tela"))
