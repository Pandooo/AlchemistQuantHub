"""Matrix audit utilities."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from quant_core.matrix import store
from quant_core.matrix.matrix_governance import (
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
            storage = self._storage_path(self.matrix_root, name)
            md = self.matrix_root / f"{name}.md"
            if is_temp_matrix_name(name):
                findings.append(
                    MatrixAuditFinding(
                        "P0",
                        "temp_name_in_base_matrix",
                        name,
                        str(storage),
                        "temp_* 命名不允许出现在 base matrix 根目录",
                    )
                )
            if self._storage_exists(self.matrix_root, name) and not md.exists():
                findings.append(
                    MatrixAuditFinding("P1", "missing_md", name, str(storage), "matrix parquet 缺少同名 .md")
                )
            if md.exists() and not self._storage_exists(self.matrix_root, name):
                findings.append(
                    MatrixAuditFinding("P2", "missing_parquet", name, str(md), "matrix .md 缺少同名 parquet")
                )
            # matrix 无类型区分: 不再校验 matrix_class 白名单 (已降级为惰性描述符)

        findings.extend(self._audit_layout(self.matrix_root))

        for name in sorted(temp_names):
            storage = self._storage_path(self.temp_matrix_root, name)
            md = self.temp_matrix_root / f"{name}.md"
            if not is_temp_matrix_name(name):
                findings.append(
                    MatrixAuditFinding(
                        "P1",
                        "base_name_in_temp_matrix",
                        name,
                        str(storage),
                        "temp_matrix 根目录只允许 temp_* 命名",
                    )
                )
            if self._storage_exists(self.temp_matrix_root, name) and not md.exists():
                findings.append(
                    MatrixAuditFinding("P1", "missing_temp_md", name, str(storage), "temp matrix 缺少同名 .md")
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

        findings.extend(self._audit_layout(self.temp_matrix_root))

        return MatrixAuditReport(
            matrix_root=str(self.matrix_root),
            temp_matrix_root=str(self.temp_matrix_root),
            matrix_count=self._storage_count(self.matrix_root),
            temp_matrix_count=self._storage_count(self.temp_matrix_root),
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

    def _audit_layout(self, root: Path) -> list[MatrixAuditFinding]:
        """目录式布局专项检查: 非法日文件名 / 构建-迁移残留目录 / 新旧布局并存。"""
        findings: list[MatrixAuditFinding] = []
        if not root.exists():
            return findings
        for name in store.list_matrices(root):
            matrix_dir = store.matrix_dir(root, name)
            for f in matrix_dir.iterdir():
                if not f.is_file() or f.name.startswith("_") or f.name.startswith("."):
                    continue  # `_`/`.` 开头为预留扩展位
                if not store.is_day_file(f) and not store.is_year_file(f):
                    findings.append(
                        MatrixAuditFinding(
                            "P2",
                            "illegal_data_file_name",
                            name,
                            str(f),
                            "matrix 目录内文件必须是 YYYY.parquet 年块或 YYYY-MM-DD.parquet 日文件 "
                            "(或 `_`/`.` 开头扩展位)",
                        )
                    )
            legacy = root / f"{name}.parquet"
            if legacy.exists():
                findings.append(
                    MatrixAuditFinding(
                        "P2",
                        "dual_layout_residue",
                        name,
                        str(legacy),
                        "目录式 matrix 与同名旧单文件并存 (迁移未收尾), 请删除旧单文件",
                    )
                )
        for child in root.iterdir():
            if child.is_dir() and (
                child.name.endswith(store.BUILDING_SUFFIX) or child.name.endswith(".__migrating__")
            ):
                findings.append(
                    MatrixAuditFinding(
                        "P2",
                        "building_dir_residue",
                        child.name,
                        str(child),
                        "构建/迁移暂存目录残留 (__building__/__migrating__), 请确认后清理",
                    )
                )
        return findings

    @staticmethod
    def _storage_exists(root: Path, name: str) -> bool:
        """目录式 (新) 或旧单文件 (迁移窗口) 任一存在。"""
        return store.exists(store.matrix_dir(root, name)) or (root / f"{name}.parquet").exists()

    @staticmethod
    def _storage_path(root: Path, name: str) -> Path:
        """展示用存储路径: 目录式优先, 否则旧单文件路径。"""
        matrix_dir = store.matrix_dir(root, name)
        if store.exists(matrix_dir):
            return matrix_dir
        return root / f"{name}.parquet"

    @staticmethod
    def _storage_count(root: Path) -> int:
        if not root.exists():
            return 0
        names = set(store.list_matrices(root))
        names.update(p.stem for p in root.glob("*.parquet"))  # 迁移窗口 legacy
        return len(names)

    @staticmethod
    def _stems(root: Path) -> set[str]:
        if not root.exists():
            return set()
        stems = set(store.list_matrices(root))
        stems |= {p.stem for p in root.glob("*.parquet")}  # 迁移窗口 legacy
        stems |= {p.stem for p in root.glob("*.md")}
        return {stem for stem in stems if stem not in _DOC_STEMS}


