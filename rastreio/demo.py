"""Carga de dados de demonstração (Seção 11, RF-43). Todos os nomes e CNPJs são fictícios.

A carga usa os próprios serviços do sistema (com o relógio deslocado para o passado), de modo que
estados, reservas, comprovantes e a trilha de auditoria são gerados pelas mesmas regras usadas na
interface. Pode ser executada de novo sem duplicar: um marcador no banco indica que já foi feita.
"""
from datetime import date, datetime, time, timedelta, timezone

from . import relogio
from .db import transacao, um
from .dominio import regras
from .dominio.erros import ErroNegocio
from .servicos import autenticacao, cadastros, comercio, lotes, parametros, verificacao, auditoria

MARCADOR = "carga_demo"
SENHA_DEMO = "Demo@2026"

# RF-06 / Seção 11: catálogo completo de materiais.
MATERIAIS = [("Papel/papelão", "Papel"), ("Plástico PET", "Plástico"), ("PEAD", "Plástico"), ("PP", "Plástico"),
             ("Filme plástico", "Plástico"), ("Vidro", "Vidro"), ("Alumínio", "Metal"), ("Aço", "Metal")]

# Seção 11: 1 Admin, 1 Gestora, 1 Verificador, operadores das 3 cooperativas e usuários das 2 empresas (fictícios).
USUARIOS = [
    # email, nome, perfil, chave da organização
    ("admin@rastreio.demo", "Ana Admin (fictícia)", "admin", None),
    ("gestora@rastreio.demo", "Gabriela Gestora (fictícia)", "gestora", "gestora"),
    ("verificador@rastreio.demo", "Vítor Verificador (fictício)", "verificador", None),
    ("operador.curitiba@rastreio.demo", "Otávio Operador (fictício)", "operador", "coop1"),
    ("operador.londrina@rastreio.demo", "Olga Operadora (fictícia)", "operador", "coop2"),
    ("operador.maringa@rastreio.demo", "Osvaldo Operador (fictício)", "operador", "coop3"),
    ("empresa.bebidas@rastreio.demo", "Elisa Empresa (fictícia)", "empresa", "emp1"),
    ("empresa.higiene@rastreio.demo", "Eduardo Empresa (fictício)", "empresa", "emp2"),
]


def _dt(dia, hora=10):
    return datetime.combine(dia, time(hora, 0), tzinfo=relogio.FUSO).astimezone(timezone.utc)


class _Relogio:
    """Desloca o relógio do sistema para um instante do passado durante a carga."""

    def __init__(self, instante):
        self.instante = instante

    def __enter__(self):
        relogio.fixar(lambda: self.instante)
        return self

    def __exit__(self, *exc):
        relogio.liberar()


# RF-43: pode ser rodada de novo sem duplicar (marcador no banco).
def ja_carregada(con):
    return um(con, "SELECT 1 FROM parametro WHERE chave = ?", (MARCADOR,)) is not None


# RF-43: carga dos dados de demonstração da Seção 11 usando os próprios serviços do sistema.
def carregar(con, hoje=None, saida=print):
    if ja_carregada(con):
        saida("Dados de demonstração já carregados. Nada foi duplicado.")
        return False
    parametros.inicializar(con)
    hoje = hoje or relogio.hoje_local()
    inicio_ano = date(hoje.year, 1, 1)

    def dia(n):
        """n dias antes de hoje, sem sair do ano corrente (metas são do ano corrente)."""
        return max(inicio_ano, hoje - timedelta(days=n))

    ids = {}
    agora_real = relogio.agora()
    with _Relogio(_dt(dia(60), 8)):
        # Organizações (CNPJs fictícios com dígitos verificadores válidos)
        orgs = {
            "gestora": ("gestora", "Entidade Gestora Fictícia do Paraná", "900000010001", "Curitiba", "PR", None),
            "coop1": ("cooperativa", "Cooperativa Fictícia Recicla Curitiba", "900000020001", "Curitiba", "PR", None),
            "coop2": ("cooperativa", "Cooperativa Fictícia Mãos Verdes de Londrina", "900000030001", "Londrina", "PR", None),
            "coop3": ("cooperativa", "Cooperativa Fictícia Nova Esperança de Maringá", "900000040001", "Maringá", "PR", None),
            "emp1": ("empresa", "Bebidas Fictícias do Sul S.A.", "900000050001", "Curitiba", "PR", "Bebidas"),
            "emp2": ("empresa", "Higiene Exemplo Ltda.", "900000060001", "São José dos Pinhais", "PR", "Higiene pessoal"),
            "dest1": ("destinatario", "Recicladora Fictícia Plásticos Ponta Grossa", "900000070001", "Ponta Grossa", "PR", None),
            "dest2": ("destinatario", "Recicladora Exemplo Metais e Papel de Araucária", "900000080001", "Araucária", "PR", None),
        }
        with transacao(con):
            for nome, grupo in MATERIAIS:
                if not um(con, "SELECT 1 FROM material WHERE nome = ?", (nome,)):
                    con.execute("INSERT INTO material (nome, grupo, ativo) VALUES (?, ?, 1)", (nome, grupo))
            auditoria.registrar(con, None, "demo.materiais", "material", None, None,
                                {"materiais": [m[0] for m in MATERIAIS]})
            for chave, (tipo, razao, base, mun, uf, setor) in orgs.items():
                cnpj = regras.gerar_cnpj(base)
                existente = um(con, "SELECT id FROM organizacao WHERE cnpj = ?", (cnpj,))
                if existente:
                    ids[chave] = existente["id"]
                    continue
                cur = con.execute(
                    "INSERT INTO organizacao (tipo, razao_social, cnpj, municipio, uf, email, setor, status, criada_em) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (tipo, razao, cnpj, mun, uf, f"contato.{chave}@rastreio.demo", setor,
                     "pendente" if tipo == "cooperativa" else "ativo", relogio.agora_iso()))
                ids[chave] = cur.lastrowid
                auditoria.registrar(con, None, "demo.organizacao", "organizacao", cur.lastrowid, None,
                                    {"tipo": tipo, "razao_social": razao, "cnpj": cnpj})
            mat = {r["nome"]: r["id"] for r in con.execute("SELECT id, nome FROM material")}
            for m in ("Plástico PET", "PEAD", "PP", "Filme plástico"):
                con.execute("INSERT OR IGNORE INTO destinatario_material VALUES (?, ?)", (ids["dest1"], mat[m]))
            for m in ("Papel/papelão", "Vidro", "Alumínio", "Aço"):
                con.execute("INSERT OR IGNORE INTO destinatario_material VALUES (?, ?)", (ids["dest2"], mat[m]))
            # RNF-09: os materiais aceitos pelos destinatários também ficam na trilha.
            for dest in ("dest1", "dest2"):
                auditoria.registrar(con, None, "demo.destinatario_materiais", "organizacao", ids[dest], None,
                                    {"materiais_aceitos": [r["material_id"] for r in con.execute(
                                        "SELECT material_id FROM destinatario_material WHERE destinatario_id = ? "
                                        "ORDER BY 1", (ids[dest],))]})

        usuarios = {}
        for email, nome, perfil, org in USUARIOS:
            existente = um(con, "SELECT id FROM usuario WHERE email = ?", (email,))
            uid = existente["id"] if existente else cadastros.criar_usuario(
                con, None, nome, email, perfil, ids.get(org), SENHA_DEMO, _sem_controle=True)
            usuario_demo = autenticacao.carregar_usuario(con, uid)
            if not usuario_demo["aceite_termo_em"]:
                # RF-41 / RNF-09: o aceite do termo dos usuários de demonstração passa pelo serviço (gera auditoria).
                autenticacao.aceitar_termo(con, usuario_demo)
            usuarios[perfil if perfil not in ("operador", "empresa") else org] = autenticacao.carregar_usuario(con, uid)
        gestora = usuarios["gestora"]
        # Credenciamento: 2 cooperativas ativas, 1 pendente (Seção 11)
        # Seção 11: 2 cooperativas ativas e 1 pendente, todas no Paraná.
        cadastros.alterar_status_cooperativa(con, gestora, ids["coop1"], "ativo")
        cadastros.alterar_status_cooperativa(con, gestora, ids["coop2"], "ativo")

    def u(chave):
        return autenticacao.carregar_usuario(con, usuarios[chave]["id"])

    ver = usuarios["verificador"]
    ano = hoje.year
    # Metas do ano corrente
    with _Relogio(_dt(dia(59), 9)):
        # Seção 11: metas para o ano corrente.
        for emp, metas in (("emp1", [("Plástico PET", "5.000"), ("Alumínio", "800"), ("Vidro", "3.000")]),
                           ("emp2", [("Papel/papelão", "6.000"), ("PEAD", "2.500")])):
            for nome, kg in metas:
                if not um(con, "SELECT 1 FROM meta WHERE empresa_id = ? AND material_id = ? AND ano = ?",
                          (ids[emp], mat[nome], ano)):
                    cadastros.definir_meta(con, u(emp), ano, mat[nome], kg)

    seq = [0]

    def nfe(coop):
        seq[0] += 1
        cnpj = um(con, "SELECT cnpj FROM organizacao WHERE id = ?", (ids[coop],))["cnpj"]
        return f"41{hoje.strftime('%y%m')}{cnpj}55001{seq[0]:09d}1{seq[0]:08d}0"

    def novo_lote(coop, dias_atras, material, bruto, rejeito, dest, origem="nacional", obs=None, nf=None, mtr=None):
        with _Relogio(_dt(dia(dias_atras), 9)):
            n = nf or nfe(coop)
            dados = {"data_venda": dia(dias_atras).isoformat(), "material_id": mat[material], "peso_bruto": bruto,
                     "rejeito": rejeito, "destinatario_id": ids[dest], "nfe": n,
                     "mtr": mtr or f"MTR-{ano}-{seq[0]:06d}", "origem": origem, "observacoes": obs}
            return lotes.criar_rascunho(con, u(coop), dados)

    def submeter(coop, lid, dias_atras, hora=10):
        with _Relogio(_dt(dia(dias_atras), hora)):
            lotes.submeter(con, u(coop), lid)

    def verificar(lid, dias_atras, peso=None, justificativa=None, rejeitar=None, hora=14):
        with _Relogio(_dt(dia(dias_atras), hora)):
            verificacao.abrir(con, ver, lid)
            if rejeitar:
                verificacao.rejeitar(con, ver, lid, rejeitar)
            elif peso is not None:
                verificacao.homologar(con, ver, lid, peso, justificativa)

    def publicar(coop, lid, dias_atras, preco):
        with _Relogio(_dt(dia(dias_atras), 16)):
            comercio.publicar(con, u(coop), lid, preco)

    def vender(coop, emp, lid, dias_atras, valor=None, confirmar=True):
        with _Relogio(_dt(dia(dias_atras), 9)):
            rid = comercio.reservar(con, u(emp), lid)
        with _Relogio(_dt(dia(dias_atras), 11)):
            comercio.aceitar(con, u(coop), rid)
        reserva = comercio.obter_reserva(con, rid)
        with _Relogio(_dt(dia(dias_atras), 13)):
            comercio.informar_pagamento(con, u(emp), rid, dia(dias_atras).isoformat(),
                                        valor or regras.formatar_brl(reserva["valor_total_centavos"]).replace("R$ ", ""))
        if confirmar:
            with _Relogio(_dt(dia(dias_atras), 15)):
                return rid, comercio.confirmar_pagamento(con, u(coop), rid)
        return rid, None

    # 1-3: Rascunhos (incluindo os casos de borda de rejeito e de NF-e repetida)
    # Seção 11: pelo menos 15 lotes cobrindo todos os estados da Seção 6.1, mais os casos de borda obrigatórios.
    novo_lote("coop1", 3, "Plástico PET", "850,000", "40,000", "dest1", obs="Rascunho comum em edição.")
    novo_lote("coop1", 4, "Papel/papelão", "1.000,000", "400,000", "dest2",
              obs="CASO DE BORDA: rejeito de 40% (acima de PAR-01 = 30%). A submissão é bloqueada.")
    # 4-6: Certificados (PET, Papel, Alumínio)
    l_pet = novo_lote("coop1", 50, "Plástico PET", "2.400,000", "150,000", "dest1")
    submeter("coop1", l_pet, 49)
    verificar(l_pet, 48, peso="2.240,000")  # dentro da tolerância: homologa o declarado
    publicar("coop1", l_pet, 47, "2,10")
    vender("coop1", "emp1", l_pet, 45)
    l_pap = novo_lote("coop2", 44, "Papel/papelão", "3.100,000", "300,000", "dest2")
    submeter("coop2", l_pap, 43)
    verificar(l_pap, 41, peso="2.800,000")
    publicar("coop2", l_pap, 40, "0,85")
    vender("coop2", "emp2", l_pap, 38)
    l_alu = novo_lote("coop2", 37, "Alumínio", "520,000", "20,000", "dest2")
    submeter("coop2", l_alu, 36)
    verificar(l_alu, 35, peso="500,000")
    publicar("coop2", l_alu, 34, "6,40")
    vender("coop2", "emp1", l_alu, 33)
    # 7: CASO DE BORDA: comprovante cancelado (lote volta a Homologado)
    l_can = novo_lote("coop1", 32, "PEAD", "900,000", "50,000", "dest1",
                      obs="CASO DE BORDA: comprovante cancelado pela Gestora.")
    submeter("coop1", l_can, 31)
    verificar(l_can, 30, peso="850,000")
    publicar("coop1", l_can, 29, "1,90")
    _, cp_can = vender("coop1", "emp2", l_can, 28)
    with _Relogio(_dt(dia(27), 10)):
        comercio.cancelar_comprovante(con, gestora, cp_can,
                                      "Cancelamento demonstrativo: NF-e informada com divergência na conferência posterior.")
    # 8: CASO DE BORDA: divergência de peso acima de PAR-02 (homologado com o menor peso e justificativa)
    l_div = novo_lote("coop2", 26, "Vidro", "2.000,000", "100,000", "dest2",
                      obs="CASO DE BORDA: divergência de peso acima de PAR-02 (5%).")
    submeter("coop2", l_div, 25)
    verificar(l_div, 24, peso="1.700,000",
              justificativa="Pesagem na balança do destinatário apontou 1.700 kg; homologado com o menor peso.")
    # 9: Homologado à espera de publicação (já é o l_div). 9-11: Publicados
    l_pub1 = novo_lote("coop1", 22, "Plástico PET", "1.200,000", "60,000", "dest1")
    submeter("coop1", l_pub1, 21)
    verificar(l_pub1, 20, peso="1.140,000")
    publicar("coop1", l_pub1, 19, "2,20")
    l_pub2 = novo_lote("coop2", 22, "Aço", "1.500,000", "75,000", "dest2")
    submeter("coop2", l_pub2, 21, hora=11)
    verificar(l_pub2, 20, peso="1.425,000", hora=15)
    publicar("coop2", l_pub2, 19, "0,60")
    # 12: CASO DE BORDA: reserva prestes a expirar (~30 min) — Reservado
    l_exp = novo_lote("coop1", 18, "PP", "700,000", "35,000", "dest1",
                      obs="CASO DE BORDA: reserva prestes a expirar.")
    submeter("coop1", l_exp, 17)
    verificar(l_exp, 16, peso="665,000")
    publicar("coop1", l_exp, 15, "1,75")
    horas = parametros.obter(con, "PAR-03")
    # Seção 11 (caso de borda): reserva prestes a expirar (cerca de 30 minutos restantes).
    with _Relogio(agora_real - timedelta(hours=horas) + timedelta(minutes=30)):
        comercio.reservar(con, u("emp2"), l_exp)
    # 13: Reservado, aceito e com pagamento informado aguardando confirmação (próximo passo: Pago -> Certificado)
    l_res = novo_lote("coop2", 14, "Filme plástico", "600,000", "60,000", "dest1")
    submeter("coop2", l_res, 13)
    verificar(l_res, 12, peso="540,000")
    publicar("coop2", l_res, 11, "1,10")
    vender("coop2", "emp1", l_res, 2, confirmar=False)
    # 14: Rejeitado pelo Verificador (e clonado em novo rascunho vinculado)
    l_rej = novo_lote("coop1", 10, "Vidro", "1.000,000", "50,000", "dest2")
    submeter("coop1", l_rej, 9)
    verificar(l_rej, 8, rejeitar="MTR ilegível e sem confirmação do destinatário no manifesto.")
    with _Relogio(_dt(dia(7), 9)):
        original = lotes.obter_lote(con, l_rej)
        dados = lotes.dados_para_clone(original)
        dados.update(nfe=nfe("coop1"), mtr=f"MTR-{ano}-{seq[0]:06d}")
        lotes.clonar_rejeitado(con, u("coop1"), l_rej, dados)
    # 15: CASO DE BORDA: origem importada (rejeitado automaticamente pelo sistema)
    l_imp = novo_lote("coop2", 6, "Alumínio", "300,000", "10,000", "dest2", origem="importada",
                      obs="CASO DE BORDA: origem importada (RN-03).")
    submeter("coop2", l_imp, 5)
    verificar(l_imp, 4)
    # 16: Em verificação (aberto pelo verificador)
    l_ver = novo_lote("coop1", 5, "PEAD", "450,000", "20,000", "dest1")
    submeter("coop1", l_ver, 3)
    verificar(l_ver, 2)
    # 17-18: Submetidos (na fila)
    l_sub = novo_lote("coop2", 3, "Plástico PET", "980,000", "45,000", "dest1")
    submeter("coop2", l_sub, 2)
    l_sub2 = novo_lote("coop1", 2, "Papel/papelão", "1.300,000", "90,000", "dest2")
    submeter("coop1", l_sub2, 1)
    # 19: CASO DE BORDA: rascunho com NF-e repetida (mesma NF-e do lote certificado de PET)
    nfe_repetida = lotes.obter_lote(con, l_pet)["nfe"]
    novo_lote("coop1", 1, "Plástico PET", "500,000", "10,000", "dest1", nf=nfe_repetida, mtr=f"MTR-{ano}-REPETIDA",
              obs="CASO DE BORDA: NF-e repetida (já usada no lote nº %d). Tente submeter para ver o bloqueio." % l_pet)

    with transacao(con):
        con.execute("INSERT INTO parametro (chave, valor, atualizado_em) VALUES (?, ?, ?)",
                    (MARCADOR, "1", relogio.agora_iso()))
        auditoria.registrar(con, None, "demo.carga", "sistema", None, None, {"lotes": um(con, "SELECT COUNT(*) AS n FROM lote")["n"]})
    saida(f"Dados de demonstração carregados: {um(con, 'SELECT COUNT(*) AS n FROM lote')['n']} lotes.")
    return True
