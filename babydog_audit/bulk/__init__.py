"""Conferência em massa: muitos arquivos de cada sistema, um botão, um resultado."""

from babydog_audit.bulk.control import ControlResult
from babydog_audit.bulk.files import BulkFile, FileStatus, read_files
from babydog_audit.bulk.layout import LayoutConfig, PlanFilter, load_layouts, save_layout, suggest_plan_filter
from babydog_audit.bulk.pipeline import (
    BatchResult,
    LayoutGroup,
    PreparedBatch,
    group_layouts,
    prepare_batch,
    run_batch,
)

__all__ = [
    "BatchResult",
    "BulkFile",
    "ControlResult",
    "FileStatus",
    "LayoutConfig",
    "LayoutGroup",
    "PlanFilter",
    "PreparedBatch",
    "group_layouts",
    "load_layouts",
    "prepare_batch",
    "read_files",
    "run_batch",
    "save_layout",
    "suggest_plan_filter",
]
