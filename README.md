# Rastreio Reciclável

Protótipo acadêmico (trabalho conjunto de MAD e QS) de uma aplicação web que registra, valida e certifica lotes de material reciclável coletados por cooperativas de catadores. Ele simula, de forma simplificada, o fluxo de certificados de crédito de reciclagem: as empresas comprovam a recuperação de embalagens e as cooperativas são remuneradas por isso.

> **Simulação acadêmica.** Os dados são fictícios e não há integração com SINIR, MTR oficial, NF-e ou bancos. Os comprovantes não têm valor jurídico.

Implementado exclusivamente a partir do *Documento de Levantamento de Requisitos v1.0*. Veja também:

- [DECISOES.md](DECISOES.md): interpretações de pontos ambíguos e conflitos.
- [PENDENCIAS.md](PENDENCIAS.md): o que não foi implementado ou verificado.
- [RASTREABILIDADE.md](RASTREABILIDADE.md): situação de cada RF, RN e RNF e onde verificar.
- [REGISTRO_IA.md](REGISTRO_IA.md): como a IA foi usada.

## Pré-requisitos

- **Python 3.10 ou mais recente** ([python.org](https://www.python.org/downloads/)). No Windows, marque "Add python.exe to PATH" na instalação.
- Internet **apenas na instalação** (para baixar 3 pacotes). A execução é 100% local e offline.
- Navegador Chrome ou Firefox recente.

Tecnologia: Python + Flask + SQLite + bcrypt (a justificativa está em DECISOES D-01).

## Instalação e execução (3 comandos)

Dentro da pasta do projeto:

```bash
python -m pip install -r requirements.txt   # 1. instala Flask, bcrypt e tzdata
python -m rastreio demo                      # 2. cria o banco e carrega os dados de demonstração
python -m rastreio                           # 3. inicia o sistema
```

Abra **http://127.0.0.1:5000** no navegador. Para encerrar, use Ctrl+C.

- No Windows, se `python` não for reconhecido, use `py` no lugar (ex.: `py -m rastreio`). No macOS e em algumas distribuições Linux, use `python3`.
- Opcionalmente, crie um ambiente virtual antes do passo 1: `python -m venv .venv` e depois ative-o (Windows: `.venv\Scripts\activate`; Linux/macOS: `source .venv/bin/activate`).
- O banco, a chave de sessão, os anexos e o log de erros ficam na pasta `instancia/`, criada automaticamente e ignorada pelo git. Para começar do zero, apague essa pasta e rode o passo 2 de novo.
- O passo 2 pode ser repetido sem duplicar dados (RF-43).

### Outros comandos

| Comando | O que faz |
|---|---|
| `python -m rastreio --porta 8080` | inicia em outra porta |
| `python -m rastreio auditoria` | verifica a integridade da trilha de auditoria (RF-38) |
| `python -m rastreio expirar` | expira reservas vencidas manualmente (o servidor já faz isso sozinho a cada 20 s) |

## Usuários de teste

Todos usam a senha **`Demo@2026`**. Nomes, e-mails e CNPJs são fictícios.

| Perfil | E-mail | Organização |
|---|---|---|
| Admin | admin@rastreio.demo | (sem organização) |
| Gestora | gestora@rastreio.demo | Entidade Gestora Fictícia do Paraná |
| Verificador | verificador@rastreio.demo | (sem organização) |
| Operador | operador.curitiba@rastreio.demo | Cooperativa Fictícia Recicla Curitiba (ativa) |
| Operador | operador.londrina@rastreio.demo | Cooperativa Fictícia Mãos Verdes de Londrina (ativa) |
| Operador | operador.maringa@rastreio.demo | Cooperativa Fictícia Nova Esperança de Maringá (**pendente**: não cria lotes) |
| Empresa | empresa.bebidas@rastreio.demo | Bebidas Fictícias do Sul S.A. |
| Empresa | empresa.higiene@rastreio.demo | Higiene Exemplo Ltda. |

Sem login: **Consulta pública de comprovante** em `/consulta`.

## Dados de demonstração (Seção 11)

- 1 Admin, 1 Gestora e 1 Verificador.
- 3 cooperativas no Paraná (2 ativas e 1 pendente), 2 empresas e 2 destinatários.
- Os 8 materiais do catálogo.
- Metas das duas empresas para o ano corrente.
- 18 lotes cobrindo todos os estados (o estado *Pago* é transitório e aparece no histórico dos lotes certificados, ver DECISOES D-17).

Casos de borda (procure por "CASO DE BORDA" nas observações dos lotes):

| Caso | Onde ver |
|---|---|
| Rejeito acima de 30% | rascunho de Papel da cooperativa de Curitiba; submeter é bloqueado |
| Origem importada | lote de Alumínio de Londrina, rejeitado automaticamente com "origem importada" |
| Tentativa de NF-e repetida | rascunho de PET de Curitiba com a NF-e de um lote certificado; submeter mostra o conflito |
| Divergência de peso acima de 5% | lote de Vidro de Londrina, homologado com o menor peso e justificativa |
| Reserva prestes a expirar | lote de PP reservado pela empresa de higiene; vence cerca de 30 min após a carga |
| Comprovante cancelado | lote de PEAD, cancelado pela Gestora e de volta a Homologado |

Há também uma reserva aceita **com pagamento informado aguardando confirmação** (lote de Filme plástico). Entre como `operador.londrina` e confirme o pagamento para ver Reservado → Pago → Certificado e a emissão do comprovante.

## Roteiro rápido

1. **Operador** (Curitiba): Lotes → Novo lote → preencha (o peso líquido aparece em tempo real) → Salvar → Submeter.
2. **Verificador**: Verificação → Abrir → informe o peso confirmado → Homologar (ou Rejeitar com motivo).
3. **Operador**: no lote homologado, informe o preço por kg → Publicar.
4. **Empresa**: Vitrine → Detalhes → Reservar.
5. **Operador**: Reservas e pagamentos → Aceitar.
6. **Empresa**: Reservas e pagamentos → Informar pagamento.
7. **Operador**: Confirmar recebimento → o comprovante é emitido e a meta da empresa é atualizada.
8. **Empresa**: Comprovantes → Versão para impressão/PDF, ou o link de consulta pública.
9. **Gestora**: Comprovantes → Cancelar (com motivo); Auditoria → Verificar integridade.

## Testes automatizados

```bash
python -m pip install -r requirements-dev.txt
python -m pytest                                   # 181 testes
python -m pytest --cov=rastreio --cov-report=term  # com cobertura
```

O resultado da última execução (181 aprovados, cobertura total de 93%, `dominio/regras.py` com 99%) está em [docs/resultado_testes.txt](docs/resultado_testes.txt).

| Arquivo | Cobre |
|---|---|
| `tests/test_regras.py` | regras puras: CNPJ, pesos, RN-04, RN-05, máquina de estados exaustiva (RN-06), RN-07, RN-08, RN-10 |
| `tests/test_cadastros_autenticacao.py` | RF-01 (bloqueio), RF-03 a RF-08, RF-40 a RF-42 |
| `tests/test_lotes_verificacao.py` | RF-09 a RF-20, RN-01 a RN-06, RN-11 e RN-13 (gatilhos do banco) |
| `tests/test_comercio.py` | RF-21 a RF-36, reservas simultâneas com threads (RF-23), expiração (RF-25), transação desfeita (RNF-03), dupla contagem (RF-28) |
| `tests/test_auditoria.py` | RF-37 e RF-38, incluindo adulteração detectada |
| `tests/test_web.py` | todas as telas por perfil, 403 auditado (RF-02), CSRF, XSS, sessão, termo LGPD, fluxo completo pela interface, CSV, linha de comando |
| `tests/test_demo_desempenho.py` | Seção 11, RF-43 e RNF-01 (10.000 lotes e 50 organizações) |

Verificação opcional em navegador real (Chrome headless, fora da suíte): `pip install playwright` e depois `python scripts/verificacao_navegador.py`. Ela checa rolagem horizontal em 360 px, o peso líquido em tempo real, o foco do teclado e o contraste. Resultado em [docs/resultado_navegador.txt](docs/resultado_navegador.txt), com capturas em `docs/capturas/`.

## Estrutura

```
rastreio/
  dominio/regras.py     regras de negócio puras (RN-01 a RN-14), sem banco nem web
  dominio/erros.py      exceções com mensagens em pt-BR
  servicos/             casos de uso: transação, controle de acesso, auditoria, notificações
  web/rotas.py          rotas HTTP (finas, delegam aos serviços)
  templates/, static/   telas (Jinja2), CSS e JS sem dependências externas
  schema.sql            esquema SQLite com UNIQUE, FK, CHECK e gatilhos (RNF-04, RN-11, RN-13)
  demo.py               carga de demonstração (RF-43)
  app.py                configuração, sessão, CSRF, cabeçalhos de segurança, log e expiração automática
tests/                  testes automatizados (pytest)
scripts/                verificação opcional em navegador
docs/                   resultados de testes e capturas
```

Não há API interna (JSON) exposta. Todas as telas são páginas HTML (Seção 10).
