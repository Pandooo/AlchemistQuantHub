"""FMP/SEC 生命周期事件 PIT 解析契约回归。"""

from __future__ import annotations

import hashlib
from datetime import date

import pytest

from data.pipeline.sources.fmp.lifecycle import (
    apply_lifecycle_review_ledger,
    build_lifecycle_review_entry,
    classify_security_title,
    parse_lifecycle_review_ledger,
    parse_sec_lifecycle_events,
    select_pre_effective_p13_exit_session,
    serialize_lifecycle_review_entry,
)


def _filing(**overrides):
    row = {
        "symbol": "HGEN",
        "cik": "1580063",
        "filingDate": "2023-07-25",
        "acceptedDate": "2023-07-24 21:25:22",
        "formType": "8-K",
        "link": "https://www.sec.gov/Archives/edgar/data/1580063/000121465923009927/hgen-20230724.htm",
        "finalLink": "https://www.sec.gov/Archives/edgar/data/1580063/000121465923009927/0001214659-23-009927.txt",
        "securityTitle": "Common Stock",
    }
    row.update(overrides)
    return row


def _hgen_submission() -> bytes:
    return b"""<SEC-DOCUMENT>
<SEC-HEADER>
ACCESSION NUMBER: 0001214659-23-009927
CONFORMED SUBMISSION TYPE: 8-K
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing
</SEC-HEADER>
<DOCUMENT><TYPE>8-K<TEXT><html><body>
<p>Item 3.01 Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard.</p>
<p>The Panel notified the Company that trading in the Company's common stock will be suspended
at the open of business on Wednesday, July 26, 2023.</p>
</body></html></TEXT></DOCUMENT>
"""


def _gmblz_listed_security_excerpt() -> bytes:
    # SEC 原文中的同一上市证券名称/交易代码语境；解析器只允许在这个有界
    # trade + symbols 关系内把 GMBLZ 识别为 warrant。
    return b"""<SEC-DOCUMENT><DOCUMENT><TYPE>10-K<TEXT><html><body>
<p>Our Common Stock Purchase Warrants that trade on The Nasdaq Capital Market under the
symbols GMBLW and GMBLZ are governed by their respective warrant agreements.</p>
</body></html></TEXT></DOCUMENT>"""


def test_hgen_uses_filing_date_as_public_date_and_preserves_exact_sec_evidence():
    submission = _hgen_submission()
    events = parse_sec_lifecycle_events(_filing(), submission)

    assert len(events) == 1
    event = events[0]
    assert event.event_type == "primary_listing_suspension"
    assert event.extraction_status == "exit_candidate"
    assert event.accepted_at_et == "2023-07-24T21:25:22-04:00"
    assert event.source_filing_date == "2023-07-25"
    assert event.ann_date == event.source_filing_date
    assert event.ann_date != event.accepted_at_et[:10]
    assert event.effective_suspend_date == "2023-07-26"
    assert event.source_accession == "0001214659-23-009927"
    assert event.source_url == _filing()["finalLink"]
    assert event.source_sha256 == hashlib.sha256(submission).hexdigest()
    assert event.to_record()["ann_date"] == event.to_record()["source_filing_date"]


def test_hgen_has_no_p13_exit_session_strictly_before_effective_suspension():
    event = parse_sec_lifecycle_events(_filing(), _hgen_submission())[0]
    sessions = ["2023-07-24", "2023-07-25", "2023-07-26", "2023-07-27"]

    # filingDate=7/25 后的首个 session 是 7/26，已到生效日，不能用
    # acceptedDate=7/24 抢跑出一个 7/25 的回测成交。
    assert select_pre_effective_p13_exit_session(event, sessions) is None


def test_item_301_deficiency_notice_is_not_an_exit_oracle():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. On July 10, 2023, Nasdaq notified the Company that it did not comply with the
minimum bid price requirement. The Company has 180 calendar days to regain compliance.
</TEXT></DOCUMENT>"""

    event = parse_sec_lifecycle_events(_filing(), submission)[0]

    assert event.extraction_status == "no_exit"
    assert event.effective_suspend_date is None
    assert event.extraction_reason == "item_3_01_deficiency_only"


def test_conclusive_suspension_without_explicit_date_requires_review():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. Trading in the Company's common stock will be suspended at the open of business
on a date to be determined by Nasdaq.
</TEXT></DOCUMENT>"""

    event = parse_sec_lifecycle_events(_filing(), submission)[0]

    assert event.extraction_status == "review_required"
    assert event.effective_suspend_date is None
    assert event.extraction_reason == "conclusive_suspension_without_explicit_effective_date"


def test_conflicting_explicit_suspension_dates_require_review():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. Trading in the common stock will be suspended on July 20, 2023.
Trading in the warrants will be suspended on July 21, 2023.
</TEXT></DOCUMENT>"""

    event = parse_sec_lifecycle_events(_filing(), submission)[0]

    assert event.extraction_status == "review_required"
    assert event.effective_suspend_date is None
    assert event.extraction_reason == "conflicting_effective_suspension_dates"


def test_security_title_classification_prefers_warrant_over_common_stock_words():
    classification = classify_security_title("Common Stock Purchase Warrant")

    assert classification.security_type == "warrant"
    assert classification.is_non_common is True
    assert classification.classification_reason == "explicit_warrant_title"

    events = parse_sec_lifecycle_events(
        _filing(symbol="GMBLZ", securityTitle="Common Stock Purchase Warrant"),
        b"No Item 3.01 lifecycle event in this registration evidence.",
    )
    classifications = [event for event in events if event.event_type == "security_classification"]
    assert len(classifications) == 1
    assert classifications[0].extraction_status == "non_common"
    assert classifications[0].security_type == "warrant"
    assert classifications[0].ann_date == "2023-07-25"


def test_ticker_suffix_alone_never_classifies_a_security_as_non_common():
    common = classify_security_title("Class A Common Stock")
    events = parse_sec_lifecycle_events(
        _filing(symbol="EXAMZ", securityTitle="Class A Common Stock"),
        b"No lifecycle event.",
    )

    assert common.is_non_common is False
    assert [event.event_type for event in events] == ["primary_listing_suspension"]


def test_security_title_can_be_read_from_bounded_sec_xml_field():
    submission = b"""<ownershipDocument>
<securityTitle><value>Common Stock Purchase Warrant</value></securityTitle>
</ownershipDocument>"""
    events = parse_sec_lifecycle_events(
        _filing(securityTitle=None, formType="4"),
        submission,
    )

    classification = [event for event in events if event.event_type == "security_classification"][0]
    assert classification.security_title == "Common Stock Purchase Warrant"
    assert classification.security_type == "warrant"


def test_real_gmblz_listed_title_requires_trade_and_same_requested_symbol_context():
    filing = _filing(
        symbol="GMBLZ",
        cik="1451448",
        filingDate="2024-10-18",
        acceptedDate="2024-10-18 16:30:00",
        formType="10-K",
        securityTitle=None,
        finalLink="https://www.sec.gov/Archives/edgar/data/1451448/000149315224041234/form10-k.htm",
    )
    events = parse_sec_lifecycle_events(filing, _gmblz_listed_security_excerpt())

    classification = [event for event in events if event.event_type == "security_classification"]
    assert len(classification) == 1
    assert classification[0].extraction_status == "non_common"
    assert classification[0].security_type == "warrant"
    assert classification[0].security_title == "Common Stock Purchase Warrants"

    # GMBL 只是 GMBLW/GMBLZ 的前缀，不是同一 requested symbol。
    prefix_events = parse_sec_lifecycle_events(
        {**filing, "symbol": "GMBL"},
        _gmblz_listed_security_excerpt(),
    )
    assert [event.event_type for event in prefix_events] == ["primary_listing_suspension"]


def test_arbitrary_warrant_prose_is_not_bound_to_an_unrelated_trading_symbol():
    submission = b"""<DOCUMENT><TEXT>
The Company may issue common stock purchase warrants in future financing transactions.
The Company's common stock trades on Nasdaq under the symbol SAFE.
</TEXT></DOCUMENT>"""
    events = parse_sec_lifecycle_events(
        _filing(symbol="SAFE", securityTitle=None, formType="10-K"),
        submission,
    )

    assert [event.event_type for event in events] == ["primary_listing_suspension"]


@pytest.mark.parametrize(
    "conditional_context",
    [
        "Unless the Company appeals the determination, ",
        "The Company intends to appeal the determination. ",
        "The Company has requested a hearing, and the hearing request stays the suspension. ",
    ],
)
def test_conditional_appeal_or_hearing_stay_never_creates_effective_state(conditional_context: str):
    submission = f"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. {conditional_context}Trading in the Company's common stock will be suspended
at the open of business on Tuesday, August 1, 2023.
</TEXT></DOCUMENT>""".encode()

    event = parse_sec_lifecycle_events(_filing(), submission)[0]

    assert event.extraction_status == "review_required"
    assert event.effective_suspend_date is None
    assert event.extraction_reason == "conditional_appeal_or_hearing_stay"


def test_explicit_final_panel_decision_and_no_appeal_allows_dated_exit_candidate():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><DOCUMENT><TEXT>
Item 3.01. The Nasdaq Hearings Panel issued its final decision after the hearing.
The Company will not appeal. Trading in the Company's common stock will be suspended
at the open of business on Wednesday, July 26, 2023.
</TEXT></DOCUMENT>"""

    event = parse_sec_lifecycle_events(_filing(), submission)[0]

    assert event.extraction_status == "exit_candidate"
    assert event.effective_suspend_date == "2023-07-26"


def test_missing_filing_date_never_falls_back_to_accepted_date():
    event = parse_sec_lifecycle_events(
        _filing(filingDate=None),
        _hgen_submission(),
    )[0]

    assert event.accepted_at_et == "2023-07-24T21:25:22-04:00"
    assert event.source_filing_date is None
    assert event.ann_date is None
    assert event.extraction_status == "review_required"
    assert "missing_or_invalid_filingDate" in event.extraction_reason
    assert select_pre_effective_p13_exit_session(event, [date(2023, 7, 25)]) is None


def test_missing_accepted_date_is_audit_only_and_never_changes_public_date():
    event = parse_sec_lifecycle_events(
        _filing(acceptedDate=None),
        _hgen_submission(),
    )[0]

    assert event.accepted_at_et is None
    assert event.source_filing_date == "2023-07-25"
    assert event.ann_date == "2023-07-25"
    assert event.extraction_status == "exit_candidate"


def test_manual_review_ledger_is_exact_sha_bound_and_preserves_parser_values():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><TEXT>Item 3.01. Trading in the common stock will be suspended on a date
to be determined by Nasdaq.</TEXT>"""
    parser_record = parse_sec_lifecycle_events(_filing(), submission)[0].to_record()
    assert parser_record["extraction_status"] == "review_required"

    entry = build_lifecycle_review_entry(
        parser_record,
        decision="no_exit",
        reviewer="researcher@example.com",
        reviewed_at_utc="2026-07-16T03:00:00Z",
        rationale="官方原文未给出明确生效日，不生成退出事实。",
    )
    ledger = serialize_lifecycle_review_entry(entry)
    entries, ledger_sha = parse_lifecycle_review_ledger(ledger)
    resolved, audit = apply_lifecycle_review_ledger([parser_record], ledger)

    assert len(entries) == 1
    assert audit["reviewLedgerSha256"] == ledger_sha
    assert audit["reviewResolvedCount"] == 1
    assert audit["reviewUnresolvedCount"] == 0
    row = resolved[0]
    assert row["extraction_status"] == "no_exit"
    assert row["extraction_reason"] == "manual_review:no_exit"
    assert row["parser_extraction_status"] == "review_required"
    assert row["parser_extraction_reason"] == (
        "conclusive_suspension_without_explicit_effective_date"
    )
    assert row["review_decision"] == "no_exit"
    assert row["review_reviewer"] == "researcher@example.com"
    assert row["review_ledger_entry_sha256"] == entry["entry_sha256"]
    assert row["review_ledger_sha256"] == ledger_sha


def test_review_ledger_missing_or_wrong_exact_binding_stays_fail_closed():
    submission = b"""<SEC-HEADER>
ITEM INFORMATION: Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard
</SEC-HEADER><TEXT>Item 3.01. Trading in the common stock will be suspended on a date
to be determined by Nasdaq.</TEXT>"""
    parser_record = parse_sec_lifecycle_events(_filing(), submission)[0].to_record()
    unresolved, audit = apply_lifecycle_review_ledger([parser_record], None)
    assert unresolved[0]["extraction_status"] == "review_required"
    assert audit["reviewUnresolvedCount"] == 1

    entry = build_lifecycle_review_entry(
        parser_record,
        decision="no_exit",
        reviewer="researcher@example.com",
        reviewed_at_utc="2026-07-16T03:00:00+00:00",
        rationale="人工复核后确认无明确生效日。",
    )
    with pytest.raises(ValueError, match="末尾缺换行"):
        parse_lifecycle_review_ledger(serialize_lifecycle_review_entry(entry)[:-1])
    wrong_ledger = serialize_lifecycle_review_entry(
        build_lifecycle_review_entry(
            {**parser_record, "source_sha256": "0" * 64},
            decision="no_exit",
            reviewer="researcher@example.com",
            reviewed_at_utc="2026-07-16T03:00:00Z",
            rationale="绑定到另一份原文的测试裁定。",
        )
    )
    with pytest.raises(ValueError, match="orphan exact key"):
        apply_lifecycle_review_ledger([parser_record], wrong_ledger)
