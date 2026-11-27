-- Esquema do banco de dados do Rastreio Reciclável (SQLite).
-- Pesos em gramas (inteiro) e valores em centavos (inteiro) para evitar erros de arredondamento.
-- Datas e horas em ISO 8601 (UTC); datas de venda em AAAA-MM-DD.
-- RNF-04: unicidade e chaves estrangeiras aplicadas no banco.
-- RN-13: gatilhos impedem a exclusão de lotes, comprovantes e eventos de auditoria.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS organizacao (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo          TEXT NOT NULL CHECK (tipo IN ('cooperativa', 'empresa', 'destinatario', 'gestora')),
    razao_social  TEXT NOT NULL,
    cnpj          TEXT NOT NULL UNIQUE CHECK (length(cnpj) = 14 AND cnpj NOT GLOB '*[^0-9]*'),
    municipio     TEXT,
    uf            TEXT CHECK (uf IS NULL OR length(uf) = 2),
    email         TEXT,
    setor         TEXT,
    status        TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('pendente', 'ativo', 'suspenso')),
    criada_em     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS material (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    nome   TEXT NOT NULL UNIQUE,
    grupo  TEXT NOT NULL,
    ativo  INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1))
);

CREATE TABLE IF NOT EXISTS destinatario_material (
    destinatario_id  INTEGER NOT NULL REFERENCES organizacao(id),
    material_id      INTEGER NOT NULL REFERENCES material(id),
    PRIMARY KEY (destinatario_id, material_id)
);

CREATE TABLE IF NOT EXISTS usuario (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    nome             TEXT NOT NULL,
    email            TEXT NOT NULL UNIQUE,
    senha_hash       TEXT NOT NULL,
    perfil           TEXT NOT NULL CHECK (perfil IN ('admin', 'gestora', 'verificador', 'operador', 'empresa')),
    organizacao_id   INTEGER REFERENCES organizacao(id),
    ativo            INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    falhas_login     INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate    TEXT,
    aceite_termo_em  TEXT,
    anonimizado      INTEGER NOT NULL DEFAULT 0,
    criado_em        TEXT NOT NULL,
    -- Admin e Verificador não têm organização; os demais perfis têm exatamente uma.
    CHECK ((perfil IN ('admin', 'verificador') AND organizacao_id IS NULL)
        OR (perfil NOT IN ('admin', 'verificador') AND organizacao_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS lote (
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    cooperativa_id             INTEGER NOT NULL REFERENCES organizacao(id),
    material_id                INTEGER NOT NULL REFERENCES material(id),
    destinatario_id            INTEGER NOT NULL REFERENCES organizacao(id),
    data_venda                 TEXT NOT NULL,
    peso_bruto_g               INTEGER NOT NULL CHECK (peso_bruto_g > 0),
    rejeito_g                  INTEGER NOT NULL CHECK (rejeito_g >= 0 AND rejeito_g <= peso_bruto_g),
    peso_liquido_g             INTEGER NOT NULL CHECK (peso_liquido_g = peso_bruto_g - rejeito_g),
    peso_confirmado_g          INTEGER,
    peso_homologado_g          INTEGER,
    justificativa_divergencia  TEXT,
    nfe                        TEXT NOT NULL CHECK (length(nfe) = 44 AND nfe NOT GLOB '*[^0-9]*'),
    mtr                        TEXT NOT NULL CHECK (length(mtr) BETWEEN 1 AND 100),
    origem                     TEXT NOT NULL CHECK (origem IN ('nacional', 'importada')),
    estado                     TEXT NOT NULL DEFAULT 'Rascunho' CHECK (estado IN (
                                   'Rascunho', 'Submetido', 'Em verificação', 'Homologado', 'Rejeitado',
                                   'Publicado', 'Reservado', 'Pago', 'Certificado')),
    preco_kg_centavos          INTEGER CHECK (preco_kg_centavos IS NULL OR preco_kg_centavos > 0),
    verificador_id             INTEGER REFERENCES usuario(id),
    motivo_rejeicao            TEXT,
    lote_origem_id             INTEGER REFERENCES lote(id),
    observacoes                TEXT,
    criado_em                  TEXT NOT NULL,
    submetido_em               TEXT,
    verificacao_iniciada_em    TEXT,
    decidido_em                TEXT,
    atualizado_em              TEXT NOT NULL
);

-- RN-02: NF-e e MTR únicos entre os lotes que já saíram de Rascunho (ver DECISOES.md, D-07).
CREATE UNIQUE INDEX IF NOT EXISTS ux_lote_nfe ON lote(nfe) WHERE estado <> 'Rascunho';
CREATE UNIQUE INDEX IF NOT EXISTS ux_lote_mtr ON lote(mtr) WHERE estado <> 'Rascunho';
CREATE INDEX IF NOT EXISTS ix_lote_coop_estado ON lote(cooperativa_id, estado);
CREATE INDEX IF NOT EXISTS ix_lote_estado ON lote(estado);
CREATE INDEX IF NOT EXISTS ix_lote_material ON lote(material_id);
CREATE INDEX IF NOT EXISTS ix_lote_data ON lote(data_venda);

CREATE TABLE IF NOT EXISTS anexo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id       INTEGER NOT NULL REFERENCES lote(id),
    tipo          TEXT NOT NULL CHECK (tipo IN ('nfe', 'mtr')),
    nome_arquivo  TEXT NOT NULL,
    mime          TEXT NOT NULL,
    arquivo       TEXT NOT NULL,
    tamanho       INTEGER NOT NULL,
    criado_em     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reserva (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id                   INTEGER NOT NULL REFERENCES lote(id),
    empresa_id                INTEGER NOT NULL REFERENCES organizacao(id),
    criada_em                 TEXT NOT NULL,
    expira_em                 TEXT NOT NULL,
    estado                    TEXT NOT NULL CHECK (estado IN ('pendente', 'aceita', 'recusada', 'expirada', 'concluida')),
    aceita_em                 TEXT,
    valor_total_centavos      INTEGER NOT NULL CHECK (valor_total_centavos > 0),
    pagamento_valor_centavos  INTEGER,
    pagamento_data            TEXT,
    pagamento_justificativa   TEXT,
    pagamento_informado_em    TEXT,
    pagamento_confirmado_em   TEXT,
    encerrada_em              TEXT
);
-- RN-09 / RF-23: no máximo uma reserva ativa por lote.
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa ON reserva(lote_id) WHERE estado IN ('pendente', 'aceita');
CREATE INDEX IF NOT EXISTS ix_reserva_empresa ON reserva(empresa_id);

CREATE TABLE IF NOT EXISTS comprovante (
    id                   TEXT PRIMARY KEY,
    lote_id              INTEGER NOT NULL REFERENCES lote(id),
    empresa_id           INTEGER NOT NULL REFERENCES organizacao(id),
    reserva_id           INTEGER NOT NULL REFERENCES reserva(id),
    material_id          INTEGER NOT NULL REFERENCES material(id),
    periodo              INTEGER NOT NULL,
    massa_liquida_g      INTEGER NOT NULL CHECK (massa_liquida_g > 0),
    valor_centavos       INTEGER NOT NULL,
    hash                 TEXT NOT NULL,
    emitido_em           TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'valido' CHECK (status IN ('valido', 'cancelado')),
    motivo_cancelamento  TEXT,
    cancelado_em         TEXT
);
-- RN-02 / RF-28: um lote só pode estar em um comprovante válido (ver DECISOES.md, D-15).
CREATE UNIQUE INDEX IF NOT EXISTS ux_comprovante_lote_valido ON comprovante(lote_id) WHERE status = 'valido';
CREATE INDEX IF NOT EXISTS ix_comprovante_empresa ON comprovante(empresa_id, periodo);

CREATE TABLE IF NOT EXISTS meta (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    empresa_id   INTEGER NOT NULL REFERENCES organizacao(id),
    material_id  INTEGER NOT NULL REFERENCES material(id),
    ano          INTEGER NOT NULL CHECK (ano BETWEEN 2000 AND 2100),
    massa_alvo_g INTEGER NOT NULL CHECK (massa_alvo_g > 0),
    UNIQUE (empresa_id, material_id, ano)
);

CREATE TABLE IF NOT EXISTS evento_auditoria (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id     INTEGER REFERENCES usuario(id),
    data_hora      TEXT NOT NULL,
    acao           TEXT NOT NULL,
    entidade       TEXT NOT NULL,
    entidade_id    TEXT,
    antes          TEXT,
    depois         TEXT,
    hash_anterior  TEXT NOT NULL,
    hash           TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_auditoria_entidade ON evento_auditoria(entidade, entidade_id);

CREATE TABLE IF NOT EXISTS parametro (
    chave          TEXT PRIMARY KEY,
    valor          TEXT NOT NULL,
    atualizado_em  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notificacao (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id  INTEGER NOT NULL REFERENCES usuario(id),
    mensagem    TEXT NOT NULL,
    lida        INTEGER NOT NULL DEFAULT 0 CHECK (lida IN (0, 1)),
    criada_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_notificacao_usuario ON notificacao(usuario_id, lida);

-- RF-37: trilha somente de inclusão.
CREATE TRIGGER IF NOT EXISTS tg_auditoria_sem_update BEFORE UPDATE ON evento_auditoria
BEGIN SELECT RAISE(ABORT, 'Eventos de auditoria não podem ser alterados.'); END;
CREATE TRIGGER IF NOT EXISTS tg_auditoria_sem_delete BEFORE DELETE ON evento_auditoria
BEGIN SELECT RAISE(ABORT, 'Eventos de auditoria não podem ser excluídos.'); END;
-- RN-13: lotes e comprovantes nunca são apagados.
CREATE TRIGGER IF NOT EXISTS tg_lote_sem_delete BEFORE DELETE ON lote
BEGIN SELECT RAISE(ABORT, 'Lotes não podem ser excluídos.'); END;
CREATE TRIGGER IF NOT EXISTS tg_comprovante_sem_delete BEFORE DELETE ON comprovante
BEGIN SELECT RAISE(ABORT, 'Comprovantes não podem ser excluídos.'); END;
-- RN-11: a partir de Homologado, material, peso, destinatário, NF-e e MTR são imutáveis.
CREATE TRIGGER IF NOT EXISTS tg_lote_imutavel BEFORE UPDATE ON lote
WHEN OLD.estado IN ('Homologado', 'Publicado', 'Reservado', 'Pago', 'Certificado')
 AND (NEW.material_id IS NOT OLD.material_id OR NEW.peso_bruto_g IS NOT OLD.peso_bruto_g
      OR NEW.rejeito_g IS NOT OLD.rejeito_g OR NEW.peso_liquido_g IS NOT OLD.peso_liquido_g
      OR NEW.peso_homologado_g IS NOT OLD.peso_homologado_g
      OR NEW.destinatario_id IS NOT OLD.destinatario_id OR NEW.nfe IS NOT OLD.nfe OR NEW.mtr IS NOT OLD.mtr)
BEGIN SELECT RAISE(ABORT, 'Dados de lote homologado são imutáveis.'); END;
