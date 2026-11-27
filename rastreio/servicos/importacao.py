"""Importação de lotes por CSV (RF-14): validação linha a linha; linhas válidas viram rascunhos."""
import csv
import io

from ..db import um
from ..dominio.erros import ErroNegocio, ErroValidacao
from . import lotes

# RF-14: colunas do modelo de CSV (DECISOES D-37).
COLUNAS = ["data_venda", "material", "peso_bruto_kg", "rejeito_kg", "destinatario_cnpj", "nfe", "mtr", "origem",
           "observacoes"]
EXEMPLO = ["15/03/2026", "Plástico PET", "1250,500", "100,000", "12345678000195",
           "41260312345678000195550010000012341000012345", "MTR-2026-000123", "nacional", "Exemplo de linha"]


# RF-14: "Modelo de CSV disponível para download".
def modelo_csv():
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    w.writerow(COLUNAS)
    w.writerow(EXEMPLO)
    return "﻿" + saida.getvalue()


# RF-14: validação linha a linha; relatório de erros com número da linha; linhas válidas viram rascunhos.
def importar(con, usuario, conteudo_bytes):
    """Retorna {'criados': [ids], 'erros': [(linha, mensagem)]}. Linha 1 é o cabeçalho."""
    try:
        texto = conteudo_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ErroNegocio("O arquivo deve estar codificado em UTF-8.", campo="arquivo")
    if not texto.strip():
        raise ErroNegocio("O arquivo está vazio.", campo="arquivo")
    amostra = texto.splitlines()[0]
    separador = ";" if amostra.count(";") >= amostra.count(",") else ","
    leitor = csv.reader(io.StringIO(texto), delimiter=separador)
    cabecalho = [c.strip().lower() for c in next(leitor)]
    faltando = [c for c in COLUNAS if c not in cabecalho and c != "observacoes"]
    if faltando:
        raise ErroNegocio("Cabeçalho inválido. Colunas ausentes: " + ", ".join(faltando)
                          + ". Baixe o modelo de CSV e use as mesmas colunas.", campo="arquivo")
    criados, erros = [], []
    for numero, linha in enumerate(leitor, start=2):
        if not any(c.strip() for c in linha):
            continue
        registro = dict(zip(cabecalho, [c.strip() for c in linha]))
        try:
            material = um(con, "SELECT id FROM material WHERE lower(nome) = lower(?)", (registro.get("material", ""),))
            dest = um(con, "SELECT id FROM organizacao WHERE tipo = 'destinatario' AND cnpj = ?",
                      ("".join(ch for ch in registro.get("destinatario_cnpj", "") if ch.isdigit()),))
            problemas = []
            if material is None:
                problemas.append(f"material '{registro.get('material', '')}' não encontrado no catálogo")
            if dest is None:
                problemas.append("destinatário não encontrado (informe o CNPJ de um destinatário cadastrado)")
            if problemas:
                raise ErroNegocio("; ".join(problemas))
            dados = {"data_venda": registro.get("data_venda"), "material_id": material["id"],
                     "peso_bruto": registro.get("peso_bruto_kg"), "rejeito": registro.get("rejeito_kg"),
                     "destinatario_id": dest["id"], "nfe": registro.get("nfe"), "mtr": registro.get("mtr"),
                     "origem": (registro.get("origem") or "").lower(), "observacoes": registro.get("observacoes")}
            criados.append(lotes.criar_rascunho(con, usuario, dados))
        except ErroValidacao as e:
            erros.append((numero, "; ".join(e.erros.values())))
        except ErroNegocio as e:
            erros.append((numero, e.mensagem))
            if e.regra == "RN-01":
                break
    return {"criados": criados, "erros": erros}
