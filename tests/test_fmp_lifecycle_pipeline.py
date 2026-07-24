"""FMP SEC lifecycle raw pipeline 的分页、中继与正式门禁回归。"""

from __future__ import annotations

import hashlib
import json
import urllib.error
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml
from click.testing import CliRunner

from data.pipeline.sources.fmp.cli import cli
from data.pipeline.sources.fmp.fetcher import (
    FetchResult,
    FmpFetcher,
    _audit_direct_sec_document,
    _resolve_sec_primary_document_from_index,
    fetch_sec_submission_bytes,
)
from data.pipeline.sources.fmp.lifecycle import (
    PARSER_AUDIT_FIELDS,
    REVIEW_AUDIT_FIELDS,
    SecLifecycleEvent,
)
from data.pipeline.sources.fmp.pipeline import FmpPipeline
from data.pipeline.sources.fmp.storage import FmpStorage

PARSER_FIELDS = list(SecLifecycleEvent.__dataclass_fields__)


def _config(*, end_date: str = "2026-07-16") -> dict[str, Any]:
    return {
        "source_name": "fmp",
        "cache_root": "fmp",
        "defaults": {
            "start_year": 2005,
            "date_col": "date",
            "dedup_keys": ["symbol", "date"],
        },
        "update": {"overlap_days": 5},
        "datasets": {
            "us_acs_info": {
                "mode": "snapshot",
                "dedup_keys": ["symbol"],
                "storage_filename": "snapshot.parquet",
            },
            "us_acs_lifecycle_event": {
                "mode": "sec_lifecycle",
                "endpoint": "sec-filings-search/symbol",
                "depends_on": ["us_acs_info"],
                "universe_dataset": "us_acs_info",
                "universe_filename": "snapshot.parquet",
                "start_date": "2010-01-01",
                "end_date": end_date,
                "date_col": "ann_date",
                "dedup_keys": ["symbol", "source_accession", "event_type"],
                "explicit_candidates": ["HGEN", "GMBLZ"],
                "required_symbols": ["HGEN", "GMBLZ"],
                "required_candidate_statuses": {
                    "HGEN": "exit_candidate",
                    "GMBLZ": "non_common",
                },
                "candidate_discovery": {
                    "static_delisted_date": True,
                    "provider_name": True,
                    "five_letter_symbol": True,
                },
                "selector_version": "sec-lifecycle-selector-v2",
                "document_url_resolver_version": "sec-filing-index-primary-v2",
                "discovery_anchor_pre_days": 366,
                "discovery_anchor_post_days": 91,
                "k_anchor_pre_days": 183,
                "k_anchor_post_days": 31,
                "k_pre_per_anchor": 2,
                "k_post_per_anchor": 1,
                "status_filings_max": 2,
                "k_filings_max": 3,
                "identity_filings_max": 2,
                "identity_recent_days": 800,
                "required_discovery_anchors": {"HGEN": "2023-07-26"},
                "required_accessions": {
                    "HGEN": ["0001214659-23-009927"],
                },
                "required_external_sec_filings": {
                    "GMBLZ": [
                        {
                            "symbol": "GMBLZ",
                            "cik": "1451448",
                            "filingDate": "2021-02-16",
                            "acceptedDate": "2021-02-16 16:15:00",
                            "formType": "10-K",
                            "accessionNumber": "0001493152-21-003846",
                            "finalLink": (
                                "https://www.sec.gov/Archives/edgar/data/1451448/"
                                "000149315221003846/0001493152-21-003846.txt"
                            ),
                        }
                    ],
                },
                "lifecycle_forms": [
                    "8-K",
                    "8-K/A",
                    "6-K",
                    "6-K/A",
                    "25",
                    "25-NSE",
                ],
                "identity_forms": [
                    "10-K",
                    "10-K/A",
                    "20-F",
                    "20-F/A",
                    "S-1",
                    "S-1/A",
                    "424B4",
                ],
                "identity_filings_per_form": 1,
                "filing_page_limit": 1000,
                "filing_max_pages": 50,
                "symbol_workers": 1,
                "sleep": 0,
                "sec_sleep": 0,
                "sec_min_request_interval": 0.125,
                "sec_user_agent_env": "SEC_USER_AGENT",
                "sec_max_retries": 1,
                "sec_timeout": 5,
                "sec_max_bytes": 1024 * 1024,
                "source_bytes_dir": "source_bytes",
                "emit_fetch_manifest": True,
                "progress_contract": True,
                "allow_empty_symbols": True,
                "require_complete_universe": True,
                "required_raw_fields": [
                    *PARSER_FIELDS,
                    *PARSER_AUDIT_FIELDS,
                    *REVIEW_AUDIT_FIELDS,
                ],
                "review_ledger_filename": "review_ledger.jsonl",
            },
        },
    }


def _write_info(cache_root: Path, *, include_extra: bool = False) -> None:
    rows = [
        {
            "symbol": "HGEN",
            "companyName": "Humanigen, Inc.",
            "exchangeShortName": "NASDAQ",
            "delistedDate": "2023-07-26",
        },
        {
            "symbol": "GMBLZ",
            "companyName": "Esports Entertainment Group Common Stock Purchase Warrant",
            "exchangeShortName": "NASDAQ",
            "delistedDate": None,
        },
    ]
    if include_extra:
        rows.extend(
            [
                {
                    "symbol": "ABCDZ",
                    "companyName": "Ordinary Issuer",
                    "exchangeShortName": "NASDAQ",
                    "delistedDate": None,
                },
                {
                    "symbol": "ABCD",
                    "companyName": "Ordinary Issuer",
                    "exchangeShortName": "NYSE",
                    "delistedDate": None,
                },
            ]
        )
    info_dir = cache_root / "us_acs_info"
    info_dir.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(info_dir / "snapshot.parquet", index=False)


def _filing(symbol: str) -> dict[str, Any]:
    if symbol == "HGEN":
        return {
            "symbol": "HGEN",
            "cik": "1580063",
            "filingDate": "2023-07-25",
            "acceptedDate": "2023-07-24 21:25:22",
            "formType": "8-K",
            "finalLink": (
                "https://www.sec.gov/Archives/edgar/data/1580063/000121465923009927/0001214659-23-009927.txt"
            ),
            "securityTitle": "Common Stock",
        }
    if symbol == "GMBLZ":
        return {
            "symbol": "GMBLZ",
            "cik": "1451448",
            "filingDate": "2021-02-16",
            "acceptedDate": "2021-02-16 16:15:00",
            "formType": "10-K",
            "finalLink": (
                "https://www.sec.gov/Archives/edgar/data/1451448/000149315221003846/0001493152-21-003846.txt"
            ),
            "securityTitle": None,
        }
    raise AssertionError(symbol)


HGEN_BYTES = b"""<SEC-DOCUMENT><SEC-HEADER>
ACCESSION NUMBER: 0001214659-23-009927
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TYPE>8-K<TEXT>
Item 3.01. Nasdaq notified the Company that trading in the Company's common stock will be
suspended at the open of business on Wednesday, July 26, 2023.
</TEXT></DOCUMENT>"""

GMBLZ_BYTES = b"""<SEC-DOCUMENT><SEC-HEADER>
ACCESSION NUMBER: 0001493152-21-003846
</SEC-HEADER><DOCUMENT><TYPE>10-K<TEXT><html><body>
Our Common Stock Purchase Warrants that trade on The Nasdaq Capital Market under the
symbols GMBLW and GMBLZ are governed by their respective warrant agreements.
</body></html></TEXT></DOCUMENT>"""

CCAC_ACCESSION = "0001193125-22-016724"
CCAC_INDEX_URL = (
    "https://www.sec.gov/Archives/edgar/data/1794621/"
    "000119312522016724/0001193125-22-016724-index.htm"
)
CCAC_PRIMARY_URL = (
    "https://www.sec.gov/Archives/edgar/data/1794621/"
    "000119312522016724/d241842d8k.htm"
)
CCAC_PRIMARY_BYTES = b"<html><body>Business combination update.</body></html>"


def _ccac_filing() -> dict[str, Any]:
    return {
        "symbol": "CCAC",
        "cik": "0001794621",
        "filingDate": "2022-01-25 00:00:00",
        "acceptedDate": "2022-01-25 10:49:35",
        "formType": "8-K",
        "link": CCAC_INDEX_URL,
        "finalLink": "",
    }


def _ccac_index_bytes(
    *,
    official_cik: str = "0001794621",
    official_accession: str = CCAC_ACCESSION,
    official_filing_date: str = "2022-01-25",
    official_form: str = "8-K",
    row_type: str = "8-K",
    seq: str = "1",
    href: str = (
        "/ix?doc=/Archives/edgar/data/1794621/"
        "000119312522016724/d241842d8k.htm"
    ),
    document_name: str = "d241842d8k.htm",
    duplicate_seq_one: bool = False,
) -> bytes:
    row = (
        "<tr>"
        f"<td>{seq}</td><td>{official_form}</td>"
        f'<td><a href="{href}">{document_name}</a></td>'
        f"<td>{row_type}</td><td>47918</td>"
        "</tr>"
    )
    duplicate = row if duplicate_seq_one else ""
    return (
        "<html><body>"
        f"<div id=\"formName\"><strong>Form {official_form}</strong></div>"
        "<div id=\"secNum\">SEC Accession No. "
        f"{official_accession}</div>"
        "<div class=\"infoHead\">Filing Date</div>"
        f"<div class=\"info\">{official_filing_date}</div>"
        "<span class=\"companyName\">CCAC (Filer) CIK: "
        f"{official_cik}</span>"
        f"<table>{row}{duplicate}</table>"
        "</body></html>"
    ).encode()


def _fake_fmp_request(calls: list[tuple[str, int]]):
    def fake_request(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        assert endpoint == "sec-filings-search/symbol"
        symbol = str(params["symbol"])
        page = int(params["page"])
        calls.append((symbol, page))
        if page == 0:
            return [_filing(symbol)]
        return []

    return fake_request


def _fake_sec_bytes(url: str, **_kwargs: Any) -> bytes:
    return HGEN_BYTES if "1580063" in url else GMBLZ_BYTES


def _json_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sec_index_row(
    symbol: str,
    accession: str,
    filing_date: str,
    form_type: str,
) -> dict[str, Any]:
    compact_accession = accession.replace("-", "")
    return {
        "symbol": symbol,
        "cik": "1000000",
        "filingDate": filing_date,
        "acceptedDate": f"{filing_date} 16:00:00",
        "formType": form_type,
        "accessionNumber": accession,
        "finalLink": (f"https://www.sec.gov/Archives/edgar/data/1000000/{compact_accession}/{accession}.txt"),
        "_discoveryPurpose": "lifecycle_anchor",
    }


def _pipeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FmpPipeline, Path]:
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    monkeypatch.setenv("SEC_USER_AGENT", "AQH research ops@example.com")
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.pipeline._PROGRESS_FILE",
        tmp_path / "logs" / "fetch_progress.json",
    )
    pipeline = FmpPipeline(config=_config())
    pipeline.storage = FmpStorage(cache_root)
    pipeline.fetcher = FmpFetcher(cache_root)
    monkeypatch.setattr(pipeline, "_register_declaration", lambda *_args: None)
    return pipeline, cache_root


def test_canonical_config_declares_sec_lifecycle_contract():
    path = Path("data/pipeline/sources/fmp/config.yaml")
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    dataset = config["datasets"]["us_acs_lifecycle_event"]

    assert dataset["mode"] == "sec_lifecycle"
    assert dataset["depends_on"] == ["us_acs_info"]
    assert dataset["start_date"] == "2010-01-01"
    assert "end_date" not in dataset
    assert dataset["dedup_keys"] == [
        "symbol",
        "source_accession",
        "event_type",
    ]
    assert dataset["required_candidate_statuses"] == {
        "HGEN": "exit_candidate",
        "GMBLZ": "non_common",
    }
    assert set(PARSER_FIELDS).issubset(dataset["required_raw_fields"])
    assert set(PARSER_AUDIT_FIELDS).issubset(dataset["required_raw_fields"])
    assert set(REVIEW_AUDIT_FIELDS).issubset(dataset["required_raw_fields"])
    assert dataset["review_ledger_filename"] == "review_ledger.jsonl"
    assert dataset["selector_version"] == "sec-lifecycle-selector-v2"
    assert (
        dataset["document_url_resolver_version"]
        == "sec-filing-index-primary-v2"
    )
    assert dataset["filing_page_limit"] == 1000
    assert dataset["filing_max_pages"] == 50
    assert dataset["required_discovery_anchors"] == {"HGEN": "2023-07-26"}
    assert [str(value) for value in dataset["required_accessions"]["HGEN"]] == ["0001214659-23-009927"]


def test_ccac_empty_final_link_resolves_exact_primary_and_preserves_provider_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    filing = _ccac_filing()

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: [dict(filing)],
    )

    def fake_sec(url: str, **_kwargs: Any) -> bytes:
        if url == CCAC_INDEX_URL:
            return _ccac_index_bytes()
        if url == CCAC_PRIMARY_URL:
            return CCAC_PRIMARY_BYTES
        raise AssertionError(url)

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        fake_sec,
    )
    plan = {
        "symbol": "CCAC",
        "route": "anchored_lifecycle",
        "candidateReasons": ["static_delistedDate_document_discovery_only"],
        "requiredStatus": None,
        "requiredAccessions": [],
        "anchorDateDiscoveryOnly": "2022-02-08",
        "needsIdentityEvidence": False,
        "indexQueries": [
            {
                "purpose": "lifecycle_anchor",
                "from": "2021-02-07",
                "to": "2022-05-10",
            }
        ],
        "requiredExternalSecFilings": [],
        "planSha256": "a" * 64,
    }

    frame, evidence, audit = fetcher._fetch_one_sec_lifecycle(
        "CCAC",
        ds_cfg,
        plan=plan,
    )

    primary_sha = hashlib.sha256(CCAC_PRIMARY_BYTES).hexdigest()
    index_sha = hashlib.sha256(_ccac_index_bytes()).hexdigest()
    assert filing["finalLink"] == ""
    assert frame.iloc[0]["source_url"] == CCAC_PRIMARY_URL
    assert frame.iloc[0]["source_sha256"] == primary_sha
    assert frame.iloc[0]["extraction_status"] == "no_exit"
    assert set(evidence) == {primary_sha, index_sha}
    assert audit["secPrimaryDocumentRequestCount"] == 1
    assert audit["secResolverIndexRequestCount"] == 1
    assert audit["secBytesRequestCount"] == 2
    resolution = audit["documentResolutionAudit"][CCAC_ACCESSION]
    assert resolution["resolutionMethod"] == "sec_filing_index_seq1"
    assert resolution["resolvedPrimaryUrl"] == CCAC_PRIMARY_URL
    assert resolution["resolverIndexSha256"] == index_sha
    assert resolution["primarySha256"] == primary_sha
    assert resolution["providerMetadataSha256"] == _json_sha256(filing)
    assert frame.iloc[0]["filing_metadata_sha256"] == _json_sha256(filing)


@pytest.mark.parametrize(
    ("index_bytes", "match"),
    [
        (_ccac_index_bytes(official_cik="0001794622"), "CIK"),
        (
            _ccac_index_bytes(official_accession="0001193125-22-016725"),
            "accession",
        ),
        (_ccac_index_bytes(official_filing_date="2022-01-26"), "filingDate"),
        (_ccac_index_bytes(official_form="10-K"), "form"),
        (_ccac_index_bytes(row_type="10-K"), "Type"),
        (_ccac_index_bytes(seq="2"), "Seq=1"),
        (_ccac_index_bytes(duplicate_seq_one=True), "Seq=1"),
        (
            _ccac_index_bytes(
                href=(
                    "/ix?doc=/Archives/edgar/data/1794621/"
                    "000119312522016725/d241842d8k.htm"
                )
            ),
            "跨 CIK/accession 目录",
        ),
        (
            _ccac_index_bytes(document_name="wrong.htm"),
            "basename",
        ),
    ],
)
def test_ccac_index_resolver_fails_closed(
    index_bytes: bytes,
    match: str,
):
    with pytest.raises(RuntimeError, match=match):
        _resolve_sec_primary_document_from_index(
            _ccac_filing(),
            CCAC_INDEX_URL,
            index_bytes,
        )


def test_direct_form25_separates_issuer_and_archive_cik_and_allows_safe_subdir():
    filing = {
        "cik": "0001820190",
        "filingDate": "2022-06-17",
        "formType": "25-NSE",
        "accessionNumber": "0001354457-22-000525",
    }
    final_link = (
        "https://www.sec.gov/Archives/edgar/data/1354457/"
        "000135445722000525/xslF25X02/primary_doc.xml"
    )

    audit = _audit_direct_sec_document(filing, final_link)

    assert audit["officialCik"] == "0001820190"
    assert audit["archiveCik"] == "1354457"
    assert audit["officialAccession"] == "0001354457-22-000525"
    assert audit["documentName"] == "primary_doc.xml"
    assert audit["resolvedPrimaryUrl"] == final_link


@pytest.mark.parametrize(
    "final_link",
    [
        (
            "https://www.sec.gov/Archives/edgar/data/1354457/"
            "000135445722000526/xslF25X02/primary_doc.xml"
        ),
        (
            "https://www.sec.gov/Archives/edgar/data/1354457/"
            "000135445722000525/../primary_doc.xml"
        ),
        (
            "https://www.sec.gov/Archives/edgar/data/1354457/"
            "000135445722000525/xslF25X02%2fprimary_doc.xml"
        ),
    ],
)
def test_direct_form25_rejects_wrong_accession_or_unsafe_relative_path(
    final_link: str,
):
    filing = {
        "cik": "0001820190",
        "filingDate": "2022-06-17",
        "formType": "25-NSE",
        "accessionNumber": "0001354457-22-000525",
    }

    with pytest.raises(RuntimeError):
        _audit_direct_sec_document(filing, final_link)


def test_pipeline_replays_ccac_index_and_primary_dual_sha_gate(
    tmp_path: Path,
):
    pipeline = FmpPipeline(config=_config())
    pipeline.storage = FmpStorage(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    primary_sha = hashlib.sha256(CCAC_PRIMARY_BYTES).hexdigest()
    index_body = _ccac_index_bytes()
    index_sha = hashlib.sha256(index_body).hexdigest()
    metadata_sha = "b" * 64
    pipeline._commit_sec_source_bytes(
        "us_acs_lifecycle_event",
        ds_cfg,
        {primary_sha: CCAC_PRIMARY_BYTES, index_sha: index_body},
    )
    resolution = {
        "resolutionMethod": "sec_filing_index_seq1",
        "documentUrlResolverVersion": "sec-filing-index-primary-v2",
        "providerIndexUrl": CCAC_INDEX_URL,
        "providerMetadataSha256": metadata_sha,
        "resolverIndexSha256": index_sha,
        "resolverIndexBytesRelpath": f"source_bytes/{index_sha}.txt",
        "resolverIndexByteCount": len(index_body),
        "officialCik": "0001794621",
        "officialAccession": CCAC_ACCESSION,
        "officialFilingDate": "2022-01-25",
        "seq": 1,
        "type": "8-K",
        "documentName": "d241842d8k.htm",
        "resolvedPrimaryUrl": CCAC_PRIMARY_URL,
        "primarySha256": primary_sha,
        "primaryBytesRelpath": f"source_bytes/{primary_sha}.txt",
        "primaryByteCount": len(CCAC_PRIMARY_BYTES),
        "archiveCik": "1794621",
    }
    audit = {
        "documentResolutionAudit": {CCAC_ACCESSION: resolution},
        "secPrimaryDocumentRequestCount": 1,
        "secResolverIndexRequestCount": 1,
        "secBytesRequestCount": 2,
    }

    errors, resolver_shas, primary_shas = (
        pipeline._sec_document_resolution_audit_errors(
        "us_acs_lifecycle_event",
        ds_cfg,
        symbol="CCAC",
        audit=audit,
        downloaded={CCAC_ACCESSION},
        source_shas={CCAC_ACCESSION: primary_sha},
        metadata_shas={CCAC_ACCESSION: metadata_sha},
        )
    )
    assert errors == []
    assert resolver_shas == {index_sha}
    assert primary_shas == {primary_sha}

    wrong_key_resolution = dict(resolution)
    wrong_key_resolution["officialAccession"] = "0001193125-22-016725"
    wrong_key_audit = {
        **audit,
        "documentResolutionAudit": {CCAC_ACCESSION: wrong_key_resolution},
    }
    errors, _, _ = pipeline._sec_document_resolution_audit_errors(
        "us_acs_lifecycle_event",
        ds_cfg,
        symbol="CCAC",
        audit=wrong_key_audit,
        downloaded={CCAC_ACCESSION},
        source_shas={CCAC_ACCESSION: primary_sha},
        metadata_shas={CCAC_ACCESSION: metadata_sha},
    )
    assert any(
        "resolution map key/official accession mismatch" in value
        for value in errors
    )

    index_path = (
        tmp_path
        / "raw"
        / "us_acs_lifecycle_event"
        / "source_bytes"
        / f"{index_sha}.txt"
    )
    index_path.write_bytes(b"tampered")
    errors, _, _ = pipeline._sec_document_resolution_audit_errors(
        "us_acs_lifecycle_event",
        ds_cfg,
        symbol="CCAC",
        audit=audit,
        downloaded={CCAC_ACCESSION},
        source_shas={CCAC_ACCESSION: primary_sha},
        metadata_shas={CCAC_ACCESSION: metadata_sha},
    )
    assert any("resolver index SHA mismatch" in value for value in errors)


def test_manifest_content_object_list_includes_no_event_primary_and_resolver_index(
    tmp_path: Path,
):
    pipeline = FmpPipeline(config=_config())
    pipeline.storage = FmpStorage(tmp_path / "raw")
    ds_cfg = dict(_config()["datasets"]["us_acs_lifecycle_event"])
    ds_cfg["required_candidate_statuses"] = {}
    primary_sha = hashlib.sha256(CCAC_PRIMARY_BYTES).hexdigest()
    index_body = _ccac_index_bytes()
    index_sha = hashlib.sha256(index_body).hexdigest()
    metadata_sha = "b" * 64
    pipeline._commit_sec_source_bytes(
        "us_acs_lifecycle_event",
        ds_cfg,
        {primary_sha: CCAC_PRIMARY_BYTES, index_sha: index_body},
    )
    resolution = {
        "resolutionMethod": "sec_filing_index_seq1",
        "documentUrlResolverVersion": "sec-filing-index-primary-v2",
        "providerIndexUrl": CCAC_INDEX_URL,
        "providerMetadataSha256": metadata_sha,
        "resolverIndexSha256": index_sha,
        "resolverIndexBytesRelpath": f"source_bytes/{index_sha}.txt",
        "resolverIndexByteCount": len(index_body),
        "officialCik": "0001794621",
        "archiveCik": "1794621",
        "officialAccession": CCAC_ACCESSION,
        "officialFilingDate": "2022-01-25",
        "seq": 1,
        "type": "8-K",
        "documentName": "d241842d8k.htm",
        "resolvedPrimaryUrl": CCAC_PRIMARY_URL,
        "primarySha256": primary_sha,
        "primaryBytesRelpath": f"source_bytes/{primary_sha}.txt",
        "primaryByteCount": len(CCAC_PRIMARY_BYTES),
    }
    plan_sha = "a" * 64
    symbol_audit = {
        "selectorVersion": "sec-lifecycle-selector-v2",
        "planSha256": plan_sha,
        "plannedFilings": [
            {"accession": CCAC_ACCESSION, "tier": "issuer_notice", "rank": 1}
        ],
        "downloadedAccessions": [CCAC_ACCESSION],
        "downloadedSourceSha256": {CCAC_ACCESSION: primary_sha},
        "downloadedFilingMetadataSha256": {CCAC_ACCESSION: metadata_sha},
        "documentResolutionAudit": {CCAC_ACCESSION: resolution},
        # parser 无 event，仍必须把 primary/index 纳入物理原文清单。
        "emittedEventKeys": [],
        "secPrimaryDocumentRequestCount": 1,
        "secResolverIndexRequestCount": 1,
        "secBytesRequestCount": 2,
    }
    selector_manifest = {
        "selectorVersion": "sec-lifecycle-selector-v2",
        "documentUrlResolverVersion": "sec-filing-index-primary-v2",
        "selectorConfig": {
            "document_url_resolver_version": "sec-filing-index-primary-v2"
        },
        "symbolQueryPlans": {"CCAC": {"planSha256": plan_sha}},
        "symbolFetchAudit": {"CCAC": symbol_audit},
        "secPrimaryDocumentRequestCount": 1,
        "secResolverIndexRequestCount": 1,
        "secBytesRequestCount": 2,
        "secDocumentResolutionAuditCount": 1,
    }

    stats = pipeline._sec_lifecycle_manifest_stats(
        "us_acs_lifecycle_event",
        ds_cfg,
        {"CCAC"},
        selector_manifest=selector_manifest,
    )

    expected_objects = sorted([primary_sha, index_sha])
    assert stats["rawEventPrimaryBytesCount"] == 0
    assert stats["sourcePrimaryByteSha256Values"] == [primary_sha]
    assert stats["resolverIndexByteSha256Values"] == [index_sha]
    assert stats["sourceByteSha256Values"] == expected_objects
    assert stats["secContentAddressedObjectSha256Values"] == expected_objects
    assert stats["secContentAddressedObjectCount"] == 2
    assert stats["gateErrors"] == []


def test_candidate_hints_are_discovery_only_and_have_both_shas(tmp_path: Path):
    cache_root = tmp_path / "raw"
    _write_info(cache_root, include_extra=True)
    fetcher = FmpFetcher(cache_root)

    symbols, audit = fetcher._load_sec_lifecycle_candidates(_config()["datasets"]["us_acs_lifecycle_event"])

    assert symbols == ["ABCDZ", "GMBLZ", "HGEN"]
    assert "ABCD" not in symbols
    assert audit["candidateSha256"]
    assert audit["sourceUniverseSha256"]
    assert audit["candidateSha256"] != audit["sourceUniverseSha256"]
    assert "static_delistedDate_document_discovery_only" in audit["candidateReasons"]["HGEN"]
    assert "provider_name_document_discovery_only" in audit["candidateReasons"]["GMBLZ"]
    assert "eventFactBoundary" in audit


def test_static_delisted_date_only_builds_query_plan_not_event_facts(
    tmp_path: Path,
):
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    fetcher = FmpFetcher(cache_root)
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    ds_cfg.pop("required_discovery_anchors")
    symbols, candidate_audit = fetcher._load_sec_lifecycle_candidates(ds_cfg)

    plans = fetcher._build_sec_symbol_query_plans(
        ds_cfg,
        symbols,
        candidate_audit,
        date_from="2010-01-01",
        date_to="2026-07-16",
    )

    hgen = plans["HGEN"]
    assert hgen["anchorSource"] == "provider_delistedDate_document_discovery_only"
    assert hgen["anchorDateDiscoveryOnly"] == "2023-07-26"
    assert hgen["providerDelistedDateDiscoveryOnly"] == "2023-07-26"
    assert hgen["indexQueries"] == [
        {
            "purpose": "lifecycle_anchor",
            "from": "2022-07-25",
            "to": "2023-10-25",
        }
    ]
    assert {
        "ann_date",
        "effective_suspend_date",
        "security_type",
        "exchange_status",
    }.isdisjoint(hgen)


def test_hgen_required_accession_is_selected_or_fails_closed(tmp_path: Path):
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    fetcher = FmpFetcher(cache_root)
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    symbols, candidate_audit = fetcher._load_sec_lifecycle_candidates(ds_cfg)
    plan = fetcher._build_sec_symbol_query_plans(
        ds_cfg,
        symbols,
        candidate_audit,
        date_from="2010-01-01",
        date_to="2026-07-16",
    )["HGEN"]
    required = _filing("HGEN")
    required["_discoveryPurpose"] = "lifecycle_anchor"
    distractor = _sec_index_row(
        "HGEN",
        "0001000000-23-000001",
        "2023-07-24",
        "8-K",
    )

    selected, audit = fetcher._select_sec_filing_rows(
        "HGEN",
        [distractor, required],
        plan,
        ds_cfg,
    )

    assert "0001214659-23-009927" in audit["plannedAccessions"]
    required_selected = next(row for row in selected if fetcher._filing_accession(row) == "0001214659-23-009927")
    assert required_selected["_selectionTier"] == "issuer_notice"
    assert required_selected["_selectionPlanSha256"] == plan["planSha256"]
    with pytest.raises(RuntimeError, match="required SEC accessions 缺失"):
        fetcher._select_sec_filing_rows("HGEN", [distractor], plan, ds_cfg)


def test_aau_large_6k_history_is_capped_to_three_documents(tmp_path: Path):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    plan = {
        "symbol": "AAU",
        "requiredAccessions": [],
        "requiredExternalSecFilings": [],
        "requiredStatus": None,
        "needsIdentityEvidence": False,
        "anchorDateDiscoveryOnly": "2023-07-26",
        "planSha256": "a" * 64,
    }
    rows = [
        _sec_index_row(
            "AAU",
            f"0001000000-23-{index:06d}",
            (pd.Timestamp("2023-07-01") + pd.Timedelta(days=index)).date().isoformat(),
            "6-K",
        )
        for index in range(1, 41)
    ]

    selected, audit = fetcher._select_sec_filing_rows(
        "AAU",
        rows,
        plan,
        ds_cfg,
    )

    assert len(selected) == 3
    assert audit["selectionCounts"] == {
        "status": 0,
        "issuer_notice": 3,
        "identity": 0,
    }
    assert audit["indexFormCounts"] == {"6-K": 40}
    assert audit["skippedIndexRowCount"] == 37
    assert all(row["_selectionTier"] == "issuer_notice" for row in selected)


def test_gmblz_external_sec_filing_is_identity_evidence_without_index_query(
    tmp_path: Path,
):
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    fetcher = FmpFetcher(cache_root)
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    symbols, candidate_audit = fetcher._load_sec_lifecycle_candidates(ds_cfg)
    plan = fetcher._build_sec_symbol_query_plans(
        ds_cfg,
        symbols,
        candidate_audit,
        date_from="2010-01-01",
        date_to="2026-07-16",
    )["GMBLZ"]

    selected, audit = fetcher._select_sec_filing_rows(
        "GMBLZ",
        [],
        plan,
        ds_cfg,
    )

    assert plan["route"] == "identity_only"
    assert plan["indexQueries"] == []
    assert len(selected) == 1
    assert selected[0]["accessionNumber"] == "0001493152-21-003846"
    assert selected[0]["_discoveryPurposes"] == ["required_external_sec_filing"]
    assert selected[0]["_selectionTier"] == "identity"
    assert audit["plannedAccessions"] == ["0001493152-21-003846"]


def test_symbol_query_plan_and_full_plan_set_shas_are_canonical(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    fetcher = FmpFetcher(cache_root)
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"]
    symbols, candidate_audit = fetcher._load_sec_lifecycle_candidates(ds_cfg)
    plans = fetcher._build_sec_symbol_query_plans(
        ds_cfg,
        symbols,
        candidate_audit,
        date_from="2010-01-01",
        date_to="2026-07-16",
    )

    for plan in plans.values():
        unhashed_plan = dict(plan)
        actual_sha = unhashed_plan.pop("planSha256")
        assert actual_sha == _json_sha256(unhashed_plan)

    monkeypatch.setenv("SEC_USER_AGENT", "AQH research ops@example.com")
    generator = fetcher.fetch("us_acs_lifecycle_event", ds_cfg)
    initial = next(generator)
    generator.close()
    manifest = initial.metadata["universe_manifest"]
    assert manifest["symbolQueryPlans"] == plans
    assert manifest["symbolQueryPlansSha256"] == _json_sha256(plans)
    assert manifest["selectorConfig"]["filing_page_limit"] == 1000
    assert manifest["selectorConfig"]["filing_max_pages"] == 50
    assert (
        manifest["selectorConfig"]["document_url_resolver_version"]
        == "sec-filing-index-primary-v2"
    )
    assert (
        manifest["documentUrlResolverVersion"]
        == "sec-filing-index-primary-v2"
    )
    assert manifest["selectorConfigSha256"] == _json_sha256(manifest["selectorConfig"])
    changed_selector_config = dict(manifest["selectorConfig"])
    changed_selector_config["filing_max_pages"] = 49
    assert _json_sha256(changed_selector_config) != manifest["selectorConfigSha256"]


def test_fmp_index_filters_boundary_plus_one_rows_with_canonical_audit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    ds_cfg["sleep"] = 0

    def provider_row(accession: str, filing_date: str) -> dict[str, Any]:
        row = _sec_index_row("AAU", accession, filing_date, "6-K")
        row.pop("_discoveryPurpose")
        return row

    before = provider_row("0001000000-23-000001", "2023-01-01")
    on_from = provider_row("0001000000-23-000002", "2023-01-02")
    on_to = provider_row("0001000000-23-000003", "2023-01-31")
    after = provider_row("0001000000-23-000004", "2023-02-01")
    provider_rows = [after, on_to, before, on_from]
    seen_params: list[dict[str, Any]] = []

    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        seen_params.append(dict(params))
        return provider_rows

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    rows, audit = fetcher._fetch_sec_filing_rows(
        "AAU",
        ds_cfg,
        date_from="2023-01-02",
        date_to="2023-01-31",
        purpose="lifecycle_anchor",
    )

    assert seen_params == [
        {
            "symbol": "AAU",
            "from": "2023-01-02",
            "to": "2023-01-31",
            "page": 0,
            "limit": 1000,
        }
    ]
    assert {row["accessionNumber"] for row in rows} == {
        "0001000000-23-000002",
        "0001000000-23-000003",
    }
    assert all(row["_discoveryPurpose"] == "lifecycle_anchor" for row in rows)
    assert audit["indexRowCount"] == 2
    assert audit["outOfWindowRowCount"] == 2
    assert audit["outOfWindowMinDate"] == "2023-01-01"
    assert audit["outOfWindowMaxDate"] == "2023-02-01"
    expected_out_of_window = sorted(
        [before, after],
        key=lambda row: json.dumps(
            row,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
    )
    assert audit["outOfWindowRowsSha256"] == _json_sha256(
        expected_out_of_window
    )


@pytest.mark.parametrize(
    ("bad_row", "error"),
    [
        (
            {
                **_sec_index_row(
                    "OTHER",
                    "0001000000-23-000001",
                    "2023-01-01",
                    "6-K",
                ),
                "symbol": "OTHER",
            },
            "provider symbol 不匹配",
        ),
        (
            {
                **_sec_index_row(
                    "AAU",
                    "0001000000-23-000001",
                    "2023-01-01",
                    "6-K",
                ),
                "filingDate": "not-a-date",
            },
            "缺合法 filingDate",
        ),
    ],
)
def test_out_of_window_filter_still_rejects_invalid_provider_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad_row: dict[str, Any],
    error: str,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: [bad_row],
    )

    with pytest.raises(RuntimeError, match=error):
        fetcher._fetch_sec_filing_rows(
            "AAU",
            ds_cfg,
            date_from="2023-01-02",
            date_to="2023-01-31",
            purpose="lifecycle_anchor",
        )


def test_fmp_index_full_50_page_budget_fails_without_short_or_empty_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    ds_cfg.update({"filing_page_limit": 1, "filing_max_pages": 50, "sleep": 0})
    calls: list[int] = []

    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        page = int(params["page"])
        calls.append(page)
        return [
            _sec_index_row(
                "AAU",
                f"0001000000-23-{page + 1:06d}",
                "2023-06-01",
                "6-K",
            )
        ]

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    with pytest.raises(RuntimeError, match="filing_max_pages=50"):
        fetcher._fetch_sec_filing_rows(
            "AAU",
            ds_cfg,
            date_from="2023-01-01",
            date_to="2023-12-31",
            purpose="lifecycle_anchor",
        )
    assert calls == list(range(50))


def test_fmp_index_short_page_proves_exhaustion_before_50_page_budget(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    ds_cfg.update({"filing_page_limit": 2, "filing_max_pages": 50, "sleep": 0})
    pages = {
        0: [
            _sec_index_row("AAU", "0001000000-23-000001", "2023-01-02", "6-K"),
            _sec_index_row("AAU", "0001000000-23-000002", "2023-01-03", "6-K"),
        ],
        1: [
            _sec_index_row("AAU", "0001000000-23-000003", "2023-01-04", "6-K")
        ],
    }
    calls: list[int] = []

    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        page = int(params["page"])
        calls.append(page)
        return pages.get(page, [])

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    rows, audit = fetcher._fetch_sec_filing_rows(
        "AAU",
        ds_cfg,
        date_from="2023-01-01",
        date_to="2023-12-31",
        purpose="lifecycle_anchor",
    )

    assert calls == [0, 1]
    assert len(rows) == 3
    assert audit["indexRequestCount"] == 2
    assert audit["outOfWindowRowCount"] == 0
    assert audit["outOfWindowMinDate"] is None
    assert audit["outOfWindowMaxDate"] is None
    assert audit["outOfWindowRowsSha256"] == _json_sha256([])


def test_non_adjacent_duplicate_fmp_index_page_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fetcher = FmpFetcher(tmp_path / "raw")
    ds_cfg = _config()["datasets"]["us_acs_lifecycle_event"].copy()
    ds_cfg.update({"filing_page_limit": 1, "filing_max_pages": 4, "sleep": 0})
    first = _sec_index_row("AAU", "0001000000-23-000001", "2023-01-02", "6-K")
    second = _sec_index_row("AAU", "0001000000-23-000002", "2023-01-03", "6-K")
    pages = {0: [first], 1: [second], 2: [first]}
    calls: list[int] = []

    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        page = int(params["page"])
        calls.append(page)
        return pages.get(page, [])

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    with pytest.raises(RuntimeError, match="与历史页完全重复"):
        fetcher._fetch_sec_filing_rows(
            "AAU",
            ds_cfg,
            date_from="2023-01-01",
            date_to="2023-12-31",
            purpose="lifecycle_anchor",
        )
    assert calls == [0, 1, 2]


def test_incomplete_resume_rejects_symbol_query_plan_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    dataset = "us_acs_lifecycle_event"
    ds_cfg = pipeline.resolve_dataset_config(dataset)
    generator = pipeline.fetcher.fetch(dataset, ds_cfg)
    manifest = dict(next(generator).metadata["universe_manifest"])
    generator.close()
    pipeline._prepare_symbol_progress(
        dataset,
        manifest,
        force=False,
    )
    progress = pipeline.progress["datasets"][dataset]
    progress["status"] = "FAILED"
    progress["completed_symbols"] = ["HGEN"]
    pipeline._save_progress(pipeline.progress)
    pipeline.cfg["datasets"][dataset]["k_filings_max"] += 1
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: pytest.fail("contract drift 前不应发起网络请求"),
    )

    with pytest.raises(RuntimeError, match="incomplete resume contract drift"):
        pipeline.run_dataset(dataset)

    failed = pipeline.progress["datasets"][dataset]
    assert failed["status"] == "FAILED"
    assert failed["completed_symbols"] == ["HGEN"]
    assert "contract drift" in failed["attempt_error"]
    failed_manifest = json.loads(
        (cache_root / dataset / "fetch_manifest.json").read_text(encoding="utf-8")
    )
    assert failed_manifest["status"] == "FAILED"
    assert failed_manifest["qualityStatus"] == "FAILED"
    assert "contract drift" in failed_manifest["error"]


def test_fetcher_short_page_stops_without_empty_page_and_preserves_ann(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cache_root = tmp_path / "raw"
    _write_info(cache_root)
    monkeypatch.setenv("SEC_USER_AGENT", "AQH research ops@example.com")
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request(calls),
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        _fake_sec_bytes,
    )

    results = list(
        FmpFetcher(cache_root).fetch(
            "us_acs_lifecycle_event",
            _config()["datasets"]["us_acs_lifecycle_event"],
        )
    )
    frames = [result.df for result in results if not result.df.empty]
    events = pd.concat(frames, ignore_index=True)

    # GMBLZ 由 exact external SEC 元数据提供，HGEN 的 1-row 短页立即结束；
    # selector v2 不再为了证明 EOF 多请求一个空页。
    assert calls == [("HGEN", 0)]
    assert "delistedDate" not in events.columns
    hgen = events.loc[events["symbol"].eq("HGEN") & events["extraction_status"].eq("exit_candidate")].iloc[0]
    assert hgen["accepted_at_et"].startswith("2023-07-24T21:25:22")
    assert pd.Timestamp(hgen["ann_date"]).date().isoformat() == "2023-07-25"
    assert hgen["effective_suspend_date"] == "2023-07-26"
    # filingDate 后的下一 session 已是 suspension 生效日；raw 只保存事实，
    # 不用 acceptedDate 抢跑，后续 matrix 必须判定无可执行 T+1 窗口。
    assert pd.Timestamp(hgen["ann_date"]) + pd.Timedelta(days=1) == pd.Timestamp(hgen["effective_suspend_date"])
    gmblz = events.loc[events["extraction_status"].eq("non_common")].iloc[0]
    assert gmblz["symbol"] == "GMBLZ"
    assert gmblz["security_type"] == "warrant"
    assert gmblz["security_title"] == "Common Stock Purchase Warrants"


def test_pipeline_writes_year_partitions_evidence_and_pass_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request(calls),
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        _fake_sec_bytes,
    )

    result = pipeline.run_dataset("us_acs_lifecycle_event")

    assert result["errors"] == 0
    dataset_dir = cache_root / "us_acs_lifecycle_event"
    assert (dataset_dir / "2021.parquet").is_file()
    assert (dataset_dir / "2023.parquet").is_file()
    events = pd.concat(
        [pd.read_parquet(dataset_dir / "2021.parquet"), pd.read_parquet(dataset_dir / "2023.parquet")],
        ignore_index=True,
    )
    assert not events.duplicated(["symbol", "source_accession", "event_type"]).any()
    assert set(PARSER_FIELDS).issubset(events.columns)
    for sha in events["source_sha256"].unique():
        evidence = dataset_dir / "source_bytes" / f"{sha}.txt"
        assert evidence.is_file()
        assert hashlib.sha256(evidence.read_bytes()).hexdigest() == sha

    manifest = json.loads((dataset_dir / "fetch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "PASS"
    assert manifest["candidateSha256"] == manifest["universeSha256"]
    assert manifest["sourceUniverseSha256"]
    assert manifest["resolvedCount"] == 2
    assert manifest["completedCount"] == 2
    assert manifest["emptyCount"] == 0
    assert manifest["errorCount"] == 0
    assert manifest["exitCandidateCount"] == 1
    # identity tier 只落 security_classification，不把同一份身份材料误当
    # primary-listing 的 no_exit 事实。
    assert manifest["noExitCount"] == 0
    assert manifest["reviewRequiredCount"] == 0
    assert manifest["parserReviewRequiredCount"] == 0
    assert manifest["reviewResolvedCount"] == 0
    assert manifest["reviewUnresolvedCount"] == 0
    assert manifest["nonCommonCount"] == 1
    assert manifest["acceptedAtEtPresentCount"] == manifest["rawRecordCount"]
    assert manifest["acceptedAtEtMissingCount"] == 0
    assert manifest["acceptedAtEtAuditOnly"] is True
    assert manifest["reviewLedgerFilename"] == "review_ledger.jsonl"
    assert manifest["reviewLedgerSha256"] is None
    assert manifest["reviewLedgerEntryCount"] == 0
    assert manifest["sourceBytesCount"] == 2
    assert manifest["resolverIndexBytesCount"] == 0
    assert manifest["secPrimaryDocumentRequestCount"] == 2
    assert manifest["secResolverIndexRequestCount"] == 0
    assert manifest["secBytesRequestCount"] == 2
    assert manifest["secDocumentResolutionAuditCount"] == 2
    assert (
        manifest["contract"]["documentUrlResolverVersion"]
        == "sec-filing-index-primary-v2"
    )
    assert manifest["currentEmittedEventKeyCount"] == manifest["rawRecordCount"]
    assert manifest["currentRawEventKeyCount"] == manifest["rawRecordCount"]
    assert (
        manifest["currentEmittedEventKeysSha256"]
        == manifest["currentRawEventKeysSha256"]
    )
    assert manifest["currentSelectorRawGateErrors"] == []
    for audit in manifest["symbolFetchAudit"].values():
        assert set(audit["downloadedFilingMetadataSha256"]) == set(
            audit["downloadedAccessions"]
        )
        assert set(audit["documentResolutionAudit"]) == set(
            audit["downloadedAccessions"]
        )
        assert {
            value["resolutionMethod"]
            for value in audit["documentResolutionAudit"].values()
        } == {"fmp_final_link"}
        assert audit["emittedEventKeys"]
    assert manifest["requiredCoverage"]["HGEN"]["covered"] is True
    assert manifest["requiredCoverage"]["GMBLZ"]["covered"] is True
    assert manifest["lifecycleGateErrors"] == []


def test_current_selector_gate_rejects_stale_raw_event_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request([]),
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        _fake_sec_bytes,
    )
    pipeline.run_dataset("us_acs_lifecycle_event")

    raw_path = cache_root / "us_acs_lifecycle_event" / "2023.parquet"
    raw = pd.read_parquet(raw_path)
    stale = raw.iloc[[0]].copy()
    stale["source_accession"] = "0000000000-00-000001"
    pd.concat([raw, stale], ignore_index=True).to_parquet(raw_path, index=False)

    with pytest.raises(RuntimeError, match="stale raw event keys"):
        pipeline.update_dataset("us_acs_lifecycle_event")

    manifest = json.loads(
        (
            cache_root
            / "us_acs_lifecycle_event"
            / "fetch_manifest.json"
        ).read_text(encoding="utf-8")
    )
    assert manifest["status"] == "FAILED"
    assert any(
        "stale raw event keys" in value
        for value in manifest["currentSelectorRawGateErrors"]
    )


def test_current_empty_result_never_reuses_existing_raw_as_completed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    dataset = "us_acs_lifecycle_event"
    pipeline.cfg["datasets"][dataset]["required_symbols"] = []
    pipeline.cfg["datasets"][dataset]["required_candidate_statuses"] = {}
    plan_sha = "a" * 64
    selector_version = "sec-lifecycle-selector-v2"
    manifest = {
        "endpoint": "sec-filings-search/symbol",
        "queryFrom": "2010-01-01",
        "queryTo": "2026-07-16",
        "universeSymbols": ["EMPTY"],
        "requiredSymbols": [],
        "universeSha256": "universe-sha",
        "candidateSha256": "candidate-sha",
        "selectorVersion": selector_version,
        "documentUrlResolverVersion": "sec-filing-index-primary-v2",
        "selectorConfig": {
            "document_url_resolver_version": "sec-filing-index-primary-v2"
        },
        "selectorConfigSha256": "selector-sha",
        "symbolQueryPlansSha256": "plans-sha",
        "symbolQueryPlans": {"EMPTY": {"planSha256": plan_sha}},
        "symbolQueryFrom": {"EMPTY": "2010-01-01"},
        "startedAt": "2026-07-16T00:00:00+00:00",
    }
    empty_audit = {
        "selectorVersion": selector_version,
        "planSha256": plan_sha,
        "plannedAccessions": [],
        "plannedFilings": [],
        "downloadedAccessions": [],
        "downloadedSourceSha256": {},
        "downloadedFilingMetadataSha256": {},
        "documentResolutionAudit": {},
        "emittedEventKeys": [],
        "secPrimaryDocumentRequestCount": 0,
        "secResolverIndexRequestCount": 0,
        "secBytesRequestCount": 0,
        "selectionCounts": {"status": 0, "issuer_notice": 0, "identity": 0},
        "capViolationCount": 0,
        "stopReason": "empty_evidence",
    }
    manifest.update(
        {
            "secPrimaryDocumentRequestCount": 0,
            "secResolverIndexRequestCount": 0,
            "secBytesRequestCount": 0,
            "secDocumentResolutionAuditCount": 0,
        }
    )

    class EmptyFetcher:
        def fetch(self, *_args: Any, **_kwargs: Any):
            yield FetchResult(
                df=pd.DataFrame(),
                year=None,
                dataset=dataset,
                metadata={"universe_manifest": manifest},
            )
            yield FetchResult(
                df=pd.DataFrame(),
                year=None,
                dataset=dataset,
                metadata={
                    "symbol": "EMPTY",
                    "empty": True,
                    "had_existing_data": True,
                    "selection_audit": empty_audit,
                },
            )

    pipeline.fetcher = EmptyFetcher()  # type: ignore[assignment]
    result = pipeline.run_dataset(dataset)

    assert result["errors"] == 0
    progress = pipeline.progress["datasets"][dataset]
    assert progress["completed_symbols"] == []
    assert progress["empty_symbols"] == ["EMPTY"]
    final_manifest = json.loads(
        (cache_root / dataset / "fetch_manifest.json").read_text(encoding="utf-8")
    )
    assert final_manifest["qualityStatus"] == "PASS_WITH_EMPTY"
    assert final_manifest["completedCount"] == 0
    assert final_manifest["emptyCount"] == 1


def test_failed_symbol_resumes_without_refetching_completed_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request(calls),
    )
    fail_gmblz = True
    byte_calls: list[str] = []

    def flaky_bytes(url: str, **_kwargs: Any) -> bytes:
        nonlocal fail_gmblz
        byte_calls.append(url)
        if "1451448" in url and fail_gmblz:
            raise RuntimeError("synthetic SEC outage")
        return _fake_sec_bytes(url)

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        flaky_bytes,
    )

    with pytest.raises(RuntimeError, match="universe gate FAIL"):
        pipeline.run_dataset("us_acs_lifecycle_event")
    first_hgen_calls = sum("1580063" in url for url in byte_calls)
    assert first_hgen_calls == 1
    first_manifest = json.loads(
        (cache_root / "us_acs_lifecycle_event" / "fetch_manifest.json").read_text(encoding="utf-8")
    )
    assert first_manifest["status"] == "FAILED"
    assert first_manifest["completedSymbols"] == ["HGEN"]
    assert set(first_manifest["errorSymbols"]) == {"GMBLZ"}

    fail_gmblz = False
    pipeline.update_dataset("us_acs_lifecycle_event")

    assert sum("1580063" in url for url in byte_calls) == 1
    assert sum("1451448" in url for url in byte_calls) == 2
    final_manifest = json.loads(
        (cache_root / "us_acs_lifecycle_event" / "fetch_manifest.json").read_text(encoding="utf-8")
    )
    assert final_manifest["status"] == "PASS"
    assert final_manifest["resumed"] is True
    assert final_manifest["completedSymbols"] == ["GMBLZ", "HGEN"]


def test_review_required_is_a_formal_gate_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request([]),
    )

    def review_bytes(url: str, **_kwargs: Any) -> bytes:
        if "1580063" in url:
            return b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><TEXT>Item 3.01. Trading in the common stock will be suspended on a date
to be determined by Nasdaq.</TEXT>"""
        return GMBLZ_BYTES

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        review_bytes,
    )

    with pytest.raises(RuntimeError, match="review_required=1"):
        pipeline.run_dataset("us_acs_lifecycle_event")

    manifest = json.loads((cache_root / "us_acs_lifecycle_event" / "fetch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "FAILED"
    assert manifest["reviewRequiredCount"] == 1
    assert "review_required=1" in manifest["lifecycleGateErrors"]


def test_review_ledger_resolves_only_exact_bound_parser_row_and_is_replayable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    lifecycle_cfg = pipeline.cfg["datasets"]["us_acs_lifecycle_event"]
    lifecycle_cfg["required_discovery_anchors"]["GMBLZ"] = "2021-02-16"
    lifecycle_cfg["required_accessions"]["GMBLZ"] = ["0001493152-21-003846"]
    # 该用例专门验证 issuer-notice 人工复核。让同一 exact SEC 证据进入
    # issuer_notice tier；普通 identity tier 会按契约只保留分类事实。
    lifecycle_cfg["required_external_sec_filings"]["GMBLZ"][0]["formType"] = "8-K"
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda _endpoint, params, **_kwargs: (
            [_filing("HGEN")]
            if str(params["symbol"]) == "HGEN" and int(params["page"]) == 0
            else []
        ),
    )

    gmblz_review = b"""<SEC-HEADER>
ACCESSION NUMBER: 0001493152-21-003846
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. Trading in the warrants will be suspended on a date to be determined by Nasdaq.
Our Common Stock Purchase Warrants that trade on The Nasdaq Capital Market under the
symbols GMBLW and GMBLZ are governed by their respective warrant agreements.
</TEXT></DOCUMENT>"""

    def review_bytes(url: str, **_kwargs: Any) -> bytes:
        return HGEN_BYTES if "1580063" in url else gmblz_review

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        review_bytes,
    )

    with pytest.raises(RuntimeError, match="review_required=1"):
        pipeline.run_dataset("us_acs_lifecycle_event")

    dataset_dir = cache_root / "us_acs_lifecycle_event"
    raw = pd.read_parquet(dataset_dir / "2021.parquet")
    review_row = raw.loc[raw["symbol"].eq("GMBLZ") & raw["event_type"].eq("primary_listing_suspension")].iloc[0]
    assert review_row["extraction_status"] == "review_required"
    assert review_row["parser_extraction_status"] == "review_required"

    append_result = pipeline.append_lifecycle_review(
        dataset="us_acs_lifecycle_event",
        symbol="GMBLZ",
        source_accession=str(review_row["source_accession"]),
        event_type=str(review_row["event_type"]),
        source_sha256=str(review_row["source_sha256"]),
        decision="no_exit",
        reviewer="researcher@example.com",
        reviewed_at_utc="2026-07-16T03:00:00Z",
        rationale="人工复核：公告未给出明确生效日，不构成退出事实。",
    )
    ledger_path = dataset_dir / "review_ledger.jsonl"
    assert ledger_path.is_file()
    assert ledger_path.read_bytes().endswith(b"\n")
    assert append_result["entryCount"] == 1

    pipeline.update_dataset("us_acs_lifecycle_event")
    resolved = pd.read_parquet(dataset_dir / "2021.parquet")
    resolved_row = resolved.loc[
        resolved["symbol"].eq("GMBLZ") & resolved["event_type"].eq("primary_listing_suspension")
    ].iloc[0]
    assert resolved_row["extraction_status"] == "no_exit"
    assert resolved_row["parser_extraction_status"] == "review_required"
    assert resolved_row["review_decision"] == "no_exit"
    assert resolved_row["review_reviewer"] == "researcher@example.com"
    assert resolved_row["review_ledger_entry_sha256"] == append_result["entrySha256"]
    assert resolved_row["review_ledger_sha256"] == append_result["ledgerSha256"]

    manifest = json.loads((dataset_dir / "fetch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "PASS"
    assert manifest["reviewRequiredCount"] == 0
    assert manifest["parserReviewRequiredCount"] == 1
    assert manifest["reviewResolvedCount"] == 1
    assert manifest["reviewUnresolvedCount"] == 0
    assert manifest["reviewLedgerEntryCount"] == 1
    assert manifest["reviewLedgerSha256"] == append_result["ledgerSha256"]

    with pytest.raises(RuntimeError, match="append-only"):
        pipeline.append_lifecycle_review(
            dataset="us_acs_lifecycle_event",
            symbol="GMBLZ",
            source_accession=str(review_row["source_accession"]),
            event_type=str(review_row["event_type"]),
            source_sha256=str(review_row["source_sha256"]),
            decision="no_exit",
            reviewer="other@example.com",
            reviewed_at_utc="2026-07-16T04:00:00Z",
            rationale="不得覆盖前一条裁定。",
        )


def test_missing_accepted_date_is_counted_but_not_a_formal_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    lifecycle_cfg = pipeline.cfg["datasets"]["us_acs_lifecycle_event"]
    lifecycle_cfg["required_external_sec_filings"] = {}
    lifecycle_cfg["required_discovery_anchors"]["GMBLZ"] = "2021-02-16"
    lifecycle_cfg["required_accessions"]["GMBLZ"] = ["0001493152-21-003846"]

    def request_without_accepted(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        assert endpoint == "sec-filings-search/symbol"
        if int(params["page"]) > 0:
            return []
        filing = _filing(str(params["symbol"]))
        filing["acceptedDate"] = None
        return [filing]

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        request_without_accepted,
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        _fake_sec_bytes,
    )

    pipeline.run_dataset("us_acs_lifecycle_event")
    manifest = json.loads((cache_root / "us_acs_lifecycle_event" / "fetch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "PASS"
    assert manifest["acceptedAtEtPresentCount"] == 0
    assert manifest["acceptedAtEtMissingCount"] == manifest["rawRecordCount"]
    assert manifest["acceptedAtEtAuditOnly"] is True


def test_raw_registry_failure_is_not_swallowed_and_marks_lifecycle_manifest_failed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline, cache_root = _pipeline(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        _fake_fmp_request([]),
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.fetch_sec_submission_bytes",
        _fake_sec_bytes,
    )
    monkeypatch.setattr(
        pipeline,
        "_register_declaration",
        lambda *_args: (_ for _ in ()).throw(RuntimeError("synthetic registry outage")),
    )

    with pytest.raises(RuntimeError, match="raw_registry 注册失败"):
        pipeline.run_dataset("us_acs_lifecycle_event")

    manifest = json.loads((cache_root / "us_acs_lifecycle_event" / "fetch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "FAILED"
    assert manifest["rawRegistryStatus"] == "FAILED"
    assert any("raw_registry_registration_failed" in value for value in manifest["lifecycleGateErrors"])


def test_register_all_collects_failures_after_strict_registration(
    monkeypatch: pytest.MonkeyPatch,
):
    config = {
        "defaults": {},
        "datasets": {"good": {}, "bad": {}},
    }
    pipeline = FmpPipeline(config=config)

    def register(name: str, _config: dict[str, Any]) -> str:
        if name == "bad":
            raise RuntimeError("synthetic registry outage")
        return "created"

    monkeypatch.setattr(pipeline, "_register_declaration", register)
    result = pipeline.register_all_declarations()

    assert result["created"] == 1
    assert result["updated"] == 0
    assert result["failed"] == ["bad: synthetic registry outage"]


def test_register_all_cli_exits_nonzero_when_any_declaration_fails(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        FmpPipeline,
        "register_all_declarations",
        lambda _self: {
            "created": 1,
            "updated": 0,
            "failed": ["bad: synthetic registry outage"],
        },
    )

    result = CliRunner().invoke(cli, ["register-all"])

    assert result.exit_code == 1
    assert "failed=1" in result.output
    assert "synthetic registry outage" in result.output


def test_sec_download_requires_user_agent_and_retries_with_fake_network(
    monkeypatch: pytest.MonkeyPatch,
):
    url = "https://www.sec.gov/Archives/example.txt"
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(RuntimeError, match="SEC_USER_AGENT"):
        fetch_sec_submission_bytes(url, max_retries=0)

    monkeypatch.setenv("SEC_USER_AGENT", "AQH research ops@example.com")
    attempts: list[str] = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def geturl(self) -> str:
            return url

        def read(self, _limit: int) -> bytes:
            return b"exact-sec-bytes"

    def fake_urlopen(request_obj, **_kwargs):
        attempts.append(str(request_obj.get_header("User-agent")))
        if len(attempts) == 1:
            raise urllib.error.URLError("temporary")
        return FakeResponse()

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.urllib.request.urlopen",
        fake_urlopen,
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.time.sleep",
        lambda _seconds: None,
    )

    body = fetch_sec_submission_bytes(url, max_retries=1, timeout=1)

    assert body == b"exact-sec-bytes"
    assert attempts == [
        "AQH research ops@example.com",
        "AQH research ops@example.com",
    ]


def test_sec_download_rejects_redirect_to_different_accession_root(
    monkeypatch: pytest.MonkeyPatch,
):
    source_url = (
        "https://www.sec.gov/Archives/edgar/data/1354457/"
        "000135445722000525/xslF25X02/primary_doc.xml"
    )
    redirected_url = (
        "https://www.sec.gov/Archives/edgar/data/1354457/"
        "000135445722000526/xslF25X02/primary_doc.xml"
    )
    monkeypatch.setenv("SEC_USER_AGENT", "AQH research ops@example.com")

    class RedirectedResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def geturl(self) -> str:
            return redirected_url

        def read(self, _limit: int) -> bytes:
            return b"must-not-be-accepted"

    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.urllib.request.urlopen",
        lambda *_args, **_kwargs: RedirectedResponse(),
    )

    with pytest.raises(RuntimeError, match="redirect 跨"):
        fetch_sec_submission_bytes(
            source_url,
            max_retries=0,
            required_archive_root_url=source_url,
        )
