from __future__ import annotations

import pandas as pd
import pytest

from babydog_audit.engine.rules import AuditRules
from babydog_audit.importers.mapping import ColumnMapping, apply_mapping
from babydog_audit.importers.profiles import PROFILES, ProfileKey
from babydog_audit.storage.db import Database

_FIELDS = [
    "paciente",
    "tutor",
    "data",
    "veterinario",
    "procedimento",
    "valor",
    "coparticipacao",
    "status",
    "id_externo",
    "natureza_valor",
]


def make_records(rows: list[dict], profile: ProfileKey = ProfileKey.SV_ATENDIMENTOS) -> pd.DataFrame:
    """Cria registros normalizados passando pelo pipeline real de importação."""
    raw = pd.DataFrame(rows)
    mapping = ColumnMapping(columns={f: f for f in _FIELDS if f in raw.columns})
    return apply_mapping(raw, PROFILES[profile], mapping)


@pytest.fixture
def rules() -> AuditRules:
    return AuditRules()


@pytest.fixture
def db(tmp_path) -> Database:
    return Database(tmp_path / "teste.db")
