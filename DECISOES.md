# DECISOES.md: interpretações adotadas pela equipe de desenvolvimento

Este arquivo registra toda ambiguidade, omissão ou conflito encontrado no **Documento de Levantamento de Requisitos v1.0 (24/11/2026)**, a interpretação adotada e o motivo. A única fonte usada foi esse documento (mais a proposta do trabalho). Não houve contato com a equipe de requisitos.

Regra de precedência aplicada (Seção 1 do documento): **RN > RF > Seção 10 (telas) > exemplos**. Quando uma RN contradiz um RF, seguimos a RN e registramos o conflito (marcado como **CONFLITO**).

Formato: **ID · requisitos envolvidos**, seguido de *Situação*, *Decisão* e *Motivo*.

---

## Tecnologia

### D-01 · Seção 13, RNF-07, Seção 5.2: escolha da tecnologia
- **Situação:** a Seção 13 deixa linguagem, framework e banco em aberto. Exige aplicação web, banco relacional, dependências gratuitas e de código aberto, sem chave de API, execução local sem internet e instalação em até 5 comandos em Windows, Linux ou macOS.
- **Decisão:** **Python 3.10+**, **Flask 3** (web), **SQLite** (banco relacional embutido, arquivo único), **bcrypt** (hash de senha) e **tzdata** (fuso America/Sao_Paulo também no Windows). HTML renderizado no servidor com Jinja2, CSS e um pequeno JavaScript próprio, sem CDN. Testes com **pytest** e **pytest-cov**.
- **Motivo:** o Python tem instalador oficial para os três sistemas. Só há 3 dependências de execução, todas com pacotes prontos (wheels) para Windows, Linux e macOS, então nada precisa ser compilado. O SQLite já vem com o Python: não há servidor de banco para instalar e ele aplica `UNIQUE`, `FOREIGN KEY`, `CHECK` e gatilhos (RNF-04, RN-13). Depois de `pip install`, nada usa a internet. Instalação e execução cabem em 3 comandos (README).

### D-02 · Seção 13: estratégias deixadas à equipe
- **Agendamento da expiração de reservas:** uma thread do servidor verifica as reservas a cada 20 s. Além disso, a expiração roda antes de reservar, aceitar, recusar, listar reservas e abrir a vitrine. Isso garante RF-25 (em até 1 minuto) mesmo que a thread atrase.
- **PDF:** RF-30 aceita "PDF (ou HTML imprimível)". Adotamos **HTML imprimível** (o navegador salva como PDF) para não depender de biblioteca de PDF.
- **Hash da trilha:** SHA-256 da serialização JSON canônica (chaves ordenadas, UTF-8, sem espaços) de `usuario_id, data_hora, acao, entidade, entidade_id, antes, depois, hash_anterior`. O primeiro evento usa 64 zeros como hash anterior.
- **Estrutura em camadas (RNF-08):** `rastreio/dominio` (regras puras, sem banco), `rastreio/servicos` (casos de uso com transação, permissão e auditoria) e `rastreio/web` (rotas HTTP).
- **Unidades:** pesos guardados em **gramas** (inteiro) e dinheiro em **centavos** (inteiro), para que somas e arredondamentos sejam exatos.

## Perfis, organizações e visibilidade

### D-03 · Seção 4 × Seção 9: organização da Gestora
- **Situação:** a Seção 4 diz que só Admin e Verificador não têm organização, então a Gestora tem uma. Mas `Organizacao.tipo` na Seção 9 só prevê cooperativa, empresa e destinatário.
- **Decisão:** acrescentamos o tipo `gestora` à Organização. A Seção 9 lista atributos mínimos, então acrescentar é permitido.
- **Motivo:** cumprir a Seção 4 sem violar a Seção 9.

### D-04 · RF-03, RF-04, RF-05, Seção 4: quem cadastra organizações
- **Situação:** o documento não diz quem cadastra Cooperativas, Empresas e Destinatários. A Gestora "credencia cooperativas" e o Admin "gere usuários, catálogos e parâmetros".
- **Decisão:** **Gestora e Admin** cadastram e editam organizações. A Cooperativa nasce com status **pendente**. **Só a Gestora** altera o status (RF-03), o que é o credenciamento (Seção 5.1). Empresas e Destinatários ficam com status `ativo`, que não é usado para eles.
- **Motivo:** é a leitura mais próxima das permissões da Seção 4.

### D-05 · Seção 4: Destinatário não é perfil de usuário
- **Decisão:** o Destinatário é apenas um cadastro (RF-05), sem login, porque a tabela de perfis da Seção 4 não o inclui.

### D-06 · Seção 4: usuários
- **Decisão:** cada usuário tem um perfil e no máximo uma organização, do tipo compatível (operador → cooperativa, empresa → empresa, gestora → gestora). Admin e Verificador ficam sem organização, o que também é imposto por `CHECK` no banco. A senha só precisa ser informada (não vazia).
- **Revisão (27/11):** a versão anterior exigia senha de no mínimo 8 caracteres. O documento não define política de senha, então essa regra foi **removida** para não criar regra inexistente. A recomendação de definir uma política ficou em PENDENCIAS.md.

### D-12 · RN-12 × RF-18/RF-19: o que o Verificador vê (**CONFLITO**)
- **Situação:** RN-12 diz que cada usuário só vê dados da própria organização, com exceções que não incluem o Verificador. O Verificador não tem organização (Seção 4), então pela letra da RN ele não veria nada, o que torna RF-18 a RF-20 impossíveis.
- **Decisão:** o Verificador vê os lotes que **já saíram de Rascunho** (fila, detalhe, histórico e anexos), porque é o mínimo necessário para verificar. Rascunhos continuam invisíveis para ele.
- **Revisão (27/11):** antes, a tela do lote também mostrava ao Verificador as reservas (empresas compradoras e valores) e os comprovantes do lote. São dados comerciais de outras organizações, desnecessários para a verificação, e foram **ocultados** para ficar o mais perto possível de RN-12.

### D-25 · RN-12, RF-37: quem vê a trilha de auditoria
- **Decisão:** a tela completa de auditoria e a verificação de integridade (RF-38) ficam disponíveis só para **Gestora e Admin** (visão global, RN-12). Os demais perfis veem o **histórico do próprio lote** na tela de detalhe, quando têm permissão para ver o lote.

### D-33 · RF-22, RN-12: vitrine
- **Decisão:** a vitrine é acessível para Empresa, Operador, Gestora e Admin. Só a Empresa reserva. Ela mostra material, cooperativa, município/UF, massa homologada, preço e total. Não mostra NF-e, MTR, destinatário, peso bruto, rejeito nem observações ("dados internos").

### D-34 · RF-29: consulta pública
- **Decisão:** a consulta mostra ID, situação (válido/cancelado), material, massa, período e o hash do comprovante (para conferência). Não mostra valor, empresa nem contatos.

## Lotes

### D-07 · RN-02 × RF-11 × Seção 11: quando a unicidade de NF-e e MTR vale
- **Situação:** RN-02 diz que NF-e e MTR são únicos no sistema. RF-11 diz que a unicidade é validada **ao submeter**. A Seção 11 exige uma demonstração de "tentativa de NF-e repetida". Se o rascunho já não pudesse repetir a NF-e, a validação na submissão nunca seria acionada.
- **Decisão:** a unicidade vale entre todos os lotes que **saíram de Rascunho**, inclusive os Rejeitados. No banco, isso é um índice único parcial (`WHERE estado <> 'Rascunho'`, RNF-04). Rascunhos podem conter NF-e repetida, e a submissão é barrada com o campo e o lote indicados (RF-11).
- **Motivo:** concilia RN-02 (nenhum lote em fluxo divide NF-e ou MTR), RF-11 e a Seção 11. Como o lote rejeitado continua com sua NF-e, o clone precisa de NF-e e MTR novos, o que é coerente com RF-17 ("o clone não herda NF-e nem MTR").

### D-09 · RF-11: "indicam qual campo e qual lote conflita (só se for da mesma organização)"
- **Decisão:** o **campo** em conflito é sempre indicado. O **número do lote** conflitante só aparece se ele for da mesma cooperativa. Caso contrário, a mensagem diz "já registrado em outro lote do sistema".
- **Motivo:** é a leitura que respeita RN-12.

### D-05b · RF-09: campos obrigatórios e formatos
- **Decisão:**
  - Todos os campos do RF-09 são obrigatórios, exceto as observações (limite técnico de 2.000 caracteres).
  - Peso bruto > 0. Rejeito ≥ 0 e ≤ peso bruto, porque o rejeito é *parte* do material (Seção 2.4) e o peso líquido não pode ser negativo. Pesos em kg com até 3 casas decimais.
  - NF-e: exatamente 44 dígitos (RN-02). O dígito verificador da chave não é conferido, porque o documento não exige.
  - **MTR:** o documento não define formato, então ele só é obrigatório. Há um limite técnico de 100 caracteres e o valor é gravado como digitado (sem espaços nas pontas).
  - A data da venda não pode ser futura, no fuso America/Sao_Paulo (RF-09).
  - Rascunhos também são validados por completo ao salvar ("campos obrigatórios validados").
- **Revisão (27/11):** antes, o MTR só aceitava de 1 a 30 caracteres de um conjunto restrito (letras, números, `-`, `/` e `.`) e era convertido para maiúsculas. Isso era regra criada pela equipe e foi **removido**. Pela mesma razão, foram retirados os tamanhos mínimos inventados para a razão social (3 caracteres) e para os nomes (2 caracteres), que agora só precisam ser informados.

### D-06b · RN-04, RN-05: limites inclusivos
- **Decisão:** "não pode passar de PAR-01 %" significa que um rejeito de **exatamente** 30% é aceito. Da mesma forma, divergência de **exatamente** PAR-02 % fica dentro da tolerância.

### D-08 · RF-13 × RN-06/Seção 6.1: rejeição automática de origem importada (**CONFLITO**)
- **Situação:** RF-13 diz que, "ao submeter", o lote vai a Rejeitado. A Seção 6.1 e a RN-06 ("nenhuma outra transição é permitida") só preveem a rejeição pelo sistema na transição **Em verificação → Rejeitado**. Rascunho → Rejeitado e Submetido → Rejeitado não existem.
- **Decisão (RN prevalece):** o lote importado é submetido normalmente (Rascunho → Submetido), com aviso ao usuário de que será rejeitado. Quando o Verificador o abre (Submetido → Em verificação), o **sistema** o rejeita automaticamente, na mesma transação, com o motivo "origem importada" (Em verificação → Rejeitado, ator "sistema"). Um lote importado nunca pode ser homologado (verificado também no serviço).
- **Motivo:** respeitar a Seção 6.1 exatamente, como pedido, sem criar transições novas.

### D-38 · RF-06: material inativado depois do rascunho
- **Decisão:** material inativo não pode ser escolhido em lotes **novos**. Um rascunho criado antes da inativação mantém o material e pode ser editado e submetido.
- **Motivo:** RF-06 fala em "novos lotes" e em manter o histórico.

### D-39 · RN-01: alcance do bloqueio de cooperativa não ativa
- **Decisão:** cooperativa pendente ou suspensa não **cria** nem **submete** lotes (RN-01). Editar rascunhos e comercializar lotes já homologados não foram bloqueados.
- **Motivo:** a RN só cita criar e submeter. Bloquear mais seria criar regra nova.

### D-37 · RF-14: formato do CSV
- **Decisão:** colunas `data_venda;material;peso_bruto_kg;rejeito_kg;destinatario_cnpj;nfe;mtr;origem;observacoes`, em UTF-8 (com ou sem BOM), com separador `;` ou `,` detectado pelo cabeçalho. O material é identificado pelo nome do catálogo e o destinatário pelo CNPJ. Cada linha passa pelas mesmas validações do formulário. Linhas em branco são ignoradas e a numeração das linhas conta o cabeçalho como linha 1.

### D-32 · RF-16: anexos
- **Decisão:** são aceitos PDF, PNG ou JPG de até PAR-08 MB, conferindo a extensão **e** a assinatura binária do arquivo (RF-16: "arquivo inválido é recusado"). Somente a Cooperativa dona do lote anexa, em qualquer estado. Os arquivos ficam em `instancia/anexos`.
- **Revisão (27/11):** a versão anterior só permitia anexar antes da homologação. O documento não traz essa restrição (RN-11 protege os campos do lote, não as cópias anexadas), então ela foi **removida**.

### D-45 · RF-15: busca
- **Decisão:** a busca textual procura pelo número do lote, pela NF-e, pelo MTR ou pelas observações. Os filtros são estado, material, destinatário, período da data da venda e, para Gestora e Admin, cooperativa.

## Verificação

### D-10 · RN-05: qual peso é comparado
- **Situação:** "peso confirmado" × "declarado" não diz se é bruto ou líquido.
- **Decisão:** o Verificador informa o **peso líquido confirmado**, comparado com o **peso líquido declarado**.
- **Motivo:** o comprovante cobre o "peso líquido homologado" (RN-10).

### D-11 · RN-05: peso homologado dentro da tolerância
- **Situação:** a RN só define o que fazer **acima** da tolerância.
- **Decisão:**
  - **Dentro** da tolerância, homologa-se o peso líquido **declarado**, e o peso confirmado fica registrado.
  - **Acima** da tolerância, o lote só pode ser rejeitado ou homologado com o **menor** dos dois pesos e uma justificativa não vazia (nenhum tamanho mínimo foi definido).
  - O peso homologado fica em uma coluna própria (`peso_homologado_g`), e `peso_liquido_g` continua igual a bruto − rejeito.
- **Motivo:** não criar regra para o caso sem divergência relevante.

### D-13 · RF-19/RF-20: quem decide
- **Decisão:** só o Verificador que abriu o lote pode homologá-lo ou rejeitá-lo. Outro Verificador vê "em análise por X" e não decide.
- **Motivo:** dá sentido ao registro de "quem abriu" do RF-19.

## Comercialização e comprovante

### D-14 · RN-08 × RN-10: base do valor total
- **Decisão:** valor total = **peso líquido homologado** × preço por kg, arredondado a 2 casas (meio para cima).
- **Motivo:** o comprovante cobre o peso homologado (RN-10). Cobrar pelo declarado seria incoerente quando a homologação usou o menor peso.

### D-16 · RN-09, RF-23 a RF-26: ciclo da reserva
- **Decisão:**
  - A reserva tem estados internos: pendente → aceita → concluída, ou recusada/expirada. O lote fica **Reservado** durante todo o ciclo, porque a Seção 6.1 não tem estado "Aceito".
  - O pagamento só pode ser informado depois do aceite (ordem da Seção 5.1).
  - **A reserva aceita não expira:** RN-09 fala em expirar "sem aceite da Cooperativa".
  - A Cooperativa pode recusar a reserva enquanto ela está pendente ou aceita e sem pagamento confirmado. A Seção 6.1 permite Reservado → Publicado por "Cooperativa recusa", sem restringir o momento. Isso evita que um lote aceito fique preso se a empresa nunca pagar.
  - Só pode haver uma reserva ativa por lote (índice único parcial no banco).

### D-17 · Seção 6.1: estado Pago é transitório
- **Decisão:** ao confirmar o pagamento, o lote passa **Reservado → Pago** e, na mesma transação, o sistema emite o comprovante e o leva a **Pago → Certificado** ("Sistema, automaticamente"). As duas transições ficam na trilha de auditoria.
- **Consequência:** nenhum lote fica parado em "Pago". Nos dados de demonstração (Seção 11: "todos os estados"), o estado Pago aparece no histórico de auditoria dos lotes certificados.
- **Motivo:** RNF-03 (emissão transacional) e "automaticamente".

### D-18 · RF-26: pagamento com valor diferente do total
- **Situação:** "valor diferente do total exige justificativa e não gera comprovante". Mas, pela Seção 6.1, a confirmação leva a Pago, e Pago só tem saída para Certificado (automática). Confirmar um pagamento divergente deixaria o lote preso em Pago para sempre.
- **Decisão:** a Empresa pode informar um valor diferente **desde que justifique**. Esse pagamento fica registrado, mas **não pode ser confirmado** como pagamento do lote, porque não gera comprovante. A Cooperativa vê o aviso e pode pedir que a Empresa informe o valor correto (que substitui o anterior) ou recusar a reserva.
- **Motivo:** cumprir RF-26 sem criar estados nem transições fora da Seção 6.1.

### D-19 · RF-26: data do pagamento
- **Decisão:** a data do pagamento é obrigatória e precisa ser uma data válida (RF-26: "Empresa registra data e valor").
- **Revisão (27/11):** a versão anterior proibia data futura. Isso não está no documento e foi **removido**.

### D-15 · RN-02 × RN-14: comprovante após cancelamento (**CONFLITO**)
- **Situação:** RN-02 diz que "um lote só pode estar em um comprovante". RN-14 diz que o cancelamento devolve o lote a Homologado e "o torna novamente publicável", o que permite uma nova venda e um novo comprovante para o mesmo lote.
- **Decisão:** um lote só pode ter **um comprovante válido** por vez. O cancelado é mantido (RN-13), sai das somas e aparece como "cancelado" na consulta pública. No banco, isso é um índice único parcial `WHERE status = 'valido'`. A tentativa de emitir um segundo comprovante válido falha e gera evento de auditoria (RF-28).
- **Motivo:** é a única leitura em que as duas RN valem ao mesmo tempo. A dupla contagem (mesma massa contada duas vezes) continua impedida.

### D-40 · Seção 6.1: despublicar
- **Decisão:** "Um lote Publicado pode ser despublicado pela Cooperativa e voltar a Homologado" foi implementado como a transição Publicado → Homologado (ator cooperativa).

### D-20 · RF-08, RF-32: metas
- **Decisão:** a Empresa define e edita as **próprias** metas (Seção 4: "Definir metas"). Gestora e Admin veem todas. O painel da Empresa também mostra massa certificada de materiais sem meta, sem percentual.

### D-35 · RF-39: notificações
- **Decisão:** são notificadas as mudanças de estado relevantes:
  - para a Cooperativa: lote homologado ou rejeitado, reserva recebida ou expirada, pagamento informado, comprovante emitido ou cancelado e status da cooperativa;
  - para a Empresa: reserva aceita, recusada ou expirada, comprovante emitido ou cancelado.

  Cada notificação vai para os usuários ativos da organização.

## Painéis e relatórios

### D-21 · RF-33: painel da Cooperativa
- **Decisão:**
  - "Massa por estado" usa o peso homologado quando existe e, antes disso, o líquido declarado.
  - "Valores a receber" é a soma das reservas pendentes ou aceitas.
  - "Recebidos por mês" agrupa os pagamentos confirmados pelo mês da confirmação, no fuso de São Paulo.

### D-22 · RF-34: painel da Gestora
- **Decisão:** os totais por município, material, cooperativa e empresa somam os **comprovantes válidos**. O filtro de período usa a **data da venda** (coerente com RN-07). O tempo médio de verificação vai da submissão até a decisão (homologação ou rejeição, inclusive a automática). Admin também vê esse painel (visão global, RN-12).

### D-23 · RF-36: CSV
- **Decisão:** UTF-8 **com BOM**, para que planilhas reconheçam os acentos. O separador é escolhido no momento da exportação: `;` (padrão), `,` ou tabulação. Os números saem no padrão brasileiro (RNF-12). Há três relatórios: lotes, comprovantes e totais do painel da Gestora, cada um filtrado pela visibilidade do perfil (RN-12).

### D-30 · RF-35, PAR-09: fatores de emissão
- **Situação:** PAR-09 pede fatores "com fonte citada ou marcados como ilustrativos". A equipe de desenvolvimento foi instruída a não usar nenhuma informação sobre o tema fora do documento.
- **Decisão:** os fatores são **ilustrativos**, inventados pela equipe e **sem base técnica**: Papel 1,00, PET 1,50, PEAD 1,40, PP 1,30, Filme 1,20, Vidro 0,30, Alumínio 9,00 e Aço 1,50 kg CO2e/kg. A tela exibe que é uma estimativa ilustrativa e que essa é a "fonte". O Admin pode alterá-los (RF-40).

## Segurança, auditoria e parâmetros

### D-24 · RNF-10, RF-42 × RN-13: dados pessoais na trilha
- **Situação:** a anonimização deve substituir nome e e-mail, mas a auditoria é preservada e nunca editada. Se a trilha guardasse o e-mail, ele sobreviveria à anonimização.
- **Decisão:** eventos sobre usuários guardam "(dado pessoal omitido)" no lugar de nome, e-mail e hash de senha. Os eventos referenciam o usuário pelo `id`. A anonimização também desativa o usuário e não pode atingir o último Admin ativo.

### D-26 · RF-01, RNF-02: login e sessão
- **Decisão:**
  - A mensagem é a mesma para senha errada, e-mail inexistente, usuário desativado e conta bloqueada, para não revelar quais contas existem.
  - Só falhas em contas existentes contam para o bloqueio. "Falhas seguidas" zeram após um login correto ou ao fim do bloqueio.
  - A sessão expira após PAR-06 minutos sem requisições.
  - A chave de sessão é gerada na primeira execução e fica em `instancia/chave_secreta.txt`, fora do git ("nenhum segredo no código-fonte").
  - CSRF: um token por sessão é exigido em todo POST. XSS: escape automático do Jinja2 e Content-Security-Policy sem scripts inline. Injeção: só consultas parametrizadas.

### D-31 · RF-40: faixas válidas dos parâmetros
- **Situação:** "valida faixa", mas as faixas não foram definidas.
- **Decisão:**

| Parâmetro | Faixa válida |
|---|---|
| PAR-01 | 0 a 100 % |
| PAR-02 | 0 a 100 % |
| PAR-03 | 1 a 720 horas |
| PAR-04 | 1 a 20 tentativas |
| PAR-05 | 1 a 1440 minutos |
| PAR-06 | 1 a 1440 minutos |
| PAR-07 | 5 a 200 itens |
| PAR-08 | 1 a 50 MB |
| PAR-09 | cada fator entre 0 e 100 |

  A "confirmação" é uma caixa de seleção obrigatória no formulário.

### D-29 · RNF-12: digitação de números
- **Decisão:** a vírgula é o separador decimal e o ponto é o separador de milhar ("2.000" = dois mil; "1.250,5" = mil duzentos e cinquenta e meio). Por tolerância, um ponto que não forma grupos de milhar ("2.5") é lido como decimal.
- **Motivo:** um teste automatizado revelou que "2.000" era lido como 2 kg. Corrigido.

### D-36 · Seção 11, RF-43: dados de demonstração
- **Decisão:**
  - A carga usa os próprios serviços do sistema (com o relógio deslocado para o passado), então estados, comprovantes e auditoria seguem as mesmas regras da interface.
  - Todas as datas ficam no ano corrente, até 60 dias antes de hoje. Em janeiro, várias datas coincidem com 1º de janeiro.
  - Um marcador no banco impede duplicação ao rodar a carga de novo.
  - A senha de demonstração (`Demo@2026`, fictícia) está no código da carga e no README. Ela não é um segredo do sistema, porque serve para o avaliador entrar.
  - A "reserva prestes a expirar" é criada para vencer cerca de 30 minutos depois da carga. Se a carga for feita muito antes da avaliação, essa reserva já terá expirado (comportamento correto do RF-25).

### D-41 · RNF-07: servidor
- **Decisão:** usamos o servidor embutido do Flask, que basta para o uso local do protótipo, escutando apenas em 127.0.0.1.

### D-42 · Seção 10: API interna
- **Decisão:** não foi criada API interna (JSON). Todas as telas são páginas HTML com formulários, então não há API a documentar.

## Revisão de 27/11/2026: entrega comparada item por item com o documento

### D-46 · Seção 5.2, RNF-12: campos de data
- **Situação encontrada:** os campos de data usavam `<input type="date">`, que o navegador mostra no formato do **idioma do sistema operacional** (em um computador em inglês, mm/dd/aaaa). A Seção 5.2 exige datas em dd/mm/aaaa.
- **Correção:** todos os campos de data viraram campos de texto em **dd/mm/aaaa** (com indicação do formato), em todos os navegadores. O servidor continua aceitando também AAAA-MM-DD.

### D-47 · RNF-09: alterações sem evento de auditoria
- **Situação encontrada:** três alterações de dados não geravam evento: a gravação dos valores padrão dos parâmetros na criação do banco, o aceite do termo dos usuários de demonstração e os materiais aceitos pelos destinatários na carga de demonstração.
- **Correção:** as três agora geram evento na trilha (ator "sistema"). Assim, a regra "toda ação que muda dados gera evento" vale também para a inicialização e para a carga.

### D-48 · RF-02: resposta 404 no lugar de 403
- **Situação encontrada:** quando a Gestora tentava editar a própria organização (recurso reservado ao Admin), a resposta era 404 e não havia evento de auditoria.
- **Correção:** a resposta agora é **403** com mensagem em pt-BR e evento de auditoria, como manda RF-02.

### D-49 · Decisões mantidas que divergem da letra do documento (para atenção da equipe de testes)
Estes pontos foram revistos e mantidos, porque a alternativa literal violaria outra regra:
- **D-08 (RF-13):** o lote importado é rejeitado ao ser aberto pelo Verificador, e não no instante da submissão. A rejeição imediata exigiria uma transição que a Seção 6.1 não tem.
- **D-15 (RN-02):** depois do cancelamento (RN-14), o mesmo lote pode ter um novo comprovante, mas só um válido por vez.
- **D-17 (Seção 11):** nenhum lote fica parado em "Pago", porque Pago → Certificado é automático. O estado aparece só no histórico.
- **D-18 (RF-26):** a Cooperativa não consegue confirmar um pagamento de valor diferente do total. Confirmar levaria o lote a Pago sem poder gerar comprovante, deixando-o preso para sempre.
