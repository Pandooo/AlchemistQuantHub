from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_audit_module():
    script = Path(
        "agent/skills/data/data-pipeline-update/scripts/audit_raw_registry_alignment.py"
    ).resolve()
    spec = importlib.util.spec_from_file_location("audit_raw_registry_alignment_for_test", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_registry(path: Path, *, raw_contract_path: str = "^\\.data/raw/vendor/foo$") -> None:
    path.write_text(
        f"""raw_alignment:
  convertible_forms: ["OTV"]
  excluded_forms: ["INDEX", "PENDING"]
  blocked_form_required_fields:
    - raw_structure
    - matrix_conversion
    - conversion_note
  data_file_suffixes: [".parquet"]
  generic_raw_contracts:
    - id: generic_otv
      applies_to_forms: ["OTV"]
      required_field_roles: ["ann_date", "biz_date", "symbol"]
  raw_dataset_overrides:
    - id: source_index
      status: excluded_group_readme
      raw_path_regex:
        - '^\\.data/raw/vendor$'
contracts:
  - id: foo_contract
    raw_path_regex:
      - '{raw_contract_path}'
""",
        encoding="utf-8",
    )


def test_raw_registry_alignment_covers_convertible_and_blocked_forms(tmp_path: Path) -> None:
    project = tmp_path
    registry = tmp_path / "registry.yaml"
    _write_registry(registry)

    foo = project / ".data" / "raw" / "vendor" / "foo"
    pending = project / ".data" / "raw" / "vendor" / "pending"
    index = project / ".data" / "raw" / "vendor" / "index"
    foo.mkdir(parents=True)
    pending.mkdir(parents=True)
    index.mkdir(parents=True)
    (foo / "data.parquet").write_bytes(b"not a real parquet; suffix is enough for audit")
    (foo / "README.md").write_text(
        """---
matrix_schema:
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---
# foo
""",
        encoding="utf-8",
    )
    (pending / "README.md").write_text(
        """---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw
  matrix_conversion: blocked_until_contract_ready
  conversion_note: waiting for source landing
---
# pending
""",
        encoding="utf-8",
    )
    (index / "README.md").write_text(
        """---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: source navigation only
---
# index
""",
        encoding="utf-8",
    )

    module = _load_audit_module()
    result = module.audit_registry_alignment(project, registry_path=registry)

    assert result["issues"] == []
    assert result["form_counts"] == {"INDEX": 1, "OTV": 1, "PENDING": 1}
    assert result["coverage_counts"] == {
        "excluded_index": 1,
        "excluded_pending": 1,
        "explicit_matrix_contract": 1,
    }


def test_raw_registry_alignment_reports_missing_roles_and_bad_contract_paths(tmp_path: Path) -> None:
    project = tmp_path
    registry = tmp_path / "registry.yaml"
    _write_registry(registry, raw_contract_path="^\\.data/raw/vendor/missing$")

    foo = project / ".data" / "raw" / "vendor" / "foo"
    index = project / ".data" / "raw" / "vendor" / "index"
    foo.mkdir(parents=True)
    index.mkdir(parents=True)
    (foo / "data.parquet").write_bytes(b"not a real parquet; suffix is enough for audit")
    (foo / "README.md").write_text(
        """---
matrix_schema:
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
---
# foo
""",
        encoding="utf-8",
    )
    (index / "README.md").write_text(
        """---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
---
# index
""",
        encoding="utf-8",
    )

    module = _load_audit_module()
    result = module.audit_registry_alignment(project, registry_path=registry)
    issue_names = {row["issue"] for row in result["issues"]}

    assert "required_roles_missing:generic_otv:symbol" in issue_names
    assert "blocked_form_metadata_missing:conversion_note" in issue_names
    assert "contract_raw_path_unmatched:foo_contract" in issue_names
