-- Baby Dog Audit — esquema SQLite local.
-- Nenhuma credencial de sistemas externos é armazenada.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS importacoes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_em       TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    arquivo         TEXT    NOT NULL,
    hash_sha256     TEXT    NOT NULL,
    origem          TEXT    NOT NULL CHECK (origem IN ('SIMPLESVET', 'PETLOVE')),
    perfil          TEXT    NOT NULL,
    tipo_auditoria  TEXT    NOT NULL CHECK (tipo_auditoria IN ('OPERACIONAL', 'FINANCEIRA')),
    tipo_arquivo    TEXT    NOT NULL,
    separador       TEXT,
    encoding        TEXT,
    aba             TEXT,
    linha_cabecalho INTEGER NOT NULL DEFAULT 0,
    mapeamento_json TEXT    NOT NULL,
    colunas_json    TEXT    NOT NULL,
    total_linhas    INTEGER NOT NULL,
    linhas_validas  INTEGER NOT NULL,
    ficticio        INTEGER NOT NULL DEFAULT 0
);

-- Linha original exatamente como estava no arquivo (rastreabilidade).
CREATE TABLE IF NOT EXISTS registros_brutos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    importacao_id INTEGER NOT NULL REFERENCES importacoes(id) ON DELETE CASCADE,
    linha         INTEGER NOT NULL,
    dados_json    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_brutos_importacao ON registros_brutos(importacao_id);

CREATE TABLE IF NOT EXISTS registros_normalizados (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    importacao_id     INTEGER NOT NULL REFERENCES importacoes(id) ON DELETE CASCADE,
    bruto_id          INTEGER NOT NULL REFERENCES registros_brutos(id) ON DELETE CASCADE,
    linha             INTEGER NOT NULL,
    paciente          TEXT,
    tutor             TEXT,
    data              TEXT,
    veterinario       TEXT,
    procedimento      TEXT,
    valor             REAL,
    status            TEXT,
    status_original   TEXT,
    natureza_valor    TEXT,
    id_externo        TEXT,
    paciente_norm     TEXT,
    tutor_norm        TEXT,
    veterinario_norm  TEXT,
    procedimento_norm TEXT,
    valido            INTEGER NOT NULL,
    problemas         TEXT
);
CREATE INDEX IF NOT EXISTS ix_norm_importacao ON registros_normalizados(importacao_id);

CREATE TABLE IF NOT EXISTS auditorias (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_em               TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    tipo                    TEXT    NOT NULL CHECK (tipo IN ('OPERACIONAL', 'FINANCEIRA')),
    importacao_simplesvet_id INTEGER NOT NULL REFERENCES importacoes(id),
    importacao_petlove_id    INTEGER NOT NULL REFERENCES importacoes(id),
    regras_json             TEXT    NOT NULL,  -- cópia das regras usadas (reprodutibilidade)
    resumo_json             TEXT    NOT NULL,
    ficticio                INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ocorrencias (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    auditoria_id            INTEGER NOT NULL REFERENCES auditorias(id) ON DELETE CASCADE,
    tipo                    TEXT    NOT NULL,
    nivel                   TEXT,
    score                   REAL,
    gravidade               TEXT    NOT NULL,
    requer_revisao          INTEGER NOT NULL,
    registro_sv_id          INTEGER REFERENCES registros_normalizados(id),
    registro_pl_id          INTEGER REFERENCES registros_normalizados(id),
    registro_relacionado_id INTEGER REFERENCES registros_normalizados(id),
    paciente                TEXT,
    tutor                   TEXT,
    data                    TEXT,
    veterinario             TEXT,
    procedimento            TEXT,
    paciente_petlove        TEXT,
    tutor_petlove           TEXT,
    procedimento_petlove    TEXT,
    valor_simplesvet        REAL,
    valor_petlove           REAL,
    diferenca               REAL,
    status_simplesvet       TEXT,
    status_petlove          TEXT,
    natureza_valor          TEXT,
    detalhe                 TEXT,
    componentes_json        TEXT
);
CREATE INDEX IF NOT EXISTS ix_ocorrencias_auditoria ON ocorrencias(auditoria_id);

-- Decisões de revisão humana: somente inclusão (histórico completo).
CREATE TABLE IF NOT EXISTS revisoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ocorrencia_id INTEGER NOT NULL REFERENCES ocorrencias(id) ON DELETE CASCADE,
    decisao       TEXT    NOT NULL CHECK (decisao IN (
                      'PENDENTE', 'ERRO_CONFIRMADO', 'DIVERGENCIA_JUSTIFICADA',
                      'CORRESPONDENCIA_ENCONTRADA', 'NECESSITA_INVESTIGACAO')),
    comentario    TEXT,
    criado_em     TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS ix_revisoes_ocorrencia ON revisoes(ocorrencia_id);

CREATE TRIGGER IF NOT EXISTS revisoes_sem_update
BEFORE UPDATE ON revisoes
BEGIN
    SELECT RAISE(ABORT, 'Revisões não podem ser alteradas; registre uma nova decisão.');
END;

CREATE TABLE IF NOT EXISTS equivalencias_procedimentos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    termo_a   TEXT NOT NULL,
    termo_b   TEXT NOT NULL,
    criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (termo_a, termo_b)
);

CREATE TABLE IF NOT EXISTS configuracoes (
    chave         TEXT PRIMARY KEY,
    valor_json    TEXT NOT NULL,
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Último mapeamento de colunas confirmado para cada perfil (reaproveitado na próxima importação).
CREATE TABLE IF NOT EXISTS mapeamentos_salvos (
    perfil          TEXT PRIMARY KEY,
    mapeamento_json TEXT NOT NULL,
    atualizado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
