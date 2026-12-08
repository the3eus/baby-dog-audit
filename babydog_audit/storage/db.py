"""Acesso ao SQLite local."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from babydog_audit.domain.enums import AuditType, ReviewDecision
from babydog_audit.engine.auditor import AuditResult
from babydog_audit.engine.rules import AuditRules
from babydog_audit.importers.mapping import NORMALIZED_COLUMNS, ColumnMapping
from babydog_audit.importers.profiles import PROFILES, ProfileKey
from babydog_audit.importers.readers import RawTable

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "babydog_audit.db"


def default_db_path() -> Path:
    """Caminho do banco local. Pode ser alterado pela variável BABYDOG_DB_PATH."""
    return Path(os.environ.get("BABYDOG_DB_PATH") or DEFAULT_DB_PATH)
_SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
_RULES_KEY = "regras_auditoria"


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
    if value is None:
        return None
    if isinstance(value, float) and value != value:
        return None
    if value is pd.NaT:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10] if isinstance(value, date) and not isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "item"):
        return value.item()
    return value


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        with self.connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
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
            raw_rows = raw.df.to_dict(orient="records")
            norm_rows = normalized.to_dict(orient="records")
            for raw_row, norm in zip(raw_rows, norm_rows, strict=True):
                bcur = conn.execute(
                    "INSERT INTO registros_brutos (importacao_id, linha, dados_json) VALUES (?,?,?)",
                    (import_id, int(norm["linha"]), to_json({k: _clean(v) for k, v in raw_row.items()})),
                )
                cols = [c for c in NORMALIZED_COLUMNS]
                conn.execute(
                    f"INSERT INTO registros_normalizados (importacao_id, bruto_id, {', '.join(cols)}) "
                    f"VALUES (?, ?, {', '.join('?' for _ in cols)})",
                    (import_id, int(bcur.lastrowid), *[_clean(norm.get(c)) for c in cols]),
                )
            conn.execute(
                """INSERT INTO mapeamentos_salvos (perfil, mapeamento_json, atualizado_em)
                   VALUES (?, ?, datetime('now','localtime'))
                   ON CONFLICT(perfil) DO UPDATE SET mapeamento_json=excluded.mapeamento_json,
                                                     atualizado_em=excluded.atualizado_em""",
                (profile.key.value, to_json(mapping.to_dict())),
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
        df = self._query_df(
            "SELECT * FROM registros_normalizados WHERE importacao_id = ? ORDER BY linha", (import_id,)
        )
        df["valido"] = df["valido"].astype(bool)
        return df.set_index("id")

    def load_raw_record(self, normalized_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """SELECT b.dados_json, b.linha, i.arquivo FROM registros_normalizados n
                   JOIN registros_brutos b ON b.id = n.bruto_id
                   JOIN importacoes i ON i.id = n.importacao_id WHERE n.id = ?""",
                (int(normalized_id),),
            ).fetchone()
        if not row:
            return None
        return {"arquivo": row["arquivo"], "linha": row["linha"], "dados": json.loads(row["dados_json"])}

    def saved_mapping(self, profile_key: ProfileKey) -> ColumnMapping | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT mapeamento_json FROM mapeamentos_salvos WHERE perfil = ?", (ProfileKey(profile_key).value,)
            ).fetchone()
        return ColumnMapping.from_dict(json.loads(row["mapeamento_json"])) if row else None

    # ------------------------------------------------------------------- audits

    def save_audit(self, sv_import_id: int, pl_import_id: int, rules: AuditRules, result: AuditResult) -> int:
        sv_imp, pl_imp = self.get_import(sv_import_id), self.get_import(pl_import_id)
        if not sv_imp or not pl_imp:
            raise ValueError("Importação não encontrada.")
        ficticio = int(bool(sv_imp["ficticio"]) or bool(pl_imp["ficticio"]))
        with self.connect() as conn:
            cur = conn.execute(
                """INSERT INTO auditorias (tipo, importacao_simplesvet_id, importacao_petlove_id,
                       regras_json, resumo_json, ficticio) VALUES (?,?,?,?,?,?)""",
                (result.audit_type.value, sv_import_id, pl_import_id, to_json(rules.to_dict()),
                 to_json(result.summary), ficticio),
            )
            audit_id = int(cur.lastrowid)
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
            """SELECT a.id, a.criado_em, a.tipo, a.ficticio, a.resumo_json,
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
        """Ocorrências da auditoria com a decisão de revisão mais recente."""
        df = self._query_df(
            """SELECT o.*, COALESCE(r.decisao, 'PENDENTE') AS decisao, r.comentario AS comentario_revisao,
                      r.criado_em AS revisado_em
               FROM ocorrencias o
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
        with self.connect() as conn:
            q = lambda sql: conn.execute(sql).fetchone()[0] or 0  # noqa: E731
            return {
                "importacoes": q("SELECT COUNT(*) FROM importacoes"),
                "registros_importados": q("SELECT COALESCE(SUM(total_linhas),0) FROM importacoes"),
                "auditorias": q("SELECT COUNT(*) FROM auditorias"),
                "registros_conferidos": q(
                    "SELECT COALESCE(SUM(json_extract(resumo_json, '$.registros_conferidos')),0) FROM auditorias"
                ),
                "divergencias": q("SELECT COUNT(*) FROM ocorrencias WHERE tipo <> 'CORRESPONDENTE'"),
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
            conn.execute(
                "INSERT OR IGNORE INTO equivalencias_procedimentos (termo_a, termo_b) VALUES (?, ?)", (a, b)
            )

    def delete_equivalence(self, equivalence_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM equivalencias_procedimentos WHERE id = ?", (int(equivalence_id),))
