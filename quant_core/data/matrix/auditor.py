"""Matrix audit utilities."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from quant_core.data.adapter.matrix_governance import (
    BASE_MATRIX_CLASSES,
    default_temp_matrix_root,
    is_temp_matrix_name,
    parse_temp_matrix_metadata,
)

_DOC_STEMS = {"README", "CATALOG", "catalog"}


@dataclass(frozen=True)
class MatrixAuditFinding:
    severity: str
    code: str
    asset: str
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class MatrixAuditReport:
    matrix_root: str
    temp_matrix_root: str
    matrix_count: int
    temp_matrix_count: int
    findings: tuple[MatrixAuditFinding, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return not any(f.severity in {"P0", "P1"} for f in self.findings)

    def to_dict(self) -> dict[str, object]:
        return {
            "matrix_root": self.matrix_root,
            "temp_matrix_root": self.temp_matrix_root,
            "matrix_count": self.matrix_count,
            "temp_matrix_count": self.temp_matrix_count,
            "ok": self.ok,
            "findings": [finding.to_dict() for finding in self.findings],
        }


class MatrixAuditor:
    """Audit matrix/temp_matrix roots and optional source access patterns."""

    def __init__(
        self,
        matrix_root: str | Path = ".data/matrix",
        *,
        temp_matrix_root: str | Path | None = None,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.temp_matrix_root = (
            Path(temp_matrix_root)
            if temp_matrix_root is not None
            else default_temp_matrix_root(self.matrix_root)
        )

    def audit_roots(self) -> MatrixAuditReport:
        findings: list[MatrixAuditFinding] = []
        matrix_names = self._stems(self.matrix_root)
        temp_names = self._stems(self.temp_matrix_root)

        for name in sorted(matrix_names):
            parquet = self.matrix_root / f"{name}.parquet"
            md = self.matrix_root / f"{name}.md"
            if is_temp_matrix_name(name):
                findings.append(
                    MatrixAuditFinding(
                        "P0",
                        "temp_name_in_base_matrix",
                        name,
                        str(parquet),
                        "temp_* 命名不允许出现在 base matrix 根目录",
                    )
                )
            if parquet.exists() and not md.exists():
                findings.append(
                    MatrixAuditFinding("P1", "missing_md", name, str(parquet), "matrix parquet 缺少同名 .md")
                )
            if md.exists() and not parquet.exists():
                findings.append(
                    MatrixAuditFinding("P2", "missing_parquet", name, str(md), "matrix .md 缺少同名 parquet")
                )
            matrix_class = _read_matrix_class(md)
            if matrix_class and matrix_class not in BASE_MATRIX_CLASSES:
                findings.append(
                    MatrixAuditFinding(
                        "P1",
                        "invalid_base_matrix_class",
                        name,
                        str(md),
                        f"base matrix 只允许 {sorted(BASE_MATRIX_CLASSES)}, 当前为 {matrix_class}",
                    )
                )

        for name in sorted(temp_names):
            parquet = self.temp_matrix_root / f"{name}.parquet"
            md = self.temp_matrix_root / f"{name}.md"
            if not is_temp_matrix_name(name):
                findings.append(
                    MatrixAuditFinding(
                        "P1",
                        "base_name_in_temp_matrix",
                        name,
                        str(parquet),
                        "temp_matrix 根目录只允许 temp_* 命名",
                    )
                )
            if parquet.exists() and not md.exists():
                findings.append(
                    MatrixAuditFinding("P1", "missing_temp_md", name, str(parquet), "temp matrix 缺少同名 .md")
                )
            if md.exists():
                metadata = parse_temp_matrix_metadata(name, md)
                if not metadata.raw_payload:
                    findings.append(
                        MatrixAuditFinding(
                            "P2",
                            "temp_metadata_missing",
                            name,
                            str(md),
                            "temp matrix 需要在 frontmatter 写 temp_matrix.owner_code/rebuild_hint",
                        )
                    )
                else:
                    if not metadata.raw_payload.get("owner_code") or metadata.owner_code == "unknown":
                        findings.append(
                            MatrixAuditFinding(
                                "P2",
                                "temp_owner_missing",
                                name,
                                str(md),
                                "temp matrix owner_code 必须来自 metadata/frontmatter, 不从语义化文件名推断",
                            )
                        )
                    if not (
                        metadata.raw_payload.get("rebuild_hint")
                        or metadata.raw_payload.get("rebuild_command")
                    ):
                        findings.append(
                            MatrixAuditFinding(
                                "P2",
                                "temp_rebuild_hint_missing",
                                name,
                                str(md),
                                "temp matrix rebuild command/hint 必须来自 metadata/frontmatter",
                            )
                        )

        return MatrixAuditReport(
            matrix_root=str(self.matrix_root),
            temp_matrix_root=str(self.temp_matrix_root),
            matrix_count=len([p for p in self.matrix_root.glob("*.parquet")]) if self.matrix_root.exists() else 0,
            temp_matrix_count=len([p for p in self.temp_matrix_root.glob("*.parquet")])
            if self.temp_matrix_root.exists()
            else 0,
            findings=tuple(findings),
        )

    def audit_access_patterns(self, repo_root: str | Path = ".") -> tuple[MatrixAuditFinding, ...]:
        """Find direct matrix/temp_matrix parquet path access in Python source."""
        root = Path(repo_root)
        findings: list[MatrixAuditFinding] = []
        skip_parts = {".git", ".venv", ".data", "node_modules", "__pycache__", "logs"}
        patterns = (".data/matrix", ".data/temp_matrix")
        for path in root.rglob("*.py"):
            if skip_parts.intersection(path.parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(text.splitlines(), start=1):
                if any(pattern in line for pattern in patterns):
                    findings.append(
                        MatrixAuditFinding(
                            "P2",
                            "direct_matrix_path_reference",
                            path.name,
                            f"{path}:{lineno}",
                            line.strip(),
                        )
                    )
        return tuple(findings)

    @staticmethod
    def _stems(root: Path) -> set[str]:
        if not root.exists():
            return set()
        stems = {p.stem for p in root.glob("*.parquet")} | {p.stem for p in root.glob("*.md")}
        return {stem for stem in stems if stem not in _DOC_STEMS}


def _read_matrix_class(md_path: Path) -> str | None:
    if not md_path.exists():
        return None
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- matrix 类型:"):
            return stripped.split(":", 1)[1].strip()
        if stripped.startswith("matrix_class:"):
            return stripped.split(":", 1)[1].strip()
    return None
