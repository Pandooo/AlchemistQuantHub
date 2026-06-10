from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml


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


def test_raw_registry_alignment_enforces_time_semantics_policies(tmp_path: Path) -> None:
    project = tmp_path
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        """raw_alignment:
  convertible_forms: ["OTV"]
  excluded_forms: ["INDEX", "PENDING"]
  data_file_suffixes: [".parquet"]
  generic_raw_contracts:
    - id: generic_otv
      applies_to_forms: ["OTV"]
      required_field_roles: ["ann_date", "biz_date", "symbol"]
  time_semantics:
    dataset_policies:
      - id: vendor_publish_time
        raw_path_regex:
          - '^\\.data/raw/vendor/foo$'
        applies_to_forms: ["OTV"]
        required_schema:
          ann_date_col: date
          biz_date_col: publish_time
          visibility_semantics: publish_time_is_vendor_release_timestamp
          field_roles.ann_date: date
          field_roles.biz_date: publish_time
contracts: []
""",
        encoding="utf-8",
    )
    foo = project / ".data" / "raw" / "vendor" / "foo"
    foo.mkdir(parents=True)
    (foo / "data.parquet").write_bytes(b"not a real parquet; suffix is enough for audit")
    (foo / "README.md").write_text(
        """---
matrix_schema:
  form: OTV
  ann_date_col: date
  biz_date_col: date
  visibility_semantics: publish_time_is_vendor_release_timestamp
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---
# foo
""",
        encoding="utf-8",
    )

    module = _load_audit_module()
    result = module.audit_registry_alignment(project, registry_path=registry)
    issue_names = {row["issue"] for row in result["issues"]}

    assert result["time_policy_counts"] == {"vendor_publish_time": 1}
    assert any(
        issue.startswith("time_semantics_mismatch:vendor_publish_time:biz_date_col")
        for issue in issue_names
    )
    assert any(
        issue.startswith("time_semantics_mismatch:vendor_publish_time:field_roles.biz_date")
        for issue in issue_names
    )


def test_real_registry_keeps_biz_as_visible_date_and_ann_as_business_date() -> None:
    from quant_core.data.matrix.executor import MatrixBuildRegistry
    from quant_core.runtime.paths import matrix_registry_root

    data = MatrixBuildRegistry.load(matrix_registry_root())

    def find_build(contract_id: str) -> dict:
        for contract in data["contracts"]:
            if contract.get("id") == contract_id:
                build = contract.get("build")
                assert isinstance(build, dict)
                return build
        raise AssertionError(f"missing build contract {contract_id}")

    rq_fin = find_build("ricequant_financial_all_direct_fields")["fields_spec"]
    assert rq_fin["ann_date_col"] == "info_date"
    assert rq_fin["biz_date_col"] == "quarter"
    assert rq_fin["biz_date_is_quarter"] is True
    assert "ann_date_is_quarter" not in rq_fin

    gogoal = find_build("gogoal_consensus_by_year_direct_fields")["fields_spec"]
    assert gogoal["ann_date_col"] == "con_date"
    assert gogoal["biz_date_col"] == "con_year_date"

    policies = {
        policy["id"]: policy
        for policy in data["raw_alignment"]["time_semantics"]["dataset_policies"]
    }
    mysteel = policies["mysteel_publish_time_visible_timestamp"]["required_schema"]
    assert mysteel["ann_date_col"] == "publish_time"
    assert mysteel["biz_date_col"] == "date"
    assert mysteel["field_roles.ann_date"] == "publish_time"
    assert mysteel["field_roles.biz_date"] == "date"

    macro = policies["gild_macro_pub_date_primary_end_date_fallback"]["required_schema"]
    assert macro["ann_date_col"] == "pub_date"
    assert macro["biz_date_col"] == "end_date"
    assert macro["ann_date_fallback_col"] == "end_date"

    interval = policies["interval_effective_date_visible_assumption"]["required_schema"]
    assert interval["visibility_semantics"] == "effective_date_assumed_no_separate_announcement_date"
    assert "interval_classification_state" in interval["state_semantics"]
