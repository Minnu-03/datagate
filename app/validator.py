"""Contract-based validation for incoming data files.

Given a DataFrame and a contract (loaded from YAML), split the data into
valid rows and rejected rows, and explain why each rejected row failed.

Two levels of checks:
  * file-level: problems that make the whole file unusable (missing columns, ...)
  * row-level:  problems with individual rows (these rows go to quarantine)
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
import yaml


@dataclass
class ValidationResult:
    status: str            # "accepted", "accepted_with_rejects" or "file_rejected"
    file_errors: list      # reasons the whole file was rejected (empty otherwise)
    valid: pd.DataFrame    # rows that passed every check
    rejected: pd.DataFrame # rows that failed, plus a "reject_reason" column
    summary: dict          # counts, safe to turn into JSON later


def load_contract(path) -> dict:
    """Read a contract from a YAML file."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Row rules that compare several columns. The contract refers to them by name.
# Each one receives the type-converted columns and returns a True/False Series,
# where True means "this row breaks the rule".
# ---------------------------------------------------------------------------
def _dropoff_not_before_pickup(typed: dict) -> pd.Series:
    return typed["tpep_dropoff_datetime"] < typed["tpep_pickup_datetime"]


ROW_RULES = {
    "dropoff_not_before_pickup": _dropoff_not_before_pickup,
}


# ---------------------------------------------------------------------------
# File-level checks
# ---------------------------------------------------------------------------
def _check_file(df: pd.DataFrame, contract: dict) -> list:
    errors = []
    rules = contract.get("file_rules", {})
    required = rules.get("required_columns", [])

    missing = [c for c in required if c not in df.columns]
    if missing:
        errors.append("Missing required columns: " + ", ".join(missing))

    if not rules.get("allow_extra_columns", True):
        known = set(contract.get("columns", {})) | set(required)
        extra = [c for c in df.columns if c not in known]
        if extra:
            errors.append("Unexpected columns: " + ", ".join(extra))

    if len(df) == 0:
        errors.append("File contains no rows")

    return errors


# ---------------------------------------------------------------------------
# Row-level checks
# ---------------------------------------------------------------------------
def _coerce(series: pd.Series, col_type: str) -> pd.Series:
    """Convert a column to its contract type. Values that cannot be converted
    become NaN/NaT, and are reported as 'not a valid ...' further down."""
    if col_type in ("integer", "float"):
        return pd.to_numeric(series, errors="coerce")
    if col_type == "datetime":
        return pd.to_datetime(series, errors="coerce")
    return series


def _column_flags(name: str, spec: dict, raw: pd.Series, typed: pd.Series) -> dict:
    """Return {reason: True/False Series} for one column. True = row breaks the rule."""
    flags = {}
    col_type = spec.get("type", "string")
    present = raw.notna() & (raw.astype(str).str.strip() != "")

    # support both  not_null: true  and  nullable: false
    is_required = spec.get("not_null", False) or not spec.get("nullable", True)
    if is_required:
        flags[f"{name}: missing value"] = ~present

    if col_type in ("integer", "float", "datetime"):
        flags[f"{name}: not a valid {col_type}"] = present & typed.isna()

    if col_type == "integer":
        flags[f"{name}: not a whole number"] = typed.notna() & (typed % 1 != 0)

    if "min" in spec:
        flags[f"{name}: below minimum {spec['min']}"] = typed < spec["min"]

    if "max" in spec:
        flags[f"{name}: above maximum {spec['max']}"] = typed > spec["max"]

    if "allowed_values" in spec:
        flags[f"{name}: not an allowed value"] = typed.notna() & ~typed.isin(spec["allowed_values"])

    return flags


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def validate(df: pd.DataFrame, contract: dict) -> ValidationResult:
    """Validate a DataFrame against a contract."""
    df = df.reset_index(drop=True)  # row numbers now match positions in the file

    file_errors = _check_file(df, contract)
    if file_errors:
        return ValidationResult(
            status="file_rejected",
            file_errors=file_errors,
            valid=df.iloc[0:0],
            rejected=df.iloc[0:0],
            summary={"total_rows": len(df), "valid_rows": 0,
                     "rejected_rows": 0, "reject_rate_pct": 0.0, "reasons": {}},
        )

    flags = {}
    typed = {}
    for name, spec in contract.get("columns", {}).items():
        if name not in df.columns:
            continue  # optional column that is not in this file
        typed[name] = _coerce(df[name], spec.get("type", "string"))
        flags.update(_column_flags(name, spec, df[name], typed[name]))

    for rule in contract.get("row_rules", []):
        rule_name = rule["name"]
        if rule_name not in ROW_RULES:
            raise ValueError(f"Unknown row rule in contract: {rule_name}")
        flags[f"row rule: {rule_name}"] = ROW_RULES[rule_name](typed)

    flag_df = pd.DataFrame(flags, index=df.index)
    rejected_mask = flag_df.any(axis=1)

    # One text reason per rejected row, listing every rule that row broke.
    rejected_flags = flag_df[rejected_mask]
    rule_names = np.array(rejected_flags.columns)
    reasons = ["; ".join(rule_names[row]) for row in rejected_flags.to_numpy()]

    rejected = df[rejected_mask].copy()
    rejected["reject_reason"] = reasons
    valid = df[~rejected_mask]

    counts = flag_df.sum().astype(int)
    total = len(df)
    rejected_n = int(rejected_mask.sum())
    summary = {
        "total_rows": total,
        "valid_rows": total - rejected_n,
        "rejected_rows": rejected_n,
        "reject_rate_pct": round(100 * rejected_n / total, 2),
        "reasons": counts[counts > 0].sort_values(ascending=False).to_dict(),
    }

    return ValidationResult(
        status="accepted" if rejected_n == 0 else "accepted_with_rejects",
        file_errors=[],
        valid=valid,
        rejected=rejected,
        summary=summary,
    )


def infer_contract(df: pd.DataFrame) -> dict:
    """Auto-build a contract from whatever columns the CSV has."""
    columns = {}

    for col in df.columns:
        series = df[col].dropna()

        if series.dtype == object:
            try:
                pd.to_datetime(series.iloc[:5])
                columns[col] = {"type": "datetime"}
                continue
            except Exception:
                pass

        if pd.api.types.is_integer_dtype(series):
            columns[col] = {
                "type": "integer",
                "min": int(series.min()) if len(series) > 0 else None,
            }
        elif pd.api.types.is_float_dtype(series):
            columns[col] = {
                "type": "float",
                "min": float(series.min()) if len(series) > 0 else None,
            }
        else:
            columns[col] = {"type": "string"}

    return {
        "columns": columns,
        "row_rules": [],
        "file_rules": {
            "required_columns": [],
            "allow_extra_columns": True,
        },
    }