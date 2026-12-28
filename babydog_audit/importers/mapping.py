"""Mapeamento manual de colunas -> campos canônicos, validação e normalização."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import pandas as pd
from rapidfuzz import fuzz

from babydog_audit.domain.enums import AuditType, NaturezaValor, StatusAtendimento
from babydog_audit.domain.fields import CANONICAL_FIELDS
from babydog_audit.importers.profiles import PROFILES, ImportProfile, ProfileKey
from babydog_audit.normalization.dates import try_parse_date
from babydog_audit.normalization.money import try_parse_brl
from babydog_audit.normalization.status import normalize_natureza, normalize_status
from babydog_audit.normalization.text import clean_display, is_blank, normalize_header, normalize_text, normalize_vet

# Campos que aceitam um valor fixo para o arquivo inteiro (em vez de coluna).
CONSTANT_FIELDS = {"natureza_valor", "status"}

NORMALIZED_COLUMNS = [
    "linha",
    "paciente",
    "tutor",
    "data",
    "veterinario",
    "procedimento",
    "valor",
    "coparticipacao",
    "status",
    "status_original",
    "natureza_valor",
    "id_externo",
    "paciente_norm",
    "tutor_norm",
    "veterinario_norm",
    "procedimento_norm",
    "valido",
    "problemas",
]

_SUGGESTION_MIN_SCORE = 85
_FINANCIAL_HEADER_HINTS = (
    "autoriz", "comiss", "repasse", "receb", "ajuste", "glosa", "lancament", "pagament", "taxa", "liquid", "credito",
)


@dataclass
class ColumnMapping:
    columns: dict[str, str] = field(default_factory=dict)  # campo -> nome da coluna
    constants: dict[str, str] = field(default_factory=dict)  # campo -> valor fixo
    date_format: str = "auto"

    def is_mapped(self, field_key: str) -> bool:
        return bool(self.columns.get(field_key)) or bool(self.constants.get(field_key))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ColumnMapping:
        data = data or {}
        return cls(
            columns={k: v for k, v in (data.get("columns") or {}).items() if v},
            constants={k: v for k, v in (data.get("constants") or {}).items() if v},
            date_format=data.get("date_format") or "auto",
        )


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


# ---------------------------------------------------------------------------
# Sugestões (sempre precisam ser confirmadas pelo usuário)
# ---------------------------------------------------------------------------


def suggest_mapping(columns: list[str], profile: ImportProfile) -> dict[str, str]:
    """Sugere colunas para os campos do perfil com base em sinônimos genéricos.

    Cada coluna é sugerida para no máximo um campo. Campos sem uma sugestão
    confiável ficam em branco para o usuário escolher.
    """
    candidates: list[tuple[float, str, str]] = []
    for field_key in profile.all_fields:
        spec = CANONICAL_FIELDS[field_key]
        for col in columns:
            header = normalize_header(col)
            if not header:
                continue
            score = max(
                max(fuzz.ratio(header, syn), fuzz.token_sort_ratio(header, syn)) for syn in spec.sinonimos
            )
            if score >= _SUGGESTION_MIN_SCORE:
                candidates.append((score, field_key, col))

    suggestion: dict[str, str] = {}
    used: set[str] = set()
    for _score, field_key, col in sorted(candidates, key=lambda c: (-c[0], c[1], c[2])):
        if field_key in suggestion or col in used:
            continue
        suggestion[field_key] = col
        used.add(col)
    return suggestion


def guess_audit_type(columns: list[str]) -> tuple[AuditType, str]:
    """Sugere se o relatório é operacional ou financeiro a partir dos cabeçalhos.

    Um relatório com paciente E procedimento lista atendimentos, mesmo quando traz
    colunas como "valor líquido" ou "data de pagamento"; só é tratado como financeiro
    se também tiver uma coluna que diz a natureza de cada valor.
    """
    found = suggest_mapping(columns, PROFILES[ProfileKey.SV_FINANCEIRO])
    if "natureza_valor" not in found and {"paciente", "procedimento"} <= found.keys():
        return AuditType.OPERACIONAL, "O relatório lista paciente e procedimento em cada linha."
    hits = [
        c for c in columns
        if any(h in normalize_header(c) for h in _FINANCIAL_HEADER_HINTS)
        or normalize_header(c) in ("tipo de valor", "natureza do valor")
    ]
    if hits:
        return AuditType.FINANCEIRA, "Colunas com termos financeiros: " + ", ".join(hits[:4])
    return AuditType.OPERACIONAL, "Nenhuma coluna com termos tipicamente financeiros foi encontrada."


# ---------------------------------------------------------------------------
# Validação
# ---------------------------------------------------------------------------


def validate_mapping(df: pd.DataFrame, profile: ImportProfile, mapping: ColumnMapping) -> ValidationReport:
    report = ValidationReport()
    label = lambda k: CANONICAL_FIELDS[k].label  # noqa: E731

    for col in mapping.columns.values():
        if col not in df.columns:
            report.errors.append(f"A coluna '{col}' não existe no arquivo.")

    used: dict[str, list[str]] = {}
    for field_key, col in mapping.columns.items():
        used.setdefault(col, []).append(label(field_key))
    for col, fields_ in used.items():
        if len(fields_) > 1:
            report.errors.append(f"A coluna '{col}' foi associada a mais de um campo: {', '.join(fields_)}.")

    for field_key in profile.obrigatorios:
        if not mapping.is_mapped(field_key):
            report.errors.append(
                f"Campo obrigatório não informado: **{label(field_key)}**. {profile.motivos.get(field_key, '')}"
            )
    for field_key in profile.recomendados:
        if not mapping.is_mapped(field_key):
            report.warnings.append(
                f"Campo recomendado não informado: **{label(field_key)}**. {profile.motivos.get(field_key, '')}"
            )

    if mapping.constants.get("natureza_valor") and mapping.constants["natureza_valor"] not in NaturezaValor.__members__:
        report.errors.append("Natureza do valor fixa inválida.")
    if mapping.constants.get("status") and mapping.constants["status"] not in StatusAtendimento.__members__:
        report.errors.append("Status fixo inválido.")
    if "chip" in normalize_header(mapping.columns.get("id_externo")):
        report.errors.append(
            "O número do chip identifica o animal, não o atendimento. Deixe **Código do registro** em branco."
        )

    if report.errors:
        return report

    total = len(df)
    if total == 0:
        report.errors.append("O arquivo não possui linhas de dados.")
        return report

    _check_parse_rate(df, mapping, "data", report, lambda v: try_parse_date(v, mapping.date_format), required=True)
    _check_parse_rate(
        df, mapping, "valor", report, try_parse_brl, required="valor" in profile.obrigatorios
    )
    _check_parse_rate(df, mapping, "coparticipacao", report, try_parse_brl, required=False)

    for field_key in profile.obrigatorios:
        col = mapping.columns.get(field_key)
        if not col:
            continue
        blanks = int(df[col].map(is_blank).sum())
        if blanks:
            pct = blanks / total
            msg = f"{blanks} de {total} linhas sem **{label(field_key)}** (coluna '{col}') serão ignoradas na conferência."
            (report.errors if pct > 0.5 else report.warnings).append(msg)

    nat_col = mapping.columns.get("natureza_valor")
    if nat_col:
        unknown = df[nat_col].map(lambda v: not is_blank(v) and normalize_natureza(v) == NaturezaValor.OUTRO)
        if unknown.any():
            examples = ", ".join(sorted({str(v) for v in df.loc[unknown, nat_col]})[:4])
            report.warnings.append(
                f"{int(unknown.sum())} linhas com natureza não reconhecida (ex.: {examples}) serão tratadas como 'Outro'."
            )
    return report


def _check_parse_rate(df, mapping, field_key, report, parser, *, required) -> None:
    col = mapping.columns.get(field_key)
    if not col or col not in df.columns:
        return
    values = df[col]
    filled = values[~values.map(is_blank)]
    if filled.empty:
        if required:
            report.errors.append(f"A coluna '{col}' ({CANONICAL_FIELDS[field_key].label}) está vazia.")
        return
    failures = [v for v in filled if parser(v)[1] is not None]
    if not failures:
        return
    rate = 1 - len(failures) / len(filled)
    examples = ", ".join(repr(str(v)) for v in failures[:3])
    msg = (
        f"{len(failures)} de {len(filled)} valores da coluna '{col}' "
        f"({CANONICAL_FIELDS[field_key].label}) não foram reconhecidos. Exemplos: {examples}."
    )
    if field_key == "data":
        msg += " Verifique o formato de data selecionado."
    (report.errors if rate < 0.8 else report.warnings).append(msg)


# ---------------------------------------------------------------------------
# Aplicação do mapeamento -> registros normalizados
# ---------------------------------------------------------------------------


def apply_mapping(
    df: pd.DataFrame, profile: ImportProfile, mapping: ColumnMapping, *, header_row: int = 0
) -> pd.DataFrame:
    """Converte a tabela bruta em registros normalizados (um por linha do arquivo).

    A coluna ``linha`` guarda o número da linha na planilha/arquivo original
    (considerando o cabeçalho), para rastreabilidade.
    """
    get = lambda row, key: row.get(mapping.columns[key]) if mapping.columns.get(key) else None  # noqa: E731
    fixed_natureza = mapping.constants.get("natureza_valor")
    fixed_status = mapping.constants.get("status")
    records: list[dict[str, Any]] = []

    for idx, row in df.iterrows():
        problems: list[str] = []
        paciente = clean_display(get(row, "paciente"))
        tutor = clean_display(get(row, "tutor"))
        vet = clean_display(get(row, "veterinario"))
        proc = clean_display(get(row, "procedimento"))
        id_ext = clean_display(get(row, "id_externo"))

        data, err = try_parse_date(get(row, "data"), mapping.date_format)
        if err:
            problems.append(err)
        valor_dec, err = try_parse_brl(get(row, "valor"))
        if err:
            problems.append(err)
        copart_dec, err = try_parse_brl(get(row, "coparticipacao"))
        if err:
            problems.append(err)
        status_raw = clean_display(get(row, "status"))
        status = StatusAtendimento[fixed_status] if fixed_status else normalize_status(status_raw)

        if fixed_natureza:
            natureza = NaturezaValor[fixed_natureza]
        else:
            natureza = normalize_natureza(get(row, "natureza_valor"))

        values = {"paciente": paciente, "tutor": tutor, "data": data, "valor": valor_dec, "natureza_valor": natureza,
                  "procedimento": proc, "veterinario": vet}
        for field_key in profile.obrigatorios:
            if values.get(field_key) is None and not (field_key == "natureza_valor" and natureza):
                problems.append(f"{CANONICAL_FIELDS[field_key].label} ausente ou inválido")

        records.append(
            {
                "linha": int(idx) + header_row + 2,
                "paciente": paciente,
                "tutor": tutor,
                "data": data,
                "veterinario": vet,
                "procedimento": proc,
                "valor": float(valor_dec) if valor_dec is not None else None,
                "coparticipacao": float(copart_dec) if copart_dec is not None else None,
                "status": status.value,
                "status_original": status_raw,
                "natureza_valor": natureza.value if natureza else None,
                "id_externo": id_ext,
                "paciente_norm": normalize_text(paciente),
                "tutor_norm": normalize_text(tutor),
                "veterinario_norm": normalize_vet(vet),
                "procedimento_norm": normalize_text(proc),
                "valido": not any("ausente ou inválido" in p for p in problems),
                "problemas": "; ".join(problems) or None,
            }
        )
    return pd.DataFrame.from_records(records, columns=NORMALIZED_COLUMNS)


def missing_information_summary(profile: ImportProfile, mapping: ColumnMapping) -> list[str]:
    """Lista legível do que falta para o arquivo ser útil na auditoria."""
    out = []
    for key in profile.obrigatorios + profile.recomendados:
        if not mapping.is_mapped(key):
            kind = "obrigatório" if key in profile.obrigatorios else "recomendado"
            out.append(f"{CANONICAL_FIELDS[key].label} ({kind}): {profile.motivos.get(key, '')}")
    return out
