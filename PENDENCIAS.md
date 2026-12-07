# PENDENCIAS.md: o que não foi implementado, o que foi parcial e o que não pôde ser verificado

Nada aqui é apresentado como concluído. O critério usado foi: só consta como **verificado** o que tem teste automatizado executado com sucesso (ver `docs/resultado_testes.txt`) ou verificação registrada em `docs/resultado_navegador.txt`.

## 1. Requisitos atendidos parcialmente

| Requisito | O que falta | Por quê |
|---|---|---|
| **RNF-05** Usabilidade e WCAG 2.1 AA | Foram feitos: rótulos em todos os campos, `aria-invalid` e mensagens por campo, link "Pular para o conteúdo", foco visível, contraste calculado (todas as combinações principais ≥ 7:1, ver `docs/resultado_navegador.txt`), ausência de rolagem horizontal em 360 px nas 9 telas principais (Chrome headless). **Não foram feitos:** auditoria WCAG completa (todos os critérios), teste com leitor de tela (NVDA, VoiceOver), navegação completa só por teclado em todas as telas, ferramenta automática como axe ou Lighthouse e revisão por pessoa com deficiência. As tabelas largas (lotes, vitrine, auditoria) rolam horizontalmente **dentro** do próprio quadro em telas estreitas, não na página. | Fora do alcance de testes automatizados sem ferramentas adicionais. É necessária avaliação humana. |
| **RNF-06** Chrome e Firefox (duas últimas versões) | Só foi executado o **Chrome** (versão instalada no ambiente, headless) pelo script `scripts/verificacao_navegador.py`. **Firefox não foi testado.** Nenhum navegador foi testado com interação humana. | O ambiente de desenvolvimento só tinha o Chrome. |
| **RNF-07** Portabilidade (Windows, Linux, macOS) | A instalação e a execução foram testadas no **Linux** (Python 3.13) e no **Windows**, na máquina da responsável pelo desenvolvimento. As instruções para macOS estão no README, mas **não foram executadas** nesse sistema. A versão mínima declarada (Python 3.10) também **não foi testada**. | Não havia macOS disponível. As dependências têm pacotes prontos para os três sistemas, mas isso não substitui o teste. |
| **RNF-01 / RF-15** Desempenho (2 s com 10.000 lotes e 50 organizações) | Medido **no servidor** (camada de serviço e requisição HTTP pelo cliente de testes do Flask), com dados sintéticos inseridos diretamente no banco. Todas as medições ficaram abaixo de 0,01 s nos serviços e abaixo de 2 s nas requisições. **Não foi medido** o tempo percebido no navegador (renderização e rede), nem em máquina mais modesta. | O teste mede o que pode ser medido de forma automatizada e reproduzível. |
| **RF-30** Exportar comprovante em PDF | Implementado como **HTML imprimível** (permitido pelo requisito). O PDF é gerado pelo navegador ("Imprimir → Salvar como PDF"). A impressão real **não foi verificada** em navegador. | Evita dependência de biblioteca de PDF (DECISOES D-02). |
| **RNF-08** Cobertura de 60% nas regras RN-01 a RN-14 | A cobertura medida é de **99%** em `rastreio/dominio/regras.py` e de **93%** no pacote todo. A cobertura não é medida **por regra** individualmente: a rastreabilidade de cada RN até os testes está em RASTREABILIDADE.md. | O pytest-cov mede por arquivo e linha, não por regra. |
| **RNF-02** Segurança | Implementados: bcrypt, CSRF, escape contra XSS e CSP, consultas parametrizadas, expiração de sessão e chave fora do código. **Não feitos:** HTTPS (uso local em 127.0.0.1) e a flag `Secure` no cookie (exige HTTPS). Também não houve teste de intrusão nem varredura automatizada de vulnerabilidades. | Protótipo local. Exigiria certificado e configuração de servidor. |

## 2. Itens implementados, mas com limitação conhecida

- **RF-25 (expiração em até 1 minuto):** depende de o servidor estar rodando. Com o servidor desligado, as reservas vencidas expiram na próxima inicialização (em até 20 s) ou na próxima ação de reserva ou vitrine. Testado com intervalo curto em teste automatizado. O intervalo real de 20 s não foi cronometrado.
- **RF-23 / RNF-03 (concorrência):** testado com 8 threads disputando o mesmo lote em um único processo com SQLite. Não foi testado com vários processos de servidor nem sob carga prolongada. O SQLite serializa as escritas, o que é adequado ao uso local, mas não a muitos usuários simultâneos.
- **Servidor:** usa o servidor embutido do Flask (o próprio Flask avisa que não é para produção). Adequado ao protótipo local, não a implantação real.
- **Estado "Pago":** é transitório. O lote passa por ele e chega a "Certificado" na mesma transação (DECISOES D-17), então nunca fica parado em "Pago" para inspeção visual. Aparece apenas no histórico.
- **Pagamento divergente (RF-26):** registrado com justificativa, mas não confirmável. Ver DECISOES D-18. Não há fluxo de complementação de pagamento, porque o documento não define um.
- **Validação da NF-e:** confere só os 44 dígitos. O dígito verificador da chave de acesso não é conferido (o documento não exige). O CNPJ aceita só o formato numérico.
- **Dados de demonstração:** as datas são relativas ao dia da carga. A "reserva prestes a expirar" vence cerca de 30 minutos depois de `python -m rastreio demo`. Se a avaliação for feita depois disso, rode a carga de novo em um banco novo (apague `instancia/`).
- **Fatores de emissão (RF-35):** são **ilustrativos e sem fonte técnica** (DECISOES D-30). Não devem ser usados para nenhuma conclusão real.
- **Retenção mínima de 5 anos (RN-13):** garantida por não haver exclusão, inclusive por gatilhos no banco. Não há rotina de backup nem política de arquivamento. Quem apaga o arquivo do banco (por exemplo, a pasta `instancia/`) apaga tudo, e isso está fora do alcance da aplicação.
- **Integridade da trilha (RF-38):** detecta adulteração de conteúdo e quebra de encadeamento, o que foi testado. Não detecta a remoção dos **últimos** eventos da cadeia, porque não há âncora externa do último hash.

## 3. Não implementado (fora do escopo, conforme Seção 2.3)

- Integração com SINIR, MTR oficial, Receita Federal (NF-e), bancos ou meios de pagamento.
- CERE, Crédito de Massa Futura, blockchain, aplicativo móvel e funcionamento offline.
- Valor jurídico dos comprovantes (o aviso de simulação aparece em todas as telas e no comprovante).

## 4. Itens "Poderia" ou "Deveria" implementados

Todos os requisitos "Deveria" (RF-14, RF-17, RF-29, RF-30, RF-34, RF-36, RF-38, RF-39, RF-41) e "Poderia" (RF-16, RF-31, RF-35, RF-42) foram implementados e têm testes. Nenhum foi omitido.

## 5. Problemas encontrados durante os testes (e corrigidos)

1. **"2.000" era lido como 2 kg**, e não dois mil. Detectado por `test_rascunho_editavel`. Corrigido para tratar o ponto como separador de milhar no padrão brasileiro (DECISOES D-29). O mesmo erro afetava as metas dos dados de demonstração ("5.000" virava 5 kg).
2. **Rolagem horizontal em 360 px** nas telas de detalhe do lote, lista de lotes e vitrine. Causas: campo de arquivo largo, formulários em linha e coluna de histórico com JSON longo. Detectado pelo script em Chrome headless. Corrigido no CSS. A coluna "Depois" do histórico fica oculta em telas estreitas (o conteúdo continua acessível na tela de auditoria).
3. Os demais testes que falharam na primeira execução eram **erros nos próprios testes** (expectativa de arredondamento calculada errada, SQL ambíguo e geração de CNPJ inválido no teste), não no sistema. Foram corrigidos nos testes.

## 6. Revisão de 27/11/2026 (entrega comparada com o documento)

**Corrigido nesta revisão** (detalhes em DECISOES.md):
1. Datas exibidas e digitadas em dd/mm/aaaa em todos os navegadores (D-46). Antes, o formato dependia do idioma do sistema.
2. RNF-09: a inicialização dos parâmetros e a carga de demonstração passaram a gerar eventos de auditoria (D-47).
3. RF-02: um caso respondia 404 sem auditoria. Agora responde 403 com auditoria (D-48).
4. RN-12: o Verificador deixou de ver as reservas, os valores e os comprovantes na tela do lote (D-12).
5. Regras criadas pela equipe que não estão no documento e foram removidas:
   - senha com no mínimo 8 caracteres (D-06);
   - data de pagamento não futura (D-19);
   - anexos só antes da homologação (D-32);
   - formato restrito do MTR e conversão para maiúsculas (D-05b);
   - tamanhos mínimos de razão social e nomes (D-05b).

**Continua pendente ou sob risco de interpretação:**
- **Política de senha:** sem regra de tamanho mínimo, o sistema aceita senhas fracas, como manda o documento (que não define política). Recomenda-se que a equipe de requisitos defina uma.
- **Seção 11, estado "Pago":** nenhum lote da demonstração fica parado em Pago (D-17). Se a equipe de testes considerar que "cobrir todos os estados" exige um lote parado em Pago, este item fica não atendido.
- **Pontos mantidos que divergem da letra do documento:** RF-13 (D-08), RN-02 × RN-14 (D-15) e RF-26 (D-18), resumidos em DECISOES D-49.
- Bancos criados antes desta revisão (pasta `instancia/`) ainda têm o limite antigo de 30 caracteres no MTR. Apague a pasta e rode `python -m rastreio demo` de novo.
