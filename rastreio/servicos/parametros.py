"""Parâmetros configuráveis (Seção 12, RF-40)."""
import json
from decimal import Decimal, InvalidOperation

from .. import relogio
from ..db import transacao, um, todos
from ..dominio.erros import ErroNegocio
from . import auditoria
from .acesso import exigir_perfil

# Fatores ILUSTRATIVOS de emissão evitada (kg CO2e por kg de material). Não derivam de fonte
# técnica: a equipe de desenvolvimento não podia consultar informações externas (DECISOES D-30).
# RF-35 / PAR-09: fatores ilustrativos, sem fonte técnica (DECISOES D-30).
FATORES_ILUSTRATIVOS = {
    "Papel/papelão": "1,00",
    "Plástico PET": "1,50",
    "PEAD": "1,40",
    "PP": "1,30",
    "Filme plástico": "1,20",
    "Vidro": "0,30",
    "Alumínio": "9,00",
    "Aço": "1,50",
}

# chave: (descrição, valor padrão, tipo, mínimo, máximo, unidade)
# Seção 12: parâmetros PAR-01 a PAR-09 com valor padrão e faixa válida (RF-40, DECISOES D-31).
DEFINICOES = {
    "PAR-01": ("Rejeito máximo sobre o peso bruto", "30", "decimal", 0, 100, "%"),
    "PAR-02": ("Tolerância de divergência de peso", "5", "decimal", 0, 100, "%"),
    "PAR-03": ("Validade da reserva", "48", "inteiro", 1, 720, "horas"),
    "PAR-04": ("Falhas de login para bloqueio", "5", "inteiro", 1, 20, "tentativas"),
    "PAR-05": ("Duração do bloqueio", "15", "inteiro", 1, 1440, "minutos"),
    "PAR-06": ("Expiração de sessão por inatividade", "30", "inteiro", 1, 1440, "minutos"),
    "PAR-07": ("Itens por página", "20", "inteiro", 5, 200, "itens"),
    "PAR-08": ("Tamanho máximo de anexo", "5", "inteiro", 1, 50, "MB"),
    "PAR-09": ("Fatores de emissão evitada por material (ILUSTRATIVOS)",
               json.dumps(FATORES_ILUSTRATIVOS, ensure_ascii=False), "fatores", 0, 100, "kg CO2e/kg"),
}


# Seção 12: grava os valores padrão na primeira execução.
def inicializar(con):
    with transacao(con):
        inseridos = {}
        for chave, (_, padrao, *_resto) in DEFINICOES.items():
            cur = con.execute("INSERT OR IGNORE INTO parametro (chave, valor, atualizado_em) VALUES (?, ?, ?)",
                              (chave, padrao, relogio.agora_iso()))
            if cur.rowcount:
                inseridos[chave] = padrao
        if inseridos:
            # RNF-09: a gravação dos valores padrão também é registrada na trilha (ator: sistema).
            auditoria.registrar(con, None, "parametro.inicializar", "parametro", None, None, inseridos)


def _bruto(con, chave):
    linha = um(con, "SELECT valor FROM parametro WHERE chave = ?", (chave,))
    return linha["valor"] if linha else DEFINICOES[chave][1]


def obter(con, chave):
    tipo = DEFINICOES[chave][2]
    valor = _bruto(con, chave)
    if tipo == "inteiro":
        return int(valor)
    if tipo == "decimal":
        return Decimal(valor)
    return {k: Decimal(v.replace(",", ".")) for k, v in json.loads(valor).items()}


def listar(con):
    linhas = {r["chave"]: r for r in todos(con, "SELECT * FROM parametro")}
    resultado = []
    for chave, (descricao, padrao, tipo, minimo, maximo, unidade) in DEFINICOES.items():
        linha = linhas.get(chave)
        resultado.append({
            "chave": chave, "descricao": descricao, "valor": linha["valor"] if linha else padrao,
            "padrao": padrao, "tipo": tipo, "minimo": minimo, "maximo": maximo, "unidade": unidade,
            "atualizado_em": linha["atualizado_em"] if linha else None,
        })
    return resultado


# RF-40: "valida faixa".
def _validar(chave, texto):
    descricao, _, tipo, minimo, maximo, unidade = DEFINICOES[chave]
    texto = (texto or "").strip()
    if tipo == "fatores":
        try:
            fatores = json.loads(texto)
            assert isinstance(fatores, dict) and fatores
            normalizado = {}
            for material, fator in fatores.items():
                valor = Decimal(str(fator).replace(",", "."))
                if not (minimo <= valor <= maximo):
                    raise ErroNegocio(f"O fator de '{material}' deve estar entre {minimo} e {maximo}.", campo=chave)
                normalizado[str(material)] = str(valor).replace(".", ",")
        except ErroNegocio:
            raise
        except (ValueError, AssertionError, InvalidOperation, TypeError):
            raise ErroNegocio('Os fatores devem estar no formato JSON, ex.: {"Vidro": "0,30"}.', campo=chave)
        return json.dumps(normalizado, ensure_ascii=False)
    try:
        valor = Decimal(texto.replace(",", "."))
        if tipo == "inteiro" and valor != valor.to_integral_value():
            raise InvalidOperation
    except InvalidOperation:
        raise ErroNegocio(f"{descricao} deve ser um número {'inteiro' if tipo == 'inteiro' else ''}.".replace("  ", " "),
                          campo=chave)
    if not (Decimal(minimo) <= valor <= Decimal(maximo)):
        raise ErroNegocio(f"{descricao} deve estar entre {minimo} e {maximo} {unidade}.", campo=chave)
    return str(int(valor)) if tipo == "inteiro" else str(valor.normalize() if valor != 0 else 0)


# RF-40: só o Admin altera; exige confirmação; gera evento de auditoria.
def alterar(con, usuario, chave, valor, confirmado):
    """RF-40: exige confirmação, valida faixa e gera evento de auditoria."""
    exigir_perfil(con, usuario, "admin")
    if chave not in DEFINICOES:
        raise ErroNegocio("Parâmetro desconhecido.")
    novo = _validar(chave, valor)
    # RF-40: "Alteração exige confirmação".
    if not confirmado:
        raise ErroNegocio("Confirme a alteração do parâmetro marcando a caixa de confirmação.", campo="confirmar")
    with transacao(con):
        anterior = _bruto(con, chave)
        con.execute("INSERT INTO parametro (chave, valor, atualizado_em) VALUES (?, ?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em",
                    (chave, novo, relogio.agora_iso()))
        auditoria.registrar(con, usuario["id"], "parametro.alterar", "parametro", chave,
                            {"valor": anterior}, {"valor": novo})
    return novo
