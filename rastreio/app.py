"""Fábrica da aplicação Flask: configuração, segurança, sessão, erros e tarefa de expiração."""
import hmac
import logging
import os
import secrets
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, g, render_template, request, session, redirect, url_for, flash
from markupsafe import Markup, escape

from . import relogio
from .db import conectar, criar_esquema
from .dominio import regras
from .dominio.erros import AcessoNegado, ErroNegocio, NaoEncontrado
from .servicos import auditoria, autenticacao, comercio, notificacoes, parametros
from .servicos.acesso import ROTULOS_PERFIL

RAIZ = Path(__file__).resolve().parent.parent


# RNF-02: "Nenhum segredo no código-fonte".
def _chave_secreta(pasta):
    """RNF-02: nenhum segredo no código-fonte. A chave é gerada na primeira execução e fica fora do git."""
    arquivo = Path(pasta) / "chave_secreta.txt"
    if not arquivo.exists():
        arquivo.write_text(secrets.token_hex(32), encoding="utf-8")
    return arquivo.read_text(encoding="utf-8").strip()


# RNF-11: log de erros com data, usuário e causa.
def _configurar_log(app, pasta):
    """RNF-11: erros em log com data, usuário e causa; o usuário vê só mensagem genérica."""
    os.makedirs(Path(pasta) / "logs", exist_ok=True)
    handler = RotatingFileHandler(Path(pasta) / "logs" / "erros.log", maxBytes=2_000_000, backupCount=3,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    handler.setLevel(logging.WARNING)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def criar_app(config=None):
    app = Flask(__name__, template_folder=str(RAIZ / "rastreio" / "templates"),
                static_folder=str(RAIZ / "rastreio" / "static"))
    config = dict(config or {})
    pasta = Path(config.get("PASTA_DADOS") or os.environ.get("RASTREIO_DADOS") or (RAIZ / "instancia"))
    os.makedirs(pasta, exist_ok=True)
    app.config.update(
        PASTA_DADOS=str(pasta),
        BANCO=str(pasta / "rastreio.db"),
        PASTA_ANEXOS=str(pasta / "anexos"),
        SECRET_KEY=None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=55 * 1024 * 1024,
        EXPIRACAO_AUTOMATICA=True,
        INTERVALO_EXPIRACAO_S=20,
    )
    app.config.update(config)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = _chave_secreta(pasta)
    _configurar_log(app, pasta)

    con = conectar(app.config["BANCO"])
    criar_esquema(con)
    parametros.inicializar(con)
    con.close()

    def obter_con():
        if "con" not in g:
            g.con = conectar(app.config["BANCO"])
        return g.con

    app.obter_con = obter_con

    @app.teardown_appcontext
    def fechar(_erro):
        con = g.pop("con", None)
        if con is not None:
            con.close()

    # -------------------------------------------------------------- filtros de template (RNF-12)
    # RNF-12: filtros de formatação brasileira usados nas telas.
    app.jinja_env.filters.update(
        kg=regras.formatar_kg, brl=regras.formatar_brl, data=regras.formatar_data,
        datahora=relogio.formatar_data_hora, cnpj=regras.formatar_cnpj, data_campo=regras.data_para_campo,
        perfil=lambda p: ROTULOS_PERFIL.get(p, p),
    )

    @app.context_processor
    def contexto():
        def csrf_campo():
            return Markup(f'<input type="hidden" name="csrf_token" value="{escape(_token_csrf())}">')
        usuario = g.get("usuario")
        return {"usuario": usuario, "csrf_campo": csrf_campo, "aviso_simulacao": comercio.AVISO_SIMULACAO,
                "nao_lidas": notificacoes.nao_lidas(obter_con(), usuario) if usuario else 0,
                "ESTADOS": regras.ESTADOS}

    def _token_csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    # -------------------------------------------------------------- sessão, CSRF e termo
    ROTAS_PUBLICAS = {"web.login", "web.consulta_publica", "static", "web.inicio"}

    @app.before_request
    def antes():
        g.usuario = None
        con = obter_con()
        # RNF-02: proteção contra CSRF (token obrigatório em todo POST).
        if request.method == "POST":
            enviado = request.form.get("csrf_token", "")
            if not session.get("csrf") or not hmac.compare_digest(enviado, session["csrf"]):
                app.logger.warning("CSRF inválido | usuário=%s | rota=%s", session.get("uid"), request.path)
                return render_template("erro.html", codigo=400,
                                       mensagem="O formulário expirou ou é inválido. Recarregue a página e tente de novo."), 400
        uid = session.get("uid")
        if uid:
            ultimo = relogio.de_iso(session.get("ultimo_acesso"))
            # RNF-02: sessão expira após PAR-06 minutos sem uso.
            limite = parametros.obter(con, "PAR-06") * 60
            if ultimo is None or (relogio.agora() - ultimo).total_seconds() > limite:
                session.clear()
                flash("Sua sessão expirou por inatividade. Entre novamente.", "aviso")
                return redirect(url_for("web.login"))
            usuario = autenticacao.carregar_usuario(con, uid)
            # RF-07: usuário desativado perde o acesso imediatamente.
            if usuario is None or not usuario["ativo"]:
                session.clear()
                return redirect(url_for("web.login"))
            session["ultimo_acesso"] = relogio.agora_iso()
            g.usuario = usuario
        if request.endpoint in ROTAS_PUBLICAS or request.endpoint is None:
            return None
        if g.usuario is None:
            return redirect(url_for("web.login", proximo=request.path))
        # RF-41: sem aceite do termo, sem acesso ao sistema.
        if not g.usuario["aceite_termo_em"] and request.endpoint not in ("web.termo", "web.sair"):
            return redirect(url_for("web.termo"))
        return None

    @app.after_request
    # RNF-02: proteção contra XSS e clickjacking por cabeçalhos HTTP (CSP sem scripts inline).
    def cabecalhos(resposta):
        resposta.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                                    "frame-ancestors 'none'; form-action 'self'")
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "same-origin")
        if g.get("usuario"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta

    # -------------------------------------------------------------- erros
    @app.errorhandler(AcessoNegado)
    # RF-02: erro 403 em pt-BR com evento de auditoria.
    def acesso_negado(erro):
        """RF-02: 403 com mensagem em pt-BR e evento de auditoria."""
        if not getattr(erro, "auditado", False):
            con = obter_con()
            if con.in_transaction:
                con.execute("ROLLBACK")
            usuario = g.get("usuario")
            auditoria.registrar(con, usuario["id"] if usuario else None, "acesso.negado", "recurso", request.path,
                                None, {"perfil": usuario["perfil"] if usuario else None, "metodo": request.method})
        return render_template("erro.html", codigo=403, mensagem=erro.mensagem), 403

    @app.errorhandler(NaoEncontrado)
    def nao_encontrado(erro):
        return render_template("erro.html", codigo=404, mensagem=erro.mensagem), 404

    @app.errorhandler(404)
    def erro_404(_erro):
        return render_template("erro.html", codigo=404, mensagem="Página não encontrada."), 404

    @app.errorhandler(405)
    def erro_405(_erro):
        return render_template("erro.html", codigo=405, mensagem="Operação não permitida nesta página."), 405

    @app.errorhandler(413)
    def erro_413(_erro):
        return render_template("erro.html", codigo=413, mensagem="Arquivo grande demais."), 413

    @app.errorhandler(Exception)
    # RNF-11: erro inesperado vai para o log; o usuário vê só uma mensagem genérica.
    def erro_geral(erro):
        if isinstance(erro, ErroNegocio):
            flash(erro.mensagem, "erro")
            return redirect(request.referrer or url_for("web.inicio"))
        from werkzeug.exceptions import HTTPException
        if isinstance(erro, HTTPException):
            return render_template("erro.html", codigo=erro.code, mensagem=erro.description), erro.code
        usuario = g.get("usuario")
        app.logger.exception("Erro não tratado | usuário=%s | rota=%s %s | causa=%r",
                             usuario["id"] if usuario else None, request.method, request.path, erro)
        return render_template("erro.html", codigo=500,
                               mensagem="Ocorreu um erro inesperado. A equipe técnica foi registrada no log."), 500

    from .web.rotas import bp
    app.register_blueprint(bp)

    if app.config["EXPIRACAO_AUTOMATICA"]:
        _iniciar_expiracao(app)
    return app


# RF-25: tarefa periódica de expiração de reservas (Seção 13: estratégia de agendamento, DECISOES D-02).
def _iniciar_expiracao(app):
    """RF-25: verificação periódica (a cada 20 s) das reservas vencidas, sem intervenção humana."""
    parar = threading.Event()

    def laco():
        while not parar.wait(app.config["INTERVALO_EXPIRACAO_S"]):
            try:
                con = conectar(app.config["BANCO"])
                try:
                    comercio.expirar_reservas(con)
                finally:
                    con.close()
            except Exception:  # pragma: no cover - registrado no log
                app.logger.exception("Falha na expiração automática de reservas")

    t = threading.Thread(target=laco, name="expiracao-reservas", daemon=True)
    t.start()
    app.parar_expiracao = parar.set
