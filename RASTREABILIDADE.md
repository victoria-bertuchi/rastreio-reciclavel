# RASTREABILIDADE.md: situação de cada requisito

Legenda: ✅ **Atendido** · 🟡 **Atendido parcialmente** · ❌ **Não atendido**.
"Teste" indica arquivo e função em `tests/`. "Decisão" remete a DECISOES.md. "Pendência" remete a PENDENCIAS.md.
Todos os testes citados passaram na execução registrada em `docs/resultado_testes.txt` (181 aprovados, 0 falhas).

## Regras de negócio

| ID | Situação | Código | Teste | Decisão |
|---|---|---|---|---|
| RN-01 | ✅ | `servicos/lotes.py::_exigir_cooperativa_ativa` | `test_lotes_verificacao::test_cooperativa_nao_ativa_nao_cria_nem_submete` | D-39 |
| RN-02 | ✅ | `lotes.py::conflitos_unicidade`; `schema.sql` (`ux_lote_nfe`, `ux_lote_mtr`, `ux_comprovante_lote_valido`) | `test_nfe_repetida_mesma_organizacao_indica_lote`, `test_unicidade_aplicada_no_banco`, `test_comercio::test_impede_segundo_comprovante` | D-07, D-15 |
| RN-03 | ✅ | `servicos/verificacao.py::abrir`, `homologar` | `test_origem_importada_rejeitada_automaticamente`, `test_importado_nao_pode_ser_homologado_mesmo_forcando_estado` | D-08 |
| RN-04 | ✅ | `dominio/regras.py::peso_liquido`, `validar_rejeito_para_submissao`; CHECK no banco | `test_regras::test_rejeito_*`, `test_rejeito_acima_do_limite_bloqueia_submissao`, `test_rejeito_respeita_par01` | D-06b |
| RN-05 | ✅ | `regras.py::peso_para_homologar` | `test_regras::test_divergencia_*`, `test_homologar_com_divergencia_usa_menor_peso` | D-10, D-11 |
| RN-06 | ✅ | `regras.py::TRANSICOES`, `lotes.py::mudar_estado` | `test_regras::test_maquina_de_estados_exaustiva` (todos os pares × atores), `test_transicoes_invalidas_pelos_servicos` | D-08, D-17 |
| RN-07 | ✅ | `regras.py::periodo_apuracao`; `paineis.py::painel_empresa` | `test_regras::test_periodo_ano_civil_da_venda`, `test_comercio::test_painel_empresa_meta_e_periodo` | — |
| RN-08 | ✅ | `regras.py::valor_total`, `validar_preco` | `test_regras::test_valor_total_arredonda_duas_casas`, `test_publicar_exige_preco_positivo_e_despublicar` | D-14 |
| RN-09 | ✅ | `comercio.py::reservar`, `expirar_reservas`; índice `ux_reserva_ativa` | `test_reserva_e_bloqueio_para_outra_empresa`, `test_expiracao_automatica`, `test_uma_reserva_ativa_por_lote_no_banco` | D-16 |
| RN-10 | ✅ | `comercio.py::emitir_comprovante`, `AVISO_SIMULACAO`; `regras.py::situacao_meta` | `test_emissao_do_comprovante`, `test_comprovante_cobre_peso_homologado`, `test_painel_empresa_meta_e_periodo` | D-14 |
| RN-11 | ✅ | gatilho `tg_lote_imutavel`; edição só em Rascunho | `test_lote_homologado_imutavel_no_banco`, `test_submissao_trava_edicao`, `test_clonar_rejeitado` | — |
| RN-12 | ✅ | `servicos/acesso.py`, `regras.py::pode_ver_lote`, filtros nas listagens | `test_regras::test_pode_ver_lote`, `test_listagem_filtra_pagina_e_respeita_organizacao`, `test_web::test_acesso_negado_*`, `test_csv_utf8_separador_e_rn12`, `test_verificador_nao_ve_dados_comerciais_do_lote` | D-12, D-25, D-33 |
| RN-13 | ✅ | gatilhos `tg_*_sem_delete`; `cadastros.py::anonimizar_usuario` | `test_registros_nunca_apagados`, `test_anonimizacao_preserva_auditoria` | D-24 |
| RN-14 | ✅ | `comercio.py::cancelar_comprovante` | `test_cancelamento_pela_gestora` | D-15 |

## Requisitos funcionais

| ID | Prior. | Situação | Código | Teste | Decisão / Pendência |
|---|---|---|---|---|---|
| RF-01 | Deve | ✅ | `servicos/autenticacao.py` | `test_login_*`, `test_bloqueio_apos_falhas_e_liberacao`, `test_bloqueio_respeita_parametros`, `test_web::test_login_invalido_mensagem_generica` | D-26 |
| RF-02 | Deve | ✅ | `acesso.py`, `app.py::acesso_negado`, decorador `perfis` | `test_web::test_acesso_negado_403_em_portugues_e_auditado` (9 casos), `test_post_negado_tambem_e_auditado`, `test_editar_organizacao_da_gestora_sem_permissao_da_403_auditado` | D-48 |
| RF-03 | Deve | ✅ | `cadastros.py::criar_organizacao`, `alterar_status_cooperativa` | `test_cooperativa_nasce_pendente_e_cnpj_validado`, `test_so_gestora_altera_status`, `test_cnpj_unico_tambem_no_banco` | D-04 |
| RF-04 | Deve | ✅ | idem | `test_empresa_mesmas_validacoes_de_cnpj` | D-04 |
| RF-05 | Deve | ✅ | `lotes.py::validar_dados_lote` | `test_destinatario_deve_aceitar_material`, `test_destinatario_exige_materiais` | D-05 |
| RF-06 | Deve | ✅ | `cadastros.py::alterar_ativo_material` | `test_material_inativo_preserva_historico`, `test_material_inativo_nao_entra_em_novo_lote` | D-38 |
| RF-07 | Deve | ✅ | `cadastros.py` (usuários) | `test_usuario_desativado_nao_entra`, `test_nao_desativa_ultimo_admin`, `test_redefinir_senha` | D-06 |
| RF-08 | Deve | ✅ | `cadastros.py::definir_meta`; UNIQUE e CHECK no banco | `test_meta_unica_e_maior_que_zero`, `test_web::test_metas_pela_tela` | D-20 |
| RF-09 | Deve | ✅ | `lotes.py::criar_rascunho`, `editar_rascunho` | `test_rascunho_valida_campos_obrigatorios`, `test_data_venda_futura_recusada`, `test_rascunho_editavel` | D-05b |
| RF-10 | Deve | ✅ | `regras.py`; `static/app.js` (tempo real) | `test_peso_liquido_calculado`, `test_rejeito_acima_do_limite_bloqueia_submissao`; tempo real verificado no Chrome (`docs/resultado_navegador.txt`) | — |
| RF-11 | Deve | ✅ | `lotes.py::conflitos_unicidade`, `submeter` | `test_nfe_repetida_mesma_organizacao_indica_lote`, `test_mtr_repetido_outra_organizacao_nao_indica_lote`, `test_web::test_submeter_nfe_repetida_pela_tela_mostra_campo_e_lote` | D-07, D-09 |
| RF-12 | Deve | ✅ | `lotes.py::submeter`, `editar_rascunho` | `test_submissao_trava_edicao` | — |
| RF-13 | Deve | 🟡 | `verificacao.py::abrir` | `test_origem_importada_rejeitada_automaticamente` | **D-08 (conflito com RN-06):** a rejeição ocorre ao abrir a verificação, não no instante da submissão |
| RF-14 | Deveria | ✅ | `servicos/importacao.py` | `test_importacao_csv_linha_a_linha`, `test_importacao_cabecalho_invalido_e_modelo`, `test_web::test_importacao_csv_pela_tela` | D-37 |
| RF-15 | Deve | ✅ | `lotes.py::listar` | `test_listagem_filtra_pagina_e_respeita_organizacao`, `test_demo_desempenho::test_desempenho_*` | D-45; Pendência §1 (RNF-01) |
| RF-16 | Poderia | ✅ | `lotes.py::anexar`, `validar_anexo` | `test_anexos`, `test_anexo_permitido_em_qualquer_estado`, `test_web::test_upload_anexo_pela_tela` | D-32 |
| RF-17 | Deveria | ✅ | `lotes.py::clonar_rejeitado` | `test_clonar_rejeitado`, `test_web::test_clonar_e_editar_pela_tela` | — |
| RF-18 | Deve | ✅ | `verificacao.py::fila` | `test_fila_ordenada_por_submissao` | D-12 |
| RF-19 | Deve | ✅ | `verificacao.py::abrir` | `test_abrir_registra_quem_abriu_e_bloqueia_outro` | D-13 |
| RF-20 | Deve | ✅ | `verificacao.py::homologar`, `rejeitar` | `test_homologar_*`, `test_rejeitar_exige_motivo` | D-10, D-11 |
| RF-21 | Deve | ✅ | `comercio.py::publicar`, `despublicar` | `test_publicar_exige_preco_positivo_e_despublicar` | D-40 |
| RF-22 | Deve | ✅ | `comercio.py::vitrine` | `test_vitrine_so_publicados_sem_dados_internos`, `test_vitrine_filtros_e_ordenacao`, `test_web::test_fluxo_completo_pela_interface` | D-33 |
| RF-23 | Deve | ✅ | `comercio.py::reservar`, `db.py::transacao` (BEGIN IMMEDIATE) | `test_reservas_simultaneas_so_uma_tem_sucesso` (8 threads) | Pendência §2 |
| RF-24 | Deve | ✅ | `comercio.py::aceitar`, `recusar` | `test_recusa_volta_a_publicado_e_notifica` | D-16 |
| RF-25 | Deve | ✅ | `comercio.py::expirar_reservas`, `app.py::_iniciar_expiracao` | `test_expiracao_automatica`, `test_tarefa_periodica_expira_em_ate_um_minuto`, `test_reserva_aceita_nao_expira` | D-02, D-16; Pendência §2 |
| RF-26 | Deve | ✅ | `comercio.py::informar_pagamento`, `confirmar_pagamento` | `test_pagamento_so_depois_do_aceite`, `test_pagamento_divergente_exige_justificativa_e_nao_gera_comprovante` | D-18, D-19 |
| RF-27 | Deve | ✅ | `comercio.py::emitir_comprovante` | `test_emissao_do_comprovante`, `test_hash_detecta_adulteracao` | D-17 |
| RF-28 | Deve | ✅ | `emitir_comprovante`, `tentar_emitir_comprovante`; índice único | `test_impede_segundo_comprovante` | D-15 |
| RF-29 | Deveria | ✅ | `comercio.py::consulta_publica`, rota `/consulta` | `test_consulta_publica_sem_valor_nem_contato`, `test_web::test_consulta_publica_sem_login` | D-34 |
| RF-30 | Deveria | 🟡 | `templates/comprovante_impressao.html` | `test_web::test_fluxo_completo_pela_interface` (confere ID, hash, massa, valor e aviso) | D-02; Pendência §1: HTML imprimível, impressão não verificada |
| RF-31 | Poderia | ✅ | `comercio.py::cancelar_comprovante` | `test_cancelamento_pela_gestora`, `test_web::test_acoes_de_comercio_pela_tela` | — |
| RF-32 | Deve | ✅ | `paineis.py::painel_empresa` | `test_painel_empresa_meta_e_periodo`, `test_cancelamento_pela_gestora` (cancelado sai da soma) | D-20 |
| RF-33 | Deve | ✅ | `paineis.py::painel_cooperativa` | `test_painel_cooperativa` | D-21 |
| RF-34 | Deveria | ✅ | `paineis.py::painel_gestora` | `test_painel_gestora` | D-22 |
| RF-35 | Poderia | ✅ | `paineis.py::emissoes_evitadas`; PAR-09 | `test_emissoes_evitadas_ilustrativas` | D-30 (fatores ilustrativos) |
| RF-36 | Deveria | ✅ | `paineis.py::gerar_csv`, `csv_*` | `test_csv_utf8_separador_e_rn12`, `test_web::test_csv_lotes_utf8_e_separador` | D-23 |
| RF-37 | Deve | ✅ | `servicos/auditoria.py`; gatilhos `tg_auditoria_*` | `test_toda_acao_gera_evento_com_antes_e_depois`, `test_eventos_nao_podem_ser_editados_nem_excluidos` | D-02, D-24 |
| RF-38 | Deveria | ✅ | `auditoria.py::verificar_cadeia`; tela e comando `python -m rastreio auditoria` | `test_verificacao_aponta_primeiro_evento_adulterado`, `test_verificacao_detecta_quebra_do_encadeamento`, `test_web::test_auditoria_verificar_pela_tela` | Pendência §2 |
| RF-39 | Deveria | ✅ | `servicos/notificacoes.py` | `test_recusa_volta_a_publicado_e_notifica`, `test_web::test_notificacoes_visiveis_so_ao_destinatario` | D-35 |
| RF-40 | Deve | ✅ | `servicos/parametros.py::alterar` | `test_parametro_exige_confirmacao_faixa_e_auditoria`, `test_web::test_parametro_pela_tela_exige_confirmacao` | D-31 |
| RF-41 | Deveria | ✅ | `autenticacao.py::aceitar_termo`; `app.py` (redirecionamento) | `test_aceite_do_termo`, `test_web::test_termo_obrigatorio_no_primeiro_acesso` | — |
| RF-42 | Poderia | ✅ | `cadastros.py::anonimizar_usuario` | `test_anonimizacao_preserva_auditoria` | D-24 |
| RF-43 | Deve | ✅ | `rastreio/demo.py`; `python -m rastreio demo` | `test_carga_pode_ser_repetida_sem_duplicar`, `test_secao_11_*`, `test_linha_de_comando` | D-36 |

## Requisitos não funcionais

| ID | Situação | Onde verificar | Observação |
|---|---|---|---|
| RNF-01 | 🟡 | `test_demo_desempenho::test_desempenho_listagens_e_paineis`, `test_desempenho_pela_tela` | Medido no servidor, não no navegador (Pendência §1) |
| RNF-02 | 🟡 | `autenticacao.py` (bcrypt), `app.py` (CSRF, CSP, sessão), `test_web::test_csrf_obrigatorio`, `test_cabecalhos_de_seguranca_e_escape_xss`, `test_sessao_expira_por_inatividade` | Sem HTTPS nem teste de intrusão (Pendência §1) |
| RNF-03 | ✅ | `db.py::transacao`; `test_transacao_desfaz_tudo_em_falha`, `test_reservas_simultaneas_so_uma_tem_sucesso` | — |
| RNF-04 | ✅ | `schema.sql`; `test_unicidade_aplicada_no_banco`, `test_cnpj_unico_tambem_no_banco`, `test_uma_reserva_ativa_por_lote_no_banco` | — |
| RNF-05 | 🟡 | templates, `static/estilo.css`, `test_formulario_com_erro_mantem_dados_e_indica_campos`, `docs/resultado_navegador.txt` | WCAG não auditado por completo (Pendência §1) |
| RNF-06 | 🟡 | `docs/resultado_navegador.txt` (somente Chrome) | Firefox não testado (Pendência §1) |
| RNF-07 | 🟡 | README (3 comandos) | Testado no Linux e no Windows; macOS não testado (Pendência §1) |
| RNF-08 | ✅ | camadas `dominio/`, `servicos/`, `web/`; cobertura de 99% em `dominio/regras.py` e 93% no total | Cobertura medida por arquivo (Pendência §1) |
| RNF-09 | ✅ | `auditoria.registrar` em todos os serviços que alteram dados, inclusive inicialização e carga; `test_toda_acao_gera_evento_com_antes_e_depois`, `test_inicializacao_dos_parametros_gera_auditoria`, `test_carga_demo_audita_todas_as_alteracoes` | D-47 |
| RNF-10 | ✅ | só nome e e-mail em `usuario`; trilha sem dados pessoais (D-24); `test_anonimizacao_preserva_auditoria` | — |
| RNF-11 | ✅ | `app.py::erro_geral` e log em `instancia/logs/erros.log`; `test_erro_inesperado_vai_para_o_log_sem_detalhes_ao_usuario` | — |
| RNF-12 | ✅ | `regras.py::formatar_*`, `ler_data_br`, `data_para_campo`, `kg_para_gramas`; `test_formatacao_brasileira`, `test_kg_para_gramas`, `test_web::test_campos_de_data_em_formato_brasileiro` | D-29, D-46 |

## Resumo

- **RN:** 14 de 14 atendidas.
- **RF:** 41 atendidos e 2 parcialmente (RF-13 por conflito com RN-06; RF-30 por impressão não verificada em navegador), de 43.
- **RNF:** 7 atendidos e 5 parcialmente (RNF-01, 02, 05, 06 e 07), de 12. Nenhum requisito ficou não atendido.
