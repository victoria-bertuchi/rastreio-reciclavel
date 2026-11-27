"""Verificação de lotes (RF-18 a RF-20, RN-03, RN-05)."""
from .. import relogio
from ..db import transacao, um, todos
from ..dominio import regras
from ..dominio.erros import ErroNegocio
from . import parametros
from .acesso import exigir_perfil, negar
from .lotes import SQL_LOTE_COMPLETO, mudar_estado, notificar_cooperativa, obter_lote

MOTIVO_IMPORTADA = "origem importada"


# RF-18: fila de verificação (Submetido e Em verificação), ordenada pela data de submissão.
def fila(con, usuario):
    """RF-18: só lotes Submetidos ou Em verificação, ordenados pela data de submissão."""
    exigir_perfil(con, usuario, "verificador", "gestora", "admin", recurso="verificacao.fila")
    return todos(con, SQL_LOTE_COMPLETO + " WHERE l.estado IN ('Submetido', 'Em verificação') "
                                         "ORDER BY l.submetido_em, l.id")


# RF-19: abrir lote para verificação (Submetido -> Em verificação) registrando quem abriu.
def abrir(con, usuario, lote_id):
    """RF-19: Submetido -> Em verificação, registrando quem abriu.

    Se o lote for de origem importada, o sistema o rejeita automaticamente na mesma transação
    (Em verificação -> Rejeitado, ator "sistema"; RN-03 / RF-13; DECISOES D-08).
    """
    exigir_perfil(con, usuario, "verificador", recurso="verificacao.abrir")
    with transacao(con):
        lote = obter_lote(con, lote_id)
        if lote["estado"] == regras.EM_VERIFICACAO:
            return lote  # já aberto: quem não é o responsável vê "em análise por X"
        if lote["estado"] != regras.SUBMETIDO:
            raise ErroNegocio(f"Lote em '{lote['estado']}' não pode ser aberto para verificação.", regra="RN-06")
        agora = relogio.agora_iso()
        lote = mudar_estado(con, lote, regras.EM_VERIFICACAO, "verificador", usuario["id"],
                            {"verificador_id": usuario["id"], "verificacao_iniciada_em": agora},
                            acao="lote.abrir_verificacao")
        if regras.origem_inelegivel(lote["origem"]):
            # RN-03 / RF-13: lote importado é rejeitado automaticamente pelo sistema, na transição
            # Em verificação -> Rejeitado, a única que a Seção 6.1 permite ao sistema (CONFLITO registrado em DECISOES D-08).
            lote = mudar_estado(con, lote, regras.REJEITADO, "sistema", None,
                                {"motivo_rejeicao": MOTIVO_IMPORTADA, "decidido_em": agora},
                                acao="lote.rejeicao_automatica")
            notificar_cooperativa(con, lote, f"Lote nº {lote['id']} rejeitado automaticamente: {MOTIVO_IMPORTADA}.")
        return lote


# RF-19: outro Verificador vê "em análise por X" e não decide (DECISOES D-13).
def _lote_em_analise_por(con, usuario, lote_id):
    exigir_perfil(con, usuario, "verificador", recurso="verificacao.decidir")
    lote = obter_lote(con, lote_id)
    if lote["estado"] != regras.EM_VERIFICACAO:
        raise ErroNegocio("O lote precisa estar Em verificação para ser homologado ou rejeitado. "
                          "Abra-o primeiro pela fila de verificação.", regra="RN-06")
    if lote["verificador_id"] != usuario["id"]:
        nome = um(con, "SELECT nome FROM usuario WHERE id = ?", (lote["verificador_id"],))
        raise ErroNegocio(f"Este lote está em análise por {nome['nome'] if nome else 'outro verificador'}.")
    return lote


# RF-20 / RN-05: homologação com peso confirmado (Em verificação -> Homologado).
def homologar(con, usuario, lote_id, peso_confirmado_kg, justificativa=None):
    """RF-20 / RN-05: homologa com o peso declarado (dentro da tolerância) ou com o menor dos dois pesos."""
    with transacao(con):
        lote = _lote_em_analise_por(con, usuario, lote_id)
        if regras.origem_inelegivel(lote["origem"]):
            raise ErroNegocio("Lote de origem importada é inelegível e não pode ser homologado.", regra="RN-03")
        confirmado = regras.kg_para_gramas(peso_confirmado_kg, "o peso confirmado")
        peso = regras.peso_para_homologar(lote["peso_liquido_g"], confirmado, parametros.obter(con, "PAR-02"),
                                          justificativa)
        lote = mudar_estado(con, lote, regras.HOMOLOGADO, "verificador", usuario["id"], {
            "peso_confirmado_g": confirmado, "peso_homologado_g": peso,
            "justificativa_divergencia": (justificativa or "").strip() or None,
            "decidido_em": relogio.agora_iso()}, acao="lote.homologar")
        notificar_cooperativa(con, lote, f"Lote nº {lote['id']} homologado com {regras.formatar_kg(peso)} líquidos.")
        return lote


# RF-20: rejeição com motivo de no mínimo 10 caracteres (Em verificação -> Rejeitado).
def rejeitar(con, usuario, lote_id, motivo, peso_confirmado_kg=None):
    with transacao(con):
        lote = _lote_em_analise_por(con, usuario, lote_id)
        motivo = regras.validar_motivo_rejeicao(motivo)
        campos = {"motivo_rejeicao": motivo, "decidido_em": relogio.agora_iso()}
        if peso_confirmado_kg not in (None, ""):
            campos["peso_confirmado_g"] = regras.kg_para_gramas(peso_confirmado_kg, "o peso confirmado")
        lote = mudar_estado(con, lote, regras.REJEITADO, "verificador", usuario["id"], campos, acao="lote.rejeitar")
        notificar_cooperativa(con, lote, f"Lote nº {lote['id']} rejeitado pelo Verificador. Motivo: {motivo}")
        return lote


def pode_decidir(usuario, lote):
    return (usuario["perfil"] == "verificador" and lote["estado"] == regras.EM_VERIFICACAO
            and lote["verificador_id"] == usuario["id"])
