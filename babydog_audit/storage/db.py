"""Acesso ao SQLite local."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from babydog_audit.domain.enums import AuditType, DivergenceType, ReviewDecision, Source
from babydog_audit.engine.auditor import AuditResult
from babydog_audit.engine.rules import AuditRules
from babydog_audit.importers.mapping import NORMALIZED_COLUMNS, ColumnMapping
from babydog_audit.importers.profiles import PROFILES, ProfileKey
from babydog_audit.importers.readers import RawTable
from babydog_audit.normalization.missing import is_null

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "babydog_audit.db"


def default_db_path() -> Path:
    """Caminho do banco local. Pode ser alterado pela variável BABYDOG_DB_PATH."""
    return Path(os.environ.get("BABYDOG_DB_PATH") or DEFAULT_DB_PATH)


_SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
_RULES_KEY = "regras_auditoria"

# Colunas acrescentadas depois da primeira versão: (tabela, coluna, definição).
# Bancos antigos são atualizados no lugar; só há inclusão, nenhum dado é alterado.
_NEW_COLUMNS = [
    ("importacoes", "lote_id", "INTEGER REFERENCES lotes(id)"),
    ("registros_brutos", "arquivo", "TEXT"),
    ("registros_brutos", "pagina", "INTEGER"),
    ("registros_normalizados", "coparticipacao", "REAL"),
    ("auditorias", "lote_id", "INTEGER REFERENCES lotes(id)"),
]


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "item"):  # numpy
        return value.item()
    return str(value)


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=_json_default)


def _clean(value: Any) -> Any:
    """Converte tipos pandas/numpy/Decimal/date para tipos aceitos pelo SQLite."""
    if is_null(value) or value is pd.NaT:
        return None
    if isinstance(value, (datetime, date)):
        return (
            value.isoformat()[:10] if isinstance(value, date) and not isinstance(value, datetime) else value.isoformat()
        )
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "item"):
        return value.item()
    return value


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, column, definition in _NEW_COLUMNS:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _insert_records(
    conn: sqlite3.Connection,
    import_id: int,
    raw_rows: list[dict[str, Any]],
    normalized: pd.DataFrame,
    *,
    files: list[str] | None = None,
    pages: list[int] | None = None,
) -> None:
    """Grava cada linha original e o registro normalizado correspondente."""
    nothing = [None] * len(raw_rows)
    sql = (
        f"INSERT INTO registros_normalizados (importacao_id, bruto_id, {', '.join(NORMALIZED_COLUMNS)}) "
        f"VALUES (?, ?, {', '.join('?' for _ in NORMALIZED_COLUMNS)})"
    )
    for raw_row, norm, file, page in zip(
        raw_rows, normalized.to_dict(orient="records"), files or nothing, pages or nothing, strict=True
    ):
        cur = conn.execute(
            "INSERT INTO registros_brutos (importacao_id, linha, dados_json, arquivo, pagina) VALUES (?,?,?,?,?)",
            (import_id, int(norm["linha"]), to_json({k: _clean(v) for k, v in raw_row.items()}), file, _clean(page)),
        )
        conn.execute(sql, (import_id, int(cur.lastrowid), *[_clean(norm.get(c)) for c in NORMALIZED_COLUMNS]))


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        self._local = threading.local()  # conexão da transação em andamento nesta thread
        with self.connect() as conn:
            conn.executescript(_SCHEMA)
            _add_missing_columns(conn)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Agrupa várias operações: ou tudo é gravado, ou nada."""
        with self.connect() as conn:
            self._local.conn = conn
            try:
                yield conn
            finally:
                self._local.conn = None

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        current = getattr(self._local, "conn", None)
        if current is not None:  # dentro de transaction(): quem abriu é que confirma
            yield current
            return
        if str(self.path) == ":memory:":
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._memory_conn.row_factory = sqlite3.Row
                self._memory_conn.execute("PRAGMA foreign_keys = ON")
            conn = self._memory_conn
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            return

        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _query_df(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        with self.connect() as conn:
            return pd.read_sql_query(sql, conn, params=params)

    # ------------------------------------------------------------------ imports

    def save_import(
        self,
        raw: RawTable,
        profile_key: ProfileKey,
        mapping: ColumnMapping,
        normalized: pd.DataFrame,
        *,
        ficticio: bool = False,
    ) -> int:
        profile = PROFILES[ProfileKey(profile_key)]
        if len(normalized) != len(raw.df):
            raise ValueError("Registros normalizados e brutos com tamanhos diferentes.")
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO importacoes (arquivo, hash_sha256, origem, perfil, tipo_auditoria, tipo_arquivo,
                       separador, encoding, aba, linha_cabecalho, mapeamento_json, colunas_json,
                       total_linhas, linhas_validas, ficticio)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    raw.filename,
                    raw.sha256,
                    profile.source.value,
                    profile.key.value,
                    profile.audit_type.value,
                    raw.file_type,
                    raw.separator,
                    raw.encoding,
                    raw.sheet,
                    raw.header_row,
                    to_json(mapping.to_dict()),
                    to_json(raw.columns),
                    len(raw.df),
                    int(normalized["valido"].sum()),
                    int(ficticio),
                ),
            )
            import_id = int(cur.lastrowid)
            pages = raw.pdf.row_pages if raw.pdf and len(raw.pdf.row_pages) == len(raw.df) else None
            _insert_records(conn, import_id, raw.df.to_dict(orient="records"), normalized, pages=pages)
            conn.execute(
                """INSERT INTO mapeamentos_salvos (perfil, mapeamento_json, atualizado_em)
                   VALUES (?, ?, datetime('now','localtime'))
                   ON CONFLICT(perfil) DO UPDATE SET mapeamento_json=excluded.mapeamento_json,
                                                     atualizado_em=excluded.atualizado_em""",
                (profile.key.value, to_json(mapping.to_dict())),
            )
        return import_id

    def save_batch_import(
        self,
        batch_id: int,
        profile_key: ProfileKey,
        *,
        filename: str,
        sha256: str,
        columns: list[str],
        layouts: list[dict[str, Any]],
        raw_rows: list[dict[str, Any]],
        records: pd.DataFrame,
        ficticio: bool = False,
    ) -> int:
        """Grava como UMA importação os registros de vários PDFs do mesmo sistema e tipo.

        ``records`` tem as colunas normalizadas mais ``arquivo`` e ``pagina`` de cada registro.
        """
        profile = PROFILES[ProfileKey(profile_key)]
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO importacoes (arquivo, hash_sha256, origem, perfil, tipo_auditoria, tipo_arquivo,
                       mapeamento_json, colunas_json, total_linhas, linhas_validas, ficticio, lote_id)
                   VALUES (?,?,?,?,?,'pdf',?,?,?,?,?,?)""",
                (
                    filename,
                    sha256,
                    profile.source.value,
                    profile.key.value,
                    profile.audit_type.value,
                    to_json({"layouts": layouts}),
                    to_json(columns),
                    len(records),
                    int(records["valido"].sum()),
                    int(ficticio),
                    batch_id,
                ),
            )
            import_id = int(cur.lastrowid)
            _insert_records(
                conn, import_id, raw_rows, records, files=records["arquivo"].tolist(), pages=records["pagina"].tolist()
            )
        return import_id

    def list_imports(self, audit_type: AuditType | None = None) -> pd.DataFrame:
        sql = "SELECT * FROM importacoes"
        params: tuple = ()
        if audit_type:
            sql += " WHERE tipo_auditoria = ?"
            params = (AuditType(audit_type).value,)
        return self._query_df(sql + " ORDER BY id DESC", params)

    def get_import(self, import_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM importacoes WHERE id = ?", (import_id,)).fetchone()
        return dict(row) if row else None

    def load_normalized(self, import_id: int) -> pd.DataFrame:
        df = self._query_df("SELECT * FROM registros_normalizados WHERE importacao_id = ? ORDER BY id", (import_id,))
        df["valido"] = df["valido"].astype(bool)
        return df.set_index("id")

    def load_raw_record(self, normalized_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """SELECT b.dados_json, b.linha, b.pagina, COALESCE(b.arquivo, i.arquivo) AS arquivo
                   FROM registros_normalizados n
                   JOIN registros_brutos b ON b.id = n.bruto_id
                   JOIN importacoes i ON i.id = n.importacao_id WHERE n.id = ?""",
                (int(normalized_id),),
            ).fetchone()
        if not row:
            return None
        return {
            "arquivo": row["arquivo"],
            "pagina": row["pagina"],
            "linha": row["linha"],
            "dados": json.loads(row["dados_json"]),
        }

    def saved_mapping(self, profile_key: ProfileKey) -> ColumnMapping | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT mapeamento_json FROM mapeamentos_salvos WHERE perfil = ?", (ProfileKey(profile_key).value,)
            ).fetchone()
        return ColumnMapping.from_dict(json.loads(row["mapeamento_json"])) if row else None

    # ------------------------------------------------------- layouts e lotes de PDF

    def save_layout(
        self,
        source: Source,
        signature: str,
        audit_type: AuditType,
        columns: list[str],
        mapping: dict[str, Any],
        plan_filter: dict[str, Any] | None,
    ) -> None:
        """Guarda (ou corrige) a associação confirmada pelo usuário para um layout."""
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO layouts_confirmados (origem, assinatura, tipo_auditoria, colunas_json,
                       mapeamento_json, filtro_json) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(origem, assinatura) DO UPDATE SET
                       tipo_auditoria=excluded.tipo_auditoria, colunas_json=excluded.colunas_json,
                       mapeamento_json=excluded.mapeamento_json, filtro_json=excluded.filtro_json,
                       confirmado_em=datetime('now','localtime')""",
                (
                    Source(source).value,
                    signature,
                    AuditType(audit_type).value,
                    to_json(columns),
                    to_json(mapping),
                    to_json(plan_filter) if plan_filter else None,
                ),
            )

    def list_layouts(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM layouts_confirmados ORDER BY confirmado_em DESC").fetchall()
        return [
            {
                "origem": r["origem"],
                "assinatura": r["assinatura"],
                "tipo_auditoria": r["tipo_auditoria"],
                "colunas": json.loads(r["colunas_json"]),
                "mapeamento": json.loads(r["mapeamento_json"]),
                "filtro": json.loads(r["filtro_json"]) if r["filtro_json"] else None,
                "confirmado_em": r["confirmado_em"],
            }
            for r in rows
        ]

    def create_batch(self, summary: dict[str, Any], files: list[dict[str, Any]], *, ficticio: bool = False) -> int:
        """Cria o lote com um registro por arquivo enviado (ver colunas de ``lote_arquivos``)."""
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO lotes (resumo_json, ficticio) VALUES (?, ?)", (to_json(summary), int(ficticio))
            )
            batch_id = int(cur.lastrowid)
            for f in files:
                f = {**f, "linhas_puladas_json": to_json(f.get("linhas_puladas_json") or [])}
                conn.execute(
                    f"INSERT INTO lote_arquivos (lote_id, {', '.join(f)}) VALUES (?, {', '.join('?' for _ in f)})",
                    (batch_id, *[_clean(v) for v in f.values()]),
                )
        return batch_id

    def get_batch(self, batch_id: int) -> dict[str, Any] | None:
        """Lote com o resumo, os arquivos (DataFrame) e as auditorias geradas (tipo -> nº)."""
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM lotes WHERE id = ?", (int(batch_id),)).fetchone()
            audits = conn.execute(
                "SELECT id, tipo FROM auditorias WHERE lote_id = ? ORDER BY id", (int(batch_id),)
            ).fetchall()
        if not row:
            return None
        files = self._query_df("SELECT * FROM lote_arquivos WHERE lote_id = ? ORDER BY id", (int(batch_id),))
        return {
            "id": row["id"],
            "criado_em": row["criado_em"],
            "ficticio": row["ficticio"],
            "resumo": json.loads(row["resumo_json"]),
            "arquivos": files,
            "auditorias": {a["tipo"]: int(a["id"]) for a in audits},
        }

    def load_out_of_period(self, audit_id: int) -> pd.DataFrame:
        """Registros que não entraram na auditoria por estarem fora do período comum."""
        return self._query_df(
            """SELECT i.origem, n.data, n.paciente, n.tutor, n.procedimento, n.valor,
                      COALESCE(b.arquivo, i.arquivo) AS arquivo, b.pagina
               FROM fora_do_periodo f
               JOIN registros_normalizados n ON n.id = f.registro_id
               JOIN registros_brutos b ON b.id = n.bruto_id
               JOIN importacoes i ON i.id = n.importacao_id
               WHERE f.auditoria_id = ? ORDER BY i.origem DESC, n.data, n.id""",
            (int(audit_id),),
        )

    # ------------------------------------------------------------------- audits

    def save_audit(
        self,
        sv_import_id: int,
        pl_import_id: int,
        rules: AuditRules,
        result: AuditResult,
        *,
        batch_id: int | None = None,
        out_of_period: list[int] | None = None,
    ) -> int:
        sv_imp, pl_imp = self.get_import(sv_import_id), self.get_import(pl_import_id)
        if not sv_imp or not pl_imp:
            raise ValueError("Importação não encontrada.")
        ficticio = int(bool(sv_imp["ficticio"]) or bool(pl_imp["ficticio"]))
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO auditorias (tipo, importacao_simplesvet_id, importacao_petlove_id,
                       regras_json, resumo_json, ficticio, lote_id) VALUES (?,?,?,?,?,?,?)""",
                (
                    result.audit_type.value,
                    sv_import_id,
                    pl_import_id,
                    to_json(rules.to_dict()),
                    to_json(result.summary),
                    ficticio,
                    batch_id,
                ),
            )
            audit_id = int(cur.lastrowid)
            conn.executemany(
                "INSERT INTO fora_do_periodo (auditoria_id, registro_id) VALUES (?, ?)",
                [(audit_id, int(i)) for i in out_of_period or []],
            )
            for item in result.items.to_dict(orient="records"):
                comps = item.pop("componentes", {}) or {}
                cols = list(item.keys())
                conn.execute(
                    f"INSERT INTO ocorrencias (auditoria_id, {', '.join(cols)}, componentes_json) "
                    f"VALUES (?, {', '.join('?' for _ in cols)}, ?)",
                    (audit_id, *[_clean(item[c]) for c in cols], to_json(comps)),
                )
        return audit_id

    def list_audits(self) -> pd.DataFrame:
        return self._query_df(
            """SELECT a.id, a.criado_em, a.tipo, a.ficticio, a.resumo_json, a.lote_id,
                      a.importacao_simplesvet_id, a.importacao_petlove_id,
                      isv.arquivo AS arquivo_simplesvet, ipl.arquivo AS arquivo_petlove,
                      isv.total_linhas AS linhas_simplesvet, ipl.total_linhas AS linhas_petlove
               FROM auditorias a
               JOIN importacoes isv ON isv.id = a.importacao_simplesvet_id
               JOIN importacoes ipl ON ipl.id = a.importacao_petlove_id
               ORDER BY a.id DESC"""
        )

    def get_audit(self, audit_id: int) -> dict[str, Any] | None:
        df = self.list_audits()
        df = df[df["id"] == int(audit_id)]
        if df.empty:
            return None
        row = df.iloc[0].to_dict()
        row["resumo"] = json.loads(row.pop("resumo_json"))
        with self.connect() as conn:
            r = conn.execute("SELECT regras_json FROM auditorias WHERE id = ?", (int(audit_id),)).fetchone()
        row["regras"] = json.loads(r["regras_json"])
        return row

    def load_occurrences(self, audit_id: int) -> pd.DataFrame:
        """Ocorrências com a decisão de revisão mais recente e o arquivo/página de cada registro."""
        origin_cols = ", ".join(
            f"COALESCE(b_{k}.arquivo, i_{k}.arquivo) AS arquivo_{k}, b_{k}.pagina AS pagina_{k}"
            for k in ("sv", "pl", "relacionado")
        )
        origin_joins = " ".join(
            f"""LEFT JOIN registros_normalizados n_{k} ON n_{k}.id = o.registro_{k}_id
                LEFT JOIN registros_brutos b_{k} ON b_{k}.id = n_{k}.bruto_id
                LEFT JOIN importacoes i_{k} ON i_{k}.id = n_{k}.importacao_id"""
            for k in ("sv", "pl", "relacionado")
        )
        df = self._query_df(
            f"""SELECT o.*, COALESCE(r.decisao, 'PENDENTE') AS decisao, r.comentario AS comentario_revisao,
                      r.criado_em AS revisado_em, {origin_cols}
               FROM ocorrencias o {origin_joins}
               LEFT JOIN revisoes r ON r.id = (
                   SELECT MAX(r2.id) FROM revisoes r2 WHERE r2.ocorrencia_id = o.id)
               WHERE o.auditoria_id = ?
               ORDER BY o.data, o.paciente""",
            (int(audit_id),),
        )
        df["requer_revisao"] = df["requer_revisao"].astype(bool)
        return df

    # ------------------------------------------------------------------ reviews

    def add_review(self, occurrence_id: int, decision: ReviewDecision | str, comment: str | None = None) -> int:
        decision = ReviewDecision(decision)
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO revisoes (ocorrencia_id, decisao, comentario) VALUES (?,?,?)",
                (int(occurrence_id), decision.value, (comment or "").strip() or None),
            )
            return int(cur.lastrowid)

    def review_history(self, occurrence_id: int) -> pd.DataFrame:
        return self._query_df(
            "SELECT decisao, comentario, criado_em FROM revisoes WHERE ocorrencia_id = ? ORDER BY id DESC",
            (int(occurrence_id),),
        )

    # ------------------------------------------------------------ dashboard

    def dashboard_metrics(self) -> dict[str, int]:
        not_divergent = ", ".join(f"'{t.value}'" for t in DivergenceType if not t.is_divergence)
        with self.connect() as conn:
            q = lambda sql: conn.execute(sql).fetchone()[0] or 0  # noqa: E731
            return {
                "importacoes": q("SELECT COUNT(*) FROM importacoes"),
                "registros_importados": q("SELECT COALESCE(SUM(total_linhas),0) FROM importacoes"),
                "auditorias": q("SELECT COUNT(*) FROM auditorias"),
                "registros_conferidos": q(
                    "SELECT COALESCE(SUM(json_extract(resumo_json, '$.registros_conferidos')),0) FROM auditorias"
                ),
                "divergencias": q(f"SELECT COUNT(*) FROM ocorrencias WHERE tipo NOT IN ({not_divergent})"),
                "pendencias": q(
                    """SELECT COUNT(*) FROM ocorrencias o
                       WHERE o.requer_revisao = 1 AND COALESCE((
                           SELECT r.decisao FROM revisoes r WHERE r.ocorrencia_id = o.id
                           ORDER BY r.id DESC LIMIT 1), 'PENDENTE')
                         IN ('PENDENTE', 'NECESSITA_INVESTIGACAO')"""
                ),
                "ficticios": q("SELECT COUNT(*) FROM importacoes WHERE ficticio = 1"),
            }

    # ------------------------------------------------------------ settings

    def load_rules(self) -> AuditRules:
        with self.connect() as conn:
            row = conn.execute("SELECT valor_json FROM configuracoes WHERE chave = ?", (_RULES_KEY,)).fetchone()
        rules = AuditRules.from_dict(json.loads(row["valor_json"])) if row else AuditRules()
        rules.procedure_equivalences = self.list_equivalences_pairs()
        return rules

    def save_rules(self, rules: AuditRules) -> None:
        data = rules.to_dict()
        data.pop("procedure_equivalences", None)  # ficam na tabela própria
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO configuracoes (chave, valor_json, atualizado_em)
                   VALUES (?, ?, datetime('now','localtime'))
                   ON CONFLICT(chave) DO UPDATE SET valor_json=excluded.valor_json,
                                                    atualizado_em=excluded.atualizado_em""",
                (_RULES_KEY, to_json(data)),
            )

    def list_equivalences(self) -> pd.DataFrame:
        return self._query_df("SELECT id, termo_a, termo_b, criado_em FROM equivalencias_procedimentos ORDER BY id")

    def list_equivalences_pairs(self) -> list[tuple[str, str]]:
        df = self.list_equivalences()
        return list(zip(df["termo_a"], df["termo_b"], strict=True))

    def add_equivalence(self, termo_a: str, termo_b: str) -> None:
        a, b = termo_a.strip(), termo_b.strip()
        if not a or not b:
            raise ValueError("Informe os dois termos.")
        with self.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO equivalencias_procedimentos (termo_a, termo_b) VALUES (?, ?)", (a, b))

    def delete_equivalence(self, equivalence_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM equivalencias_procedimentos WHERE id = ?", (int(equivalence_id),))
