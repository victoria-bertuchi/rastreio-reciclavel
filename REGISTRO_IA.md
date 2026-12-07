# REGISTRO_IA.md: como a IA foi utilizada

## Visão geral

| Item | Registro |
|---|---|
| Modelo | **Claude Opus 5.5** (Anthropic), ID `claude-opus-5-5` |
| Ambiente | Claude Code em um projeto do claude.ai (`rastreio reciclavel projeto`). Um "coordenador" (outra sessão do mesmo modelo) recebe as mensagens do projeto e abriu uma *thread* dedicada ao desenvolvimento, na qual todo o código foi escrito. |
| Quantidade de modelos | **Um único modelo**, sem comparação entre modelos e sem encadeamento de modelos diferentes. O coordenador apenas repassou as mensagens da responsável para a thread de desenvolvimento, sem alterar o conteúdo. |
| Responsável humana | Victória (equipe de desenvolvimento), que enviou os prompts e acompanhou o trabalho |
| Data | 27/11/2026 |
| Como os requisitos foram informados | Como **arquivos PDF anexados** à mensagem (não colados como texto): `Trabalho de MAD e QS (2).pdf` (proposta) e `Levantamento de requisitos (1).pdf` (Documento de Levantamento de Requisitos v1.0). A IA extraiu o texto com `pdftotext -layout` e leu os dois documentos integralmente antes de programar. |
| Outras fontes | Nenhuma. A IA não consultou a internet nem outros materiais sobre o tema. Os fatores de emissão (PAR-09) foram inventados e marcados como ilustrativos justamente por isso (DECISOES D-30). |

## Prompts, exatamente como foram enviados

### Prompt 1 (no chat do projeto, repassado pelo coordenador à thread)

```
Preciso do seu apoio no desenvolvimento de um sistema para um trabalho conjunto das disciplinas de Meio Ambiente e Desenvolvimento (MAD) e Qualidade de Software (QS). O grupo foi dividido em três frentes: levantamento de requisitos, desenvolvimento e testes. Sou a responsável pelo desenvolvimento, e a programação será feita por você, com o meu acompanhamento.

Conforme a proposta do trabalho, a equipe de desenvolvimento não tem contato com as equipes de requisitos e de testes e deve trabalhar exclusivamente a partir do documento de requisitos. Portanto, não utilize nenhuma outra informação sobre o tema além do material que eu enviar.

Na próxima mensagem enviarei a proposta do trabalho e o documento de requisitos. Por enquanto, confirme apenas que compreendeu o seu papel e aguarde os arquivos.
```

### Prompt 2 (no chat do projeto)

```
Abra uma thread para o desenvolvimento do sistema
```

### Prompt 3 (na thread de desenvolvimento, com os dois PDFs anexados)

```
Seguem em anexo a proposta do trabalho e o Documento de Levantamento de Requisitos v1.0. O documento de requisitos é a única referência sobre o que o sistema deve fazer. Leia-o integralmente antes de iniciar a programação.
Implemente o sistema de modo a atender todos os requisitos funcionais (RF), regras de negócio (RN) e requisitos não funcionais (RNF) descritos no documento.
Diretrizes para o desenvolvimento:

* A Seção 13 deixa a tecnologia em aberto. Escolha uma que funcione localmente, sem serviços pagos e sem depender de internet durante a execução, e que seja de fácil instalação em Windows, Linux e macOS. Justifique a escolha.
* Não há possibilidade de consultar a equipe de requisitos. Sempre que algo estiver ambíguo ou ausente, tome a decisão e registre-a no arquivo DECISOES.md, indicando o requisito envolvido, a interpretação adotada e o motivo.
* Não crie regras que não estejam no documento. Caso uma RN contradiga um RF, siga a RN e registre o conflito.
* Respeite as transições de estado da Seção 6.1 exatamente como descritas.
* Utilize apenas dados fictícios. Trata-se de uma simulação acadêmica, sem integração com sistemas reais (SINIR, NF-e, instituições bancárias).

Entregáveis:

1. Código-fonte organizado e versionado com git.
2. Testes automatizados, com prioridade para as regras de negócio e para as funcionalidades críticas (autenticação, reservas, pagamento e auditoria).
3. Dados de demonstração conforme a Seção 11.
4. Os arquivos README.md (instalação e uso), DECISOES.md (interpretações adotadas), PENDENCIAS.md (o que não foi implementado ou verificado, e por quê) e REGISTRO_IA.md (como a IA foi utilizada, incluindo os prompts exatamente como foram enviados).

Critérios para considerar a entrega concluída:

* Todos os testes devem passar, com a apresentação do resultado da execução.
* Para cada RF, RN e RNF, indicar se foi atendido, atendido parcialmente ou não atendido, e onde isso pode ser verificado (código, teste ou decisão).
* O que não pôde ser efetivamente testado (por exemplo, acessibilidade ou funcionamento em navegador real) deve constar no PENDENCIAS.md, e não ser apresentado como concluído.

Ao final, apresente um resumo de até 15 linhas com o que foi desenvolvido, os problemas encontrados nos testes e as pendências.
```

Mensagens posteriores da responsável (pedidos de manutenção, correções) devem ser acrescentadas abaixo, também na íntegra.

### Prompt 4 (na thread de desenvolvimento, sem anexos)

```
Acrescente comentários em português no código para facilitar a compreensão, indicando nos trechos principais qual requisito está sendo atendido. Não altere nenhuma linha de código e, ao final, execute os testes novamente.
```

**Como foi atendido:** foram acrescentadas 182 linhas de comentário (`# RF-xx`, `# RN-xx`, `# RNF-xx`, com referência às decisões) acima dos trechos principais dos 19 arquivos Python, e nenhuma linha existente foi alterada ou removida. A conferência foi automática: os tokens de código de cada arquivo (ignorando comentários) foram comparados com a versão anterior do git, e o diff tem 182 linhas adicionadas e 0 removidas, todas de comentário. Depois, a suíte completa foi executada de novo: 173 testes aprovados, 0 falhas, mesma cobertura (2377 instruções, 93%). O resultado está em `docs/resultado_testes.txt`.

### Prompt 5 (na thread de desenvolvimento, sem anexos)

```
Antes de encaminhar o sistema à equipe de testes, revise a entrega comparando-a, item por item, com o documento de requisitos. Verifique se há requisitos não implementados, regras implementadas de forma diferente da descrita e decisões que contradigam o documento.

Caso encontre algum problema, faça a correção, execute novamente os testes e atualize o DECISOES.md e o PENDENCIAS.md. Informe o que foi encontrado e o que foi alterado. Se nada for encontrado, informe também.
```

**Como foi atendido:** a IA comparou o código com cada item das Seções 4 a 13 e listou todas as validações existentes para encontrar regras não previstas no documento. Ela encontrou 9 problemas e corrigiu todos:
- 4 divergências: datas fora do padrão dd/mm/aaaa (Seção 5.2), alterações sem auditoria (RNF-09), um 404 no lugar de 403 (RF-02) e dados comerciais visíveis ao Verificador (RN-12);
- 5 regras inventadas, que foram removidas: tamanho mínimo de senha, data de pagamento não futura, anexo só antes da homologação, formato restrito do MTR e tamanhos mínimos de nomes.

Também acrescentou 8 testes. A suíte foi executada de novo: 181 aprovados, 0 falhas. Nenhum requisito não implementado foi encontrado. As decisões mantidas que divergem da letra do documento estão em DECISOES D-49. Detalhes em DECISOES D-46 a D-49 e PENDENCIAS §6.

### Prompt 6 (na thread de desenvolvimento, sem anexos)

```
Descreva o passo a passo para executar o sistema em um computador com Windows, desde a instalação, e elabore um roteiro de demonstração de cerca de 5 minutos para a apresentação, indicando com qual usuário acessar, o que mostrar em cada tela e em que ordem.
```

**Como foi atendido:** a IA escreveu um documento separado com a instalação no Windows (Python, bibliotecas, carga de demonstração, execução e recomeço do zero) e um roteiro de 5 minutos em 6 blocos, com usuário, tela e lote de cada passo. O código não foi alterado. O fluxo do roteiro foi conferido em Linux com uma carga nova dos dados. A execução no Windows foi testada na máquina da responsável pelo desenvolvimento.

## Como a IA trabalhou (sequência)

1. Leu a proposta e o documento de requisitos inteiros (texto extraído dos PDFs).
2. Escolheu a tecnologia (DECISOES D-01) e testou a instalação das dependências no ambiente.
3. Escreveu o esquema do banco, as regras puras (`dominio/regras.py`), os serviços, as rotas e as telas, registrando cada ambiguidade em DECISOES.md à medida que aparecia.
4. Escreveu a carga de demonstração (Seção 11) usando os próprios serviços do sistema.
5. Escreveu e executou os testes automatizados (pytest). As falhas encontradas e as correções estão em PENDENCIAS.md §5.
6. Rodou o sistema de verdade (servidor local) e fez uma verificação adicional em **Chrome headless** com Playwright (instalado só no ambiente da IA, não é dependência do projeto). Essa verificação revelou e levou à correção de problemas de layout em 360 px.
7. Escreveu README, DECISOES, PENDENCIAS, RASTREABILIDADE e este registro, e versionou tudo com git.

## Observações relevantes para QS

- **Margem de interpretação:** DECISOES.md lista mais de 40 pontos em que o documento era ambíguo ou omisso, e 3 conflitos (RF-13 × RN-06; RN-02 × RN-14; RN-12 × RF-18). São bons candidatos a casos de teste da equipe de testes.
- **Os testes foram escritos pela mesma IA que escreveu o código.** Eles verificam a interpretação adotada nas decisões, não necessariamente a intenção da equipe de requisitos. Uma interpretação diferente da equipe de testes pode revelar falhas que esses testes não detectam.
- O ambiente da IA era Linux, com Python 3.13 e Chrome. Windows, macOS e Firefox não foram testados (PENDENCIAS.md).
