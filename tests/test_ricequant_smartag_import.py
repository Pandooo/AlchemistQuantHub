"""Smartag 新闻舆情 raw 导入合同测试。"""

from __future__ import annotations

import tarfile
import zipfile
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from data.pipeline.sources.ricequant.smartag_import import (
    SmartagImporter,
    load_smartag_config,
    normalize_column,
)


def _importer(tmp_path: Path, monkeypatch) -> SmartagImporter:
    importer = SmartagImporter(
        load_smartag_config(),
        raw_root=tmp_path / ".data/raw/ricequant",
        chunk_size=2,
    )
    monkeypatch.setattr(importer, "_register_table", lambda *_args, **_kwargs: None)
    return importer


def test_normalize_smartag_camel_case_fields():
    assert normalize_column("newsTitle_cn") == "news_title_cn"
    assert normalize_column("ItemExtId") == "item_ext_id"
    assert normalize_column("PersonCode") == "person_code"
    assert normalize_column("\ufeffRelevance") == "relevance"


def test_import_dictionary_is_partitioned_and_idempotent(tmp_path: Path, monkeypatch):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "concept_dictionary.csv").write_text(
        "operation;concept_code;concept_name;concept_name_en;concept_id;"
        "inclusion_date;def;create_time;update_time\n"
        "A;CP0001;水利工程;Water;1;2019-01-17;定义;"
        "2019-01-17 15:20:28;2020-05-20 10:12:03\n"
        "U;CP0001;水利工程;Water;1;2019-01-17;新定义;"
        "2019-01-17 15:20:28;2021-01-01 00:00:00\n",
        encoding="utf-8",
    )
    importer = _importer(tmp_path, monkeypatch)

    first = importer.import_directory(
        incoming,
        capture_ts="2026-07-31T08:00:00Z",
    )
    assert first["recognized_files"] == 1
    assert first["data_counts"] == {
        "news_info_files": 0,
        "news_info_rows": 0,
        "label_files": 0,
        "label_rows": 0,
        "dictionary_files": 1,
        "dictionary_rows": 2,
        "news_payload_ready": False,
    }
    assert first["results"][0]["operation_counts"] == {"A": 1, "U": 1, "D": 0}
    assert first["results"][0]["partitions"] == [2020, 2021]

    raw_dir = importer.group_root / "concept_dictionary"
    frame = pd.concat(
        [pd.read_parquet(raw_dir / "2020.parquet"), pd.read_parquet(raw_dir / "2021.parquet")],
        ignore_index=True,
    )
    assert len(frame) == 2
    assert set(("source_file_sha256", "source_row_number")).issubset(frame.columns)
    assert (importer.group_root / "INDEX.md").exists()
    assert (raw_dir / "README.md").exists()
    index_text = (importer.group_root / "INDEX.md").read_text(encoding="utf-8")
    assert "新闻主体：0 个文件 / 0 行" in index_text
    assert "辅助字典：1 个文件 / 2 行；不计入新闻量" in index_text

    second = importer.import_directory(incoming)
    assert second["results"][0]["status"] == "skipped_already_imported"
    assert len(pd.read_parquet(raw_dir / "2020.parquet")) == 1

    forced = importer.import_directory(incoming, force=True)
    assert forced["results"][0]["status"] == "success"
    assert len(pd.read_parquet(raw_dir / "2020.parquet")) == 1


def test_news_aud_events_are_not_collapsed_and_pit_violation_is_reported(
    tmp_path: Path,
    monkeypatch,
):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "news_info_202401.csv").write_text(
        "operation;newsTitle;newsTitle_cn;newsId;newsTs;newsOriginalTs;"
        "newsUrl;newsSource;newsSummary;whitelistFlag;newsExtId;"
        "emotionIndicator;emotionWeight;emotionDetail\n"
        "A;Title;标题;42;2024-01-01 10:00:00;2024-01-01 09:00:00;"
        "https://example/a;来源;摘要;1;ext;0;0.5;{}\n"
        "U;Title2;标题2;42;2024-01-01 11:00:00;2024-01-01 09:00:00;"
        "https://example/a;来源;新摘要;1;ext;1;0.7;{}\n"
        "D;;;42;2024-01-01 12:00:00;2024-01-01 13:00:00;"
        ";;;;;2;0.9;{}\n",
        encoding="utf-8",
    )
    importer = _importer(tmp_path, monkeypatch)

    result = importer.import_directory(incoming)
    item = result["results"][0]
    assert result["data_counts"]["news_info_rows"] == 3
    assert result["data_counts"]["news_payload_ready"] is True
    assert item["operation_counts"] == {"A": 1, "U": 1, "D": 1}
    assert item["pit_violation_count"] == 1

    frame = pd.read_parquet(importer.group_root / "news_info" / "2024.parquet")
    assert frame["operation"].tolist() == ["A", "U", "D"]
    assert frame["news_id"].astype(str).tolist() == ["42", "42", "42"]
    assert frame["news_title_cn"].tolist()[:2] == ["标题", "标题2"]


def test_single_member_news_zip_streams_without_manual_extraction(
    tmp_path: Path,
    monkeypatch,
):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    archive_path = incoming / "news_info.zip"
    payload = (
        "operation;newstitle;newstitle_cn;newsid;newsts;newsoriginalts;"
        "newsurl;newssource;newssummary;whitelistflag;newsextid;"
        "emotionindicator;emotionweight;emotiondetail\n"
        "A;Title;标题;42;2024-01-01 10:00:00;2024-01-01 09:00:00;"
        "https://example/a;来源;摘要;1;ext;0;0.5;{}\n"
    )
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("news_info.csv", payload)
    importer = _importer(tmp_path, monkeypatch)

    result = importer.import_directory(incoming)

    assert result["recognized_files"] == 1
    assert result["results"][0]["rows"] == 1
    frame = pd.read_parquet(
        importer.group_root / "news_info" / "2024.parquet"
    )
    assert "news_title_cn" in frame.columns
    assert "newstitle_cn" not in frame.columns
    assert frame.iloc[0]["source_file_name"] == "news_info.zip"
    assert frame.iloc[0]["source_path_rel"] == "news_info.zip"


def test_monthly_tar_import_extracts_one_archive_and_preserves_provenance(
    tmp_path: Path,
    monkeypatch,
):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    payload = (
        "operation;newstitle;newstitle_cn;newsid;newsts;newsoriginalts;"
        "newsurl;newssource;newssummary;whitelistflag;newsextid;"
        "emotionindicator;emotionweight;emotiondetail\n"
        "A;Title;标题;42;2024-06-30 10:00:00;2024-06-30 09:00:00;"
        "https://example/a;来源;摘要;1;ext;0;0.5;{}\n"
    )
    zip_buffer = BytesIO()
    with zipfile.ZipFile(
        zip_buffer,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr("news_info.csv", payload)
    zip_payload = zip_buffer.getvalue()
    tar_path = incoming / "20240701.tar"
    with tarfile.open(tar_path, "w") as archive:
        info = tarfile.TarInfo("20240701/news_info.zip")
        info.size = len(zip_payload)
        archive.addfile(info, BytesIO(zip_payload))
        marker = b"ready\n"
        ready_info = tarfile.TarInfo(
            "20240701/202406010000-202407010000.ready"
        )
        ready_info.size = len(marker)
        archive.addfile(ready_info, BytesIO(marker))

    importer = _importer(tmp_path, monkeypatch)
    first = importer.import_tar_directory(incoming)

    assert first["recognized_archives"] == 1
    assert first["recognized_files"] == 1
    assert first["results"][0]["rows"] == 1
    assert first["results"][0]["partition_min"] == "2024-06-30T10:00:00"
    assert first["results"][0]["partition_max"] == "2024-06-30T10:00:00"
    frame = pd.read_parquet(
        importer.group_root / "news_info" / "2024.parquet"
    )
    assert frame.iloc[0]["source_file_name"] == "news_info.zip"
    assert frame.iloc[0]["source_path_rel"] == (
        "20240701.tar/20240701/news_info.zip"
    )

    second = importer.import_tar_directory(incoming)
    assert second["results"][0]["status"] == "skipped_already_imported"
    assert second["results"][0]["partition_min"] == "2024-06-30T10:00:00"
    assert len(
        pd.read_parquet(importer.group_root / "news_info" / "2024.parquet")
    ) == 1


def test_monthly_tar_import_rejects_path_traversal(tmp_path: Path, monkeypatch):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    tar_path = incoming / "bad.tar"
    with tarfile.open(tar_path, "w") as archive:
        info = tarfile.TarInfo("../news_info.zip")
        info.size = 1
        archive.addfile(info, BytesIO(b"x"))

    importer = _importer(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="不安全成员路径"):
        importer.import_tar_directory(incoming)


def test_import_preserves_vendor_literal_none_in_required_string(
    tmp_path: Path,
    monkeypatch,
):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "news_company_label.csv").write_text(
        "operation;stockcode;companyid;chinesename;englishname;newsid;"
        "newsts;relevance;itemrelevancetype;emotionindicator;"
        "emotionweight;emotiondetail\n"
        "A;csf;None;北京市电力公司;;2475142;"
        "2014-01-07T08:53:12+0800;0.0143;;0;0.62;{}\n",
        encoding="utf-8",
    )
    importer = _importer(tmp_path, monkeypatch)

    result = importer.import_directory(incoming)

    assert result["results"][0]["rows"] == 1
    frame = pd.read_parquet(
        importer.group_root / "news_company_label" / "2014.parquet"
    )
    assert frame.iloc[0]["company_id"] == "None"
    assert pd.isna(frame.iloc[0]["item_relevance_type"])


def test_dry_run_validates_without_creating_raw_structure(tmp_path: Path, monkeypatch):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "region_dictionary.csv").write_text(
        "operation;region_code;region_name;region_name_en;region_level;"
        "parent_code;ancestors;external_code;create_time;update_time\n"
        "A;CN;中国;China;1;;;;2020-01-01 00:00:00;2020-01-01 00:00:00\n",
        encoding="utf-8",
    )
    importer = _importer(tmp_path, monkeypatch)

    result = importer.import_directory(incoming, dry_run=True)
    assert result["results"][0]["status"] == "validated"
    assert not importer.group_root.exists()
