from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from urllib.error import HTTPError

import pandas as pd
import pytest

from agent.skills.data.mkt.scripts import mac_static_export, mkt_import


def test_replay_inventory_only_keeps_canonical_references() -> None:
    article = pd.DataFrame(
        [
            {
                "document_id": "mac:article:1",
                "content_html": '<img src="static/image/article.png">',
                "body_html": "",
            }
        ]
    )
    report = pd.DataFrame(
        [
            {
                "document_id": "mac:report:2",
                "content_html": '<img src="static/image/report.svg">',
                "body_html": "",
            }
        ]
    )
    chart = pd.DataFrame(
        [
            {
                "v_id": "000000000000101",
                "dataset_chart_id": "000000000000101",
                "dataset_chart_type": "chart_custom",
                "dataset_document_ids_json": '["mac:report:2"]',
                "dataset_document_ref_count": 1,
            },
            {
                "v_id": "000000000000102",
                "dataset_chart_id": "000000000000102",
                "dataset_chart_type": "chart_custom",
                "dataset_document_ids_json": "[]",
                "dataset_document_ref_count": 0,
            },
        ]
    )
    image = pd.DataFrame(
        [
            {
                "v_id": "000000000000201",
                "v_path": "static/image/linked-no-extension",
                "dataset_document_ids_json": '["mac:report:2"]',
                "dataset_document_ref_count": 1,
            },
            {
                "v_id": "000000000000202",
                "v_path": "static/attachment/unlinked.pdf",
                "dataset_document_ids_json": "[]",
                "dataset_document_ref_count": 0,
            },
        ]
    )

    inventory = mac_static_export.build_static_asset_inventory(
        article,
        chart,
        image,
        report=report,
        referenced_only=True,
    )

    assert len(inventory) == 4
    assert inventory["replay_required"].all()
    assert not inventory["object_key"].str.contains(
        "unlinked", regex=False
    ).any()
    assert inventory["reference_kinds_json"].str.contains(
        "report_img", regex=False
    ).any()
    linked = inventory.loc[
        inventory["object_key"].eq("static/image/linked-no-extension")
    ].iloc[0]
    assert linked["document_ids_json"] == '["mac:report:2"]'


def test_mac_static_export_package_and_import_roundtrip(
    tmp_path: Path,
    monkeypatch,
) -> None:
    payload = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
    inventory = mac_static_export.build_static_asset_inventory(
        pd.DataFrame(
            [
                {
                    "document_id": "mac:article:000000000029942",
                    "content_html": (
                        '<img src="static/image/chart/cover/'
                        'cover_chart_200000178457_0.png">'
                    ),
                    "body_html": "",
                }
            ]
        ),
        pd.DataFrame([{"v_id": "000200000178457"}]),
    )
    assert len(inventory) == 1
    inventory_path = tmp_path / "static_asset_inventory.parquet"
    inventory.to_parquet(inventory_path, index=False)

    calls: list[str] = []

    def fake_download(url: str, **_kwargs):
        calls.append(url)
        return payload, "image/svg+xml", url

    monkeypatch.setattr(
        mac_static_export,
        "_download_url",
        fake_download,
    )
    work_dir = tmp_path / "work"
    records = mac_static_export.run_export(
        inventory_path=inventory_path,
        work_dir=work_dir,
        endpoint="http://10.71.10.43:9000",
        include_external=False,
        source_scopes={"internal"},
        workers=1,
        attempts=1,
        timeout_seconds=1,
        max_image_mb=1,
        use_proxy=False,
        limit=None,
    )
    assert records["export_status"].tolist() == ["success_svg_variant"]
    assert calls == [
        "http://10.71.10.43:9000/software/static/image/chart/cover/"
        "cover_chart_200000178457_0.svg"
    ]

    packages, manifest = mac_static_export.package_export(
        inventory_path=inventory_path,
        work_dir=work_dir,
        output_dir=tmp_path / "packages",
        max_package_mb=48,
        include_base64=True,
    )
    assert manifest["package_kind"] == "mac_static"
    assert manifest["unique_object_count"] == 1
    assert (work_dir / "payloads.jsonl.gz").is_file()
    extracted = mkt_import.extract(packages[0], tmp_path / "extract")
    imported_manifest = mkt_import.verify_manifest(extracted)
    assert imported_manifest is not None

    static_root = tmp_path / "installed-static"
    index_path = mkt_import.install_mac_static_package(
        extracted,
        static_root,
        imported_manifest,
    )
    index = pd.read_parquet(index_path)
    assert len(index) == 1
    relative = index.iloc[0]["local_relative_path"]
    assert relative == (
        "software/static/image/chart/cover/"
        "cover_chart_200000178457_0.svg"
    )
    installed = static_root / relative
    assert installed.read_bytes() == payload
    assert index.iloc[0]["sha256"] == hashlib.sha256(payload).hexdigest()
    base64_snapshots = list((static_root / "base64").glob("*.jsonl.gz"))
    assert len(base64_snapshots) == 1
    audit_snapshots = list(
        (static_root / "manifests").glob("asset_records__*.parquet")
    )
    assert len(audit_snapshots) == 1
    assert len(pd.read_parquet(audit_snapshots[0])) == 1


def test_mac_static_import_rejects_unindexed_object_path(
    tmp_path: Path,
) -> None:
    static_root = tmp_path / "static"
    destination = mkt_import._safe_static_path(
        static_root,
        "software/static/image/example.svg",
    )
    assert destination == (
        static_root / "software/static/image/example.svg"
    )
    try:
        mkt_import._safe_static_path(static_root, "../secret.svg")
    except ValueError:
        pass
    else:
        raise AssertionError("路径穿越必须被拒绝")


def test_mac_static_fetches_internal_http_but_skips_external(
    tmp_path: Path,
    monkeypatch,
) -> None:
    payload = b"\x89PNG\r\n\x1a\ninternal-image"
    internal_url = "http://172.16.238.20:9090/static/image/a.png"
    locator = mac_static_export.classify_static_reference(internal_url)
    request_id = hashlib.sha256(
        locator["canonical_locator"].encode("utf-8")
    ).hexdigest()
    record = {**locator, "request_id": request_id}

    monkeypatch.setattr(
        mac_static_export,
        "_download_url",
        lambda url, **_kwargs: (payload, "image/png", url),
    )
    result = mac_static_export._fetch_one(
        record,
        work_dir=tmp_path,
        endpoint="http://10.71.10.43:9000",
        include_external=False,
        timeout_seconds=1,
        max_bytes=1024,
        attempts=1,
        use_proxy=False,
    )
    assert result["status"] == "success"
    assert result["local_relative_path"] == (
        f"http/{request_id}/asset.png"
    )
    assert (
        tmp_path / "assets" / result["local_relative_path"]
    ).read_bytes() == payload

    external = mac_static_export.classify_static_reference(
        "https://example.com/public.png"
    )
    skipped = mac_static_export._fetch_one(
        {**external, "request_id": "external"},
        work_dir=tmp_path,
        endpoint="http://10.71.10.43:9000",
        include_external=False,
        timeout_seconds=1,
        max_bytes=1024,
        attempts=1,
        use_proxy=False,
    )
    assert skipped["status"] == "skipped_external"


def test_mac_static_source_scope_external_does_not_fetch_internal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    inventory = mac_static_export.build_static_asset_inventory(
        pd.DataFrame(
            [
                {
                    "document_id": "mac:article:scope",
                    "content_html": (
                        '<img src="https://example.com/public.png">'
                        '<img src="static/image/private.png">'
                    ),
                    "body_html": "",
                }
            ]
        ),
        pd.DataFrame(columns=["v_id"]),
    )
    inventory_path = tmp_path / "inventory.parquet"
    inventory.to_parquet(inventory_path, index=False)
    calls: list[str] = []

    def fake_download(url: str, **_kwargs):
        calls.append(url)
        return b"\x89PNG\r\n\x1a\nexternal", "image/png", url

    monkeypatch.setattr(mac_static_export, "_download_url", fake_download)
    records = mac_static_export.run_export(
        inventory_path=inventory_path,
        work_dir=tmp_path / "work",
        endpoint="http://10.71.10.43:9000",
        include_external=True,
        source_scopes={"external"},
        workers=1,
        attempts=1,
        timeout_seconds=1,
        max_image_mb=1,
        use_proxy=False,
        limit=None,
    )

    assert records["source_scope"].tolist() == ["external"]
    assert calls == ["https://example.com/public.png"]


def test_mac_static_request_url_percent_encodes_unicode_path() -> None:
    source = (
        "http://172.16.238.20:9090/static/中文 图表.png"
        "?name=市场 情绪&existing=%E5%B7%B2%E7%BC%96%E7%A0%81#preview"
    )

    assert mac_static_export._request_url(source) == (
        "http://172.16.238.20:9090/static/"
        "%E4%B8%AD%E6%96%87%20%E5%9B%BE%E8%A1%A8.png"
        "?name=%E5%B8%82%E5%9C%BA%20%E6%83%85%E7%BB%AA"
        "&existing=%E5%B7%B2%E7%BC%96%E7%A0%81"
    )


def test_mac_static_export_excludes_legacy_inventory_by_request_id(
    tmp_path: Path,
    monkeypatch,
) -> None:
    inventory = mac_static_export.build_static_asset_inventory(
        pd.DataFrame(
            [
                {
                    "document_id": "mac:article:delta",
                    "content_html": (
                        '<img src="static/image/already-running.png">'
                        '<img src="static/image/new-image.png">'
                    ),
                    "body_html": "",
                }
            ]
        ),
        pd.DataFrame(columns=["v_id"]),
    )
    inventory_path = tmp_path / "inventory-v2.parquet"
    inventory.to_parquet(inventory_path, index=False)
    legacy = inventory.loc[
        inventory["object_key"].eq("static/image/already-running.png"),
        ["request_id"],
    ]
    legacy_path = tmp_path / "inventory-legacy.parquet"
    legacy.to_parquet(legacy_path, index=False)

    selected, audit = mac_static_export.select_export_inventory(
        inventory_path,
        source_scopes={"internal"},
        exclude_inventory_paths=[legacy_path],
    )
    assert selected["object_key"].tolist() == ["static/image/new-image.png"]
    assert audit["input_rows"] == 2
    assert audit["scope_rows"] == 2
    assert audit["overlap_rows"] == 1
    assert audit["selected_rows"] == 1

    calls: list[str] = []

    def fake_download(url: str, **_kwargs):
        calls.append(url)
        return b"\x89PNG\r\n\x1a\nnew", "image/png", url

    monkeypatch.setattr(mac_static_export, "_download_url", fake_download)
    work_dir = tmp_path / "delta-work"
    records = mac_static_export.run_export(
        inventory_path=inventory_path,
        exclude_inventory_paths=[legacy_path],
        work_dir=work_dir,
        endpoint="http://10.71.10.43:9000",
        include_external=False,
        source_scopes={"internal"},
        workers=1,
        attempts=1,
        timeout_seconds=1,
        max_image_mb=1,
        use_proxy=False,
        limit=None,
    )
    assert records["object_key"].tolist() == ["static/image/new-image.png"]
    assert len(calls) == 1
    selection_audit = pd.read_json(
        work_dir / "selection_audit.json",
        typ="series",
    )
    assert selection_audit["overlap_rows"] == 1
    assert selection_audit["selected_rows"] == 1


def test_mac_static_export_interrupt_resets_running_to_pending(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    inventory = mac_static_export.build_static_asset_inventory(
        pd.DataFrame(
            [
                {
                    "document_id": "mac:article:interrupt",
                    "content_html": (
                        '<img src="static/image/interrupt-test.png">'
                    ),
                    "body_html": "",
                }
            ]
        ),
        pd.DataFrame(columns=["v_id"]),
    )
    inventory_path = tmp_path / "inventory.parquet"
    inventory.to_parquet(inventory_path, index=False)
    work_dir = tmp_path / "work"

    def fake_fetch(_record, *, cancel_event, **_kwargs):
        cancel_event.wait(2)
        return {"status": "cancelled", "error": "interrupted"}

    def interrupt_wait(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(mac_static_export, "_fetch_one", fake_fetch)
    monkeypatch.setattr(mac_static_export, "wait", interrupt_wait)

    with pytest.raises(KeyboardInterrupt):
        mac_static_export.run_export(
            inventory_path=inventory_path,
            work_dir=work_dir,
            endpoint="http://10.71.10.43:9000",
            include_external=False,
            source_scopes={"internal"},
            workers=1,
            attempts=1,
            timeout_seconds=1,
            max_image_mb=1,
            use_proxy=False,
            limit=None,
        )

    with sqlite3.connect(work_dir / "state.sqlite") as state:
        statuses = [
            row[0]
            for row in state.execute(
                "SELECT status FROM requests ORDER BY request_id"
            )
        ]
    assert statuses == ["pending"]
    output = capsys.readouterr().out
    assert "[下载] 待处理: 1" in output
    assert "[中断]" in output


def test_mac_static_png_falls_back_after_missing_svg(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = (
        "http://pmsweb.southernfund.com:8080/"
        "pms-web/commonagent/minio/software/static/image/page.png"
    )
    locator = mac_static_export.classify_static_reference(source)
    assert locator["canonical_locator"] == (
        "minio://software/static/image/page.png"
    )
    calls: list[str] = []
    payload = b"\x89PNG\r\n\x1a\npng"

    def fake_download(url: str, **_kwargs):
        calls.append(url)
        if url.endswith(".svg"):
            raise HTTPError(url, 404, "not found", None, None)
        return payload, "image/png", url

    monkeypatch.setattr(mac_static_export, "_download_url", fake_download)
    result = mac_static_export._fetch_one(
        {
            **locator,
            "request_id": hashlib.sha256(
                locator["canonical_locator"].encode("utf-8")
            ).hexdigest(),
        },
        work_dir=tmp_path,
        endpoint="http://10.71.10.43:9000",
        include_external=False,
        timeout_seconds=1,
        max_bytes=1024,
        attempts=1,
        use_proxy=False,
    )
    assert calls == [
        "http://10.71.10.43:9000/software/static/image/page.svg",
        "http://10.71.10.43:9000/software/static/image/page.png",
    ]
    assert result["status"] == "success"
    assert result["resolved_object_key"] == "static/image/page.png"
    assert result["local_relative_path"] == (
        "software/static/image/page.png"
    )
