"""Loss components, taxonomy, taggers, LLM gating, redaction, review queue,
read-only demo and accuracy metrics."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from app import bridge as B
from app import cause, config, db, tagging
from app.accuracy import metrics
from app.components import split_line
from app.redact import redact
from app.tagger import (KeywordTagger, LLMDisabledError, LLMOutputError, LLMTagger, StructuredTagger, TagInput,
                        build_payload, owners, parse_and_validate, reasons)

P = 50_00


@pytest.fixture
def fresh(loaded, tmp_path):
    """A writable copy of the loaded synthetic database."""
    _, path, wb = loaded
    copy = tmp_path / "copy.db"
    shutil.copy(path, copy)
    c = db.connect(copy)
    yield c, copy, wb
    c.close()


def item(kind="refused", code=None, remarks=(), **kw):
    base = dict(component_id="X|S#" + kind, kind=kind, source_code=code, sku="SYN-SKU-01", qty_ordered=100,
                qty_dispatched=100, qty_rejected=10, qty_component=10, remark_texts=list(remarks),
                dates={"batch_expiry": "2027-06-01", "delivery_date": "2026-11-10"}, buyer_min_shelf_days=60)
    base.update(kw)
    return TagInput(**base)


# --- loss components --------------------------------------------------------

def test_split_short_and_refused_sum_to_lost():
    c = split_line(30 * P, P, 100, 80, [(10, "DAMAGED", "GRN", 5)], "grn")
    assert [(x["kind"], x["value_paise"]) for x in c] == [("not_supplied", 20 * P), ("refused", 10 * P)]
    assert c[1]["source_code"] == "DAMAGED" and c[1]["src_row"] == 5


def test_split_caps_never_negative_and_residual_absorbs():
    c = split_line(15 * P, P, 100, 80, [(10, "DAMAGED", "GRN", 5)], "grn")      # less lost than short+refused
    assert sum(x["value_paise"] for x in c) == 15 * P and all(x["value_paise"] > 0 for x in c)
    c = split_line(35 * P + 7, P, 100, 80, [(10, "DAMAGED", "GRN", 5)], "grn")  # more lost than explained
    assert c[-1]["kind"] == "residual" and c[-1]["value_paise"] == 5 * P + 7


def test_split_unknown_dispatch_goes_to_residual_and_cancelled_whole():
    assert [x["kind"] for x in split_line(10 * P, P, 100, None, [], "grn")] == ["residual"]
    assert [x["kind"] for x in split_line(100 * P, P, 100, None, [], "cancelled")] == ["cancelled_expired"]
    assert [x["kind"] for x in split_line(100 * P, P, 100, 0, [], "expired")] == ["cancelled_expired"]
    assert split_line(-5, P, 100, 100, [], "grn") == [] and split_line(0, P, 100, 100, [], "grn") == []


def test_components_sum_to_lost_on_every_line(loaded):
    conn, _, _ = loaded
    bad = conn.execute("SELECT l.po_line_id, l.lost_paise, COALESCE(SUM(c.value_paise), 0) FROM ledger l "
                       "LEFT JOIN loss_component c USING (po_line_id) WHERE l.closed = 1 AND l.lost_paise > 0 "
                       "GROUP BY 1 HAVING l.lost_paise != COALESCE(SUM(c.value_paise), 0)").fetchall()
    assert bad == []
    assert conn.execute("SELECT COUNT(*) FROM loss_component WHERE value_paise <= 0").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM loss_component c JOIN ledger l USING (po_line_id) WHERE l.closed = 0").fetchone()[0] == 0


@pytest.mark.parametrize("basis", ["po_date", "appointment_date", "grn_date"])
def test_components_equal_bridge_lost_by_week_channel_warehouse(loaded, basis):
    conn, _, _ = loaded
    col = B.WEEK_COL[basis]
    br = B.bridge(conn, basis)
    for group, key in (("by_week", col), ("by_channel", "channel"), ("by_warehouse", "warehouse")):
        comp = dict(conn.execute(f"SELECT l.{key}, SUM(c.value_paise) FROM loss_component c JOIN ledger l USING (po_line_id) GROUP BY 1"))
        for g in br[group]:
            assert comp.get(g["key"], 0) == g["lost"], (basis, group, g["key"])
    s = cause.summary(conn, basis)
    assert s["balances"] and s["total_lost_paise"] == br["totals"]["lost"]


def test_cause_balances_under_filters(loaded):
    conn, _, _ = loaded
    meta_buyer = conn.execute("SELECT buyer FROM ledger WHERE lost_paise > 0 LIMIT 1").fetchone()[0]
    for f in ({"week": "2026-11-02"}, {"channel": "Marketplace (synthetic)"}, {"buyer": meta_buyer},
              {"warehouse": "Synthetic WH North", "week": "2026-10-26"}):
        assert cause.summary(conn, "po_date", **f)["balances"], f


def test_over_accepted_line_goes_to_data_quality(tmp_path):
    from tests.test_ingest_validator import header, line, write_wb
    from datetime import date
    from app.ledger import load_workbook
    g = [("G1", "PO-1", "A", date(2026, 11, 6), 10, 900, None, None)]
    path = write_wb(tmp_path / "o.xlsx", [header()], [line()], grns=g)
    c = db.connect(tmp_path / "o.db")
    load_workbook(path, c, as_of="2026-11-27")
    assert c.execute("SELECT COUNT(*) FROM dq_issue WHERE check_name = 'over_accepted'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM loss_component").fetchone()[0] == 0


# --- taxonomy ---------------------------------------------------------------

def test_taxonomy_loads_and_is_consistent():
    t = config.taxonomy()
    assert t["status"] == "PROPOSAL" and "unknown" in owners() and "unknown" in reasons()
    for code, m in t["codes"].items():
        assert m["owner"] in owners() and m["reason"] in reasons(), code
        assert m.get("short_dated_owner", m["owner"]) in owners()
    for r in t["keywords"]:
        assert r["owner"] in owners() and r["reason"] in reasons(), r["id"]
    for d in t["kind_defaults"].values():
        assert d["owner"] in owners() and d["reason"] in reasons()


# --- structured tagger --------------------------------------------------------

def test_structured_codes():
    s = StructuredTagger()
    assert (s.tag(item(code="DAMAGED")).owner, s.tag(item(code="DAMAGED")).reason) == ("transporter", "damage")
    assert s.tag(item(code="QTY_MISMATCH")).owner == "PO or data error"
    assert s.tag(item(code="DAMAGED")).confidence >= 0.7


def test_structured_short_dated_stock_is_superyou():
    s = StructuredTagger()
    fresh_lot = s.tag(item(code="NEAR_EXPIRY", dates={"batch_expiry": "2027-06-01", "delivery_date": "2026-11-10"}))
    short_lot = s.tag(item(code="SHELF_LIFE", dates={"batch_expiry": "2026-12-20", "delivery_date": "2026-11-10"}))
    assert fresh_lot.owner == "buyer warehouse" and short_lot.owner == "SuperYou warehouse"
    assert "batch expiry" in short_lot.evidence


def test_structured_kinds():
    s = StructuredTagger()
    assert s.tag(item("cancelled_expired", "cancelled")).owner == "buyer or platform team"
    e = s.tag(item("cancelled_expired", "expired"))
    assert e.owner == "unknown" and e.confidence < 0.7
    assert s.tag(item("refused", None)).needs_review
    assert s.tag(item("not_supplied")).confidence < 0.7


# --- keyword tagger -----------------------------------------------------------

def test_keyword_hinglish_and_shorthand():
    k = KeywordTagger()
    t = k.tag(item("not_supplied", remarks=["SYN-SKU-01: maal kam tha WH mein, 40 bheja"]))
    assert (t.owner, t.reason) == ("SuperYou warehouse", "short stock or under-supply") and not t.needs_review
    assert t.evidence == "SYN-SKU-01: maal kam tha WH mein, 40 bheja"
    assert k.tag(item("refused", remarks=["dmg 3 cs"])).reason == "damage"


def test_keyword_negation_uncertainty_conflict_and_kinds():
    k = KeywordTagger()
    assert k.tag(item("refused", remarks=["not damaged, but returned"])).owner == "unknown"
    unsure = k.tag(item("refused", remarks=["maybe damaged"]))
    assert unsure.reason == "damage" and unsure.needs_review
    two = k.tag(item("refused", remarks=["3 cs damaged and label wrong on rest"]))
    assert two.needs_review and two.confidence <= 0.6
    assert k.tag(item("not_supplied", remarks=["cartons damaged"])).owner == "unknown"  # damage rules not for not_supplied
    assert k.tag(item("refused", remarks=["pls check"])).owner == "unknown"


# --- LLM tagger ---------------------------------------------------------------

def test_llm_disabled_by_default():
    assert config.tagging()["llm_enabled"] is False
    with pytest.raises(LLMDisabledError, match="No data was sent"):
        LLMTagger(allow_external=True)


def test_llm_needs_all_three_gates(monkeypatch):
    s = dict(config.tagging(), llm_enabled=True)
    monkeypatch.setenv(s["llm_api_key_env"], "test-key")
    with pytest.raises(LLMDisabledError, match="--allow-external"):
        LLMTagger(allow_external=False, settings=s)
    monkeypatch.delenv(s["llm_api_key_env"])
    with pytest.raises(LLMDisabledError, match="not set"):
        LLMTagger(allow_external=True, settings=s)


def test_dry_run_payload_has_no_rupees_and_no_names(fresh):
    c, _, _ = fresh
    comp = c.execute("SELECT c.component_id, l.po_id, l.sku, l.buyer FROM loss_component c JOIN ledger l USING (po_line_id) "
                     "WHERE c.kind = 'not_supplied' LIMIT 1").fetchone()
    secret = f"{comp[2]}: call {comp[3]} driver Ramesh Kumar 98765 43210 or ops@buyer.example, truck MH 12 AB 1234"
    c.execute("DELETE FROM remark WHERE po_id = ?", (comp[1],))  # only the planted remark, so no keyword tag stops the chain
    c.execute("INSERT INTO remark (po_id, date, source, text) VALUES (?, '2026-11-20', 'test', ?)", (comp[1], secret))
    c.execute("DELETE FROM loss_tag")  # nothing is human-reviewed, so every low-confidence component gets a payload
    captured = []
    stats = tagging.run(c, "llm", dry_run=True, out=captured.append)
    text = "\n".join(captured)
    assert stats["dry_run"] and captured
    assert comp[3] not in text and "Ramesh" not in text and "98765" not in text and "ops@buyer" not in text and "MH 12" not in text
    assert "[ORG]" in text and "[PHONE]" in text and "[PERSON]" in text
    payloads = [json.loads(p.split("---\n", 1)[1]) for p in captured]
    for pl in payloads:
        assert not {"value", "value_paise", "lost_paise", "price", "unit_price_paise"} & set(pl)
        assert "₹" not in json.dumps(pl, ensure_ascii=False) and "paise" not in json.dumps(pl)
    assert c.execute("SELECT COUNT(*) FROM loss_tag").fetchone()[0] == 0  # dry run writes nothing


def test_payload_fields_have_no_rupee_value():
    assert set(build_payload(item())) == {"component_kind", "buyer_code", "sku", "quantities", "dates",
                                          "buyer_min_shelf_days", "remarks", "allowed_owners", "allowed_reasons"}


def test_json_validation_and_verbatim_evidence():
    it = item("refused", remarks=["3 cs crushed in transit"])
    ok = parse_and_validate(json.dumps({"owner": "transporter", "reason": "damage", "confidence": 0.9, "evidence": "crushed in transit"}), it)
    assert not ok.needs_review
    made_up = parse_and_validate(json.dumps({"owner": "transporter", "reason": "damage", "confidence": 0.9, "evidence": "boxes broken"}), it)
    assert made_up.needs_review
    for bad in ("not json", json.dumps({"owner": "transporter"}), json.dumps({"owner": "alien", "reason": "damage", "confidence": 0.9, "evidence": ""}),
                json.dumps({"owner": "transporter", "reason": "damage", "confidence": 1.5, "evidence": ""}),
                json.dumps({"owner": "transporter", "reason": "damage", "confidence": 0.9, "evidence": "", "extra": 1})):
        with pytest.raises(LLMOutputError):
            parse_and_validate(bad, it)


class FakeClient:
    model = "fake-model"

    def __init__(self):
        self.calls = []

    def complete(self, system, user, schema):
        self.calls.append(json.loads(user))
        rem = self.calls[-1]["remarks"]
        return json.dumps({"owner": "unknown", "reason": "unknown", "confidence": 0.4, "evidence": rem[0] if rem else ""})


def test_llm_runs_only_below_threshold_and_logs_model(fresh, monkeypatch):
    c, _, _ = fresh
    enabled = {"confidence_threshold": 0.7, "llm_enabled": True, "llm_provider": "anthropic", "llm_model": "fake-model",
               "llm_api_key_env": "SY_TEST_KEY", "prompt_version": "v-test"}
    monkeypatch.setattr(config, "tagging", lambda: enabled)
    monkeypatch.setenv("SY_TEST_KEY", "x")
    fake = FakeClient()
    stats = tagging.run(c, "llm", allow_external=True, llm_client=fake)
    n_low = c.execute("SELECT COUNT(*) FROM loss_tag WHERE needs_review = 1").fetchone()[0]
    assert len(fake.calls) == n_low > 0 and stats["tagged"] > len(fake.calls)
    row = c.execute("SELECT model_name, prompt_version FROM loss_tag WHERE tagger = 'llm' LIMIT 1").fetchone()
    assert row is None or tuple(row) == ("fake-model", "v-test")


# --- LLM provider gates (Part D) -------------------------------------------------

MOCK_SETTINGS = {"confidence_threshold": 0.7, "llm_enabled": False, "llm_provider": "mock", "llm_model": "mock",
                 "llm_api_key_env": "SY_UNSET_KEY", "prompt_version": "v-test"}


def test_env_flag_turns_llm_on_and_is_off_by_default(monkeypatch):
    monkeypatch.delenv("SUPERYOU_LLM_TAGGER", raising=False)
    with pytest.raises(LLMDisabledError, match="SUPERYOU_LLM_TAGGER"):
        LLMTagger(allow_external=True, settings=MOCK_SETTINGS)
    monkeypatch.setenv("SUPERYOU_LLM_TAGGER", "1")
    t = LLMTagger(allow_external=True, settings=MOCK_SETTINGS)
    assert "mock" in t.model
    with pytest.raises(LLMDisabledError, match="--allow-external"):
        LLMTagger(allow_external=False, settings=MOCK_SETTINGS)


def test_real_data_needs_nda_clearance(monkeypatch):
    monkeypatch.setenv("SUPERYOU_LLM_TAGGER", "1")
    monkeypatch.delenv("SUPERYOU_NDA_CLEARED_FOR_LLM", raising=False)
    with pytest.raises(LLMDisabledError, match="REAL"):
        LLMTagger(allow_external=True, settings=MOCK_SETTINGS, dataset_kind="real")
    LLMTagger(dry_run=True, settings=MOCK_SETTINGS, dataset_kind="real")   # dry run sends nothing: allowed
    monkeypatch.setenv("SUPERYOU_NDA_CLEARED_FOR_LLM", "yes")
    LLMTagger(allow_external=True, settings=MOCK_SETTINGS, dataset_kind="real")


def test_mock_provider_runs_end_to_end_without_auto_accepting(fresh, monkeypatch):
    from app.tagger import MockLLMClient
    c, _, _ = fresh
    monkeypatch.setenv("SUPERYOU_LLM_TAGGER", "1")
    monkeypatch.setattr(config, "tagging", lambda: MOCK_SETTINGS)
    mock = MockLLMClient()
    stats = tagging.run(c, "llm", allow_external=True, llm_client=mock)
    assert stats["llm_calls"] == len(mock.calls) > 0
    for payload in mock.calls:  # light context only: no values, totals or prices
        assert not {"value", "value_paise", "lost_paise", "price", "unit_price_paise", "total"} & set(payload)
    assert c.execute("SELECT COUNT(*) FROM loss_tag WHERE tagger = 'llm' AND status = 'auto'").fetchone()[0] == 0


# --- evidence rule ------------------------------------------------------------

class NoEvidenceTagger:
    """Confident but quotes nothing: must never be auto-accepted."""
    name = "fake"

    def tag(self, item):
        from app.tagger import TagOutput
        return TagOutput("transporter", "damage", 0.99, "   ", False, "fake")


def test_tag_without_evidence_is_never_auto_accepted(fresh):
    c, _, _ = fresh
    tagging.run(c, "keyword", taggers=[NoEvidenceTagger()])
    rows = c.execute("SELECT status, needs_review, evidence_text FROM loss_tag").fetchall()
    assert rows and all(r["status"] == "needs_review" and r["needs_review"] == 1 for r in rows)


def test_every_auto_tag_on_synthetic_data_quotes_evidence(loaded):
    conn, _, _ = loaded
    bad = conn.execute("SELECT COUNT(*) FROM loss_tag WHERE status = 'auto' AND TRIM(COALESCE(evidence_text, '')) = ''").fetchone()[0]
    assert bad == 0


# --- labelled set ---------------------------------------------------------------

def test_labelled_set_has_at_least_8_per_owner_and_reason(loaded):
    import csv
    from collections import Counter
    from scripts.generate_synthetic import gold_path
    conn, _, wb = loaded
    with open(gold_path(wb), encoding="utf-8") as fh:
        gold = list(csv.DictReader(fh))
    have = {r[0] for r in conn.execute("SELECT component_id FROM loss_component")}
    matched = [g for g in gold if g["component_id"] in have]
    owners_c, reasons_c = Counter(g["owner"] for g in matched), Counter(g["reason"] for g in matched)
    assert set(owners_c) == set(owners()) and set(reasons_c) == set(reasons())
    assert min(owners_c.values()) >= 8 and min(reasons_c.values()) >= 8, (owners_c, reasons_c)
    # Gold labels live in their own file, never in the workbook the tagger reads
    import openpyxl
    assert not any("gold" in n.lower() for n in openpyxl.load_workbook(wb, read_only=True).sheetnames)


def test_devanagari_and_shorthand_remarks():
    k = KeywordTagger()
    assert k.tag(item("not_supplied", remarks=["SYN-SKU-01: माल कम था गोदाम में"])).owner == "SuperYou warehouse"
    assert k.tag(item("not_supplied", remarks=["SYN-SKU-01: only 40 picked, rest not in bin"])).owner == "SuperYou warehouse"
    assert k.tag(item("not_supplied", remarks=["awaiting CM supply"])).owner == "contract manufacturer"
    assert k.tag(item("refused", remarks=["रास्ते में डिब्बे टूट गए"])).reason == "damage"


# --- redaction ----------------------------------------------------------------

@pytest.mark.parametrize("text,gone,token", [
    ("Call driver Ramesh Kumar on +91 98765 43210", ["Ramesh", "98765"], "[PHONE]"),
    ("Smt. Sunita Rao confirmed", ["Sunita"], "[PERSON]"),
    ("mail ops.team@example.co.in asap", ["ops.team"], "[EMAIL]"),
    ("Vehicle MH12AB1234 late; also DL-1C-AB-1234 and 22 BH 1234 AB", ["MH12AB1234", "DL-1C", "22 BH"], "[VEHICLE]"),
    ("Landline 022-2345 6789", ["2345"], "[PHONE]"),
    ("Ref 4500123456 pending", ["4500123456"], "[ID]"),
    ("SuperYou WH told Synthetic QC Buyer 1", ["SuperYou", "Synthetic QC Buyer 1"], "[ORG]"),
])
def test_redaction_indian_examples(text, gone, token):
    out = redact(text, ["Synthetic QC Buyer 1"])
    assert token in out and not any(g in out for g in gone), out


def test_redaction_keeps_useful_text():
    assert redact("SYN-SKU-02: 3 cs damaged, maal kam") == "SYN-SKU-02: 3 cs damaged, maal kam"


# --- review queue ---------------------------------------------------------------

def test_review_actions_and_audit(fresh):
    c, _, _ = fresh
    q = cause.review_queue(c)
    assert q["items"] and q["reviewed"] == 0 and q["waiting_paise"] > 0
    assert q["items"] == sorted(q["items"], key=lambda i: -i["value_paise"])
    a, b, d = (i["tag_id"] for i in q["items"][:3])
    cause.review(c, a, "confirm", note="looks right")
    cause.review(c, b, "change", owner="contract manufacturer", reason="short stock or under-supply")
    cause.review(c, d, "mark_unknown")
    rows = {r["id"]: r for r in c.execute("SELECT * FROM loss_tag WHERE id IN (?,?,?)", (a, b, d))}
    assert all(r["method"] == "human" and r["status"] == "reviewed" for r in rows.values())
    assert (rows[b]["owner"], rows[d]["owner"]) == ("contract manufacturer", "unknown") and rows[a]["reviewer_note"] == "looks right"
    assert c.execute("SELECT COUNT(*) FROM tag_audit").fetchone()[0] == 3
    assert cause.review_queue(c)["reviewed"] == 3
    with pytest.raises(cause.ReviewError):
        cause.review(c, a, "change", owner="nobody", reason="damage")
    with pytest.raises(cause.ReviewError):
        cause.review(c, a, "delete")


def test_human_tag_never_overwritten_by_retagging(fresh):
    c, _, _ = fresh
    tid = cause.review_queue(c)["items"][0]["tag_id"]
    cid = c.execute("SELECT component_id FROM loss_tag WHERE id = ?", (tid,)).fetchone()[0]
    cause.review(c, tid, "change", owner="contract manufacturer", reason="damage")
    stats = tagging.run(c, "keyword")
    row = c.execute("SELECT owner, reason, method FROM loss_tag WHERE component_id = ?", (cid,)).fetchone()
    assert tuple(row) == ("contract manufacturer", "damage", "human") and stats["kept_human"] == 1
    assert c.execute("SELECT COUNT(*) FROM loss_tag WHERE component_id = ?", (cid,)).fetchone()[0] == 1


def test_read_only_demo_blocks_review(fresh, monkeypatch):
    c, path, _ = fresh
    tid = cause.review_queue(c)["items"][0]["tag_id"]
    monkeypatch.setenv("SUPERYOU_READ_ONLY_DEMO", "1")
    with pytest.raises(cause.ReadOnlyError):
        cause.review(c, tid, "confirm")
    monkeypatch.setenv("SUPERYOU_DB", str(path))
    from app.api import app
    client = TestClient(app)
    r = client.post(f"/api/tags/{tid}/review", json={"action": "confirm"})
    assert r.status_code == 403 and "disabled on the hosted demo" in r.text
    assert client.get("/api/meta").json()["read_only"] is True
    monkeypatch.setenv("SUPERYOU_READ_ONLY_DEMO", "0")
    assert client.post(f"/api/tags/{tid}/review", json={"action": "confirm"}).status_code == 200


# --- accuracy -----------------------------------------------------------------

def test_accuracy_metrics_hand_computed():
    rows = [  # true owner/reason vs predicted, value in paise, method
        {"true_owner": "transporter", "true_reason": "damage", "pred_owner": "transporter", "pred_reason": "damage", "value_paise": 100, "method": "structured"},
        {"true_owner": "transporter", "true_reason": "damage", "pred_owner": "buyer warehouse", "pred_reason": "damage", "value_paise": 300, "method": "keyword"},
        {"true_owner": "buyer warehouse", "true_reason": "expiry or shelf life", "pred_owner": "buyer warehouse", "pred_reason": "expiry or shelf life", "value_paise": 200, "method": "keyword"},
        {"true_owner": "SuperYou warehouse", "true_reason": "short stock or under-supply", "pred_owner": "unknown", "pred_reason": "unknown", "value_paise": 400, "method": "structured"},
    ]
    m = metrics(rows)
    assert (m["n"], m["correct"], m["accuracy"]) == (4, 2, 0.5)
    assert m["owner_accuracy"] == 0.5 and m["reason_accuracy"] == 0.75
    assert m["rupee_weighted_accuracy"] == pytest.approx(300 / 1000)
    t = next(c for c in m["per_owner"] if c["label"] == "transporter")
    assert (t["support"], t["predicted"], t["correct"], t["precision"], t["recall"]) == (2, 1, 1, 1.0, 0.5)
    assert t["f1"] == pytest.approx(2 / 3)
    bw = next(c for c in m["per_owner"] if c["label"] == "buyer warehouse")
    assert (bw["precision"], bw["recall"]) == (0.5, 1.0)
    labels, matrix = m["confusion_owner"]["labels"], m["confusion_owner"]["matrix"]
    assert matrix[labels.index("transporter")][labels.index("buyer warehouse")] == 1
    assert {x["method"]: (x["n"], x["correct"]) for x in m["by_method"]} == {"keyword": (2, 1), "structured": (2, 1)}
    assert any("fewer than 5" in w for w in m["warnings"])


def test_accuracy_report_on_synthetic_gold(loaded):
    from app.accuracy import load_sample, report
    from scripts.generate_synthetic import gold_path
    conn, _, wb = loaded
    r = report(conn, load_sample(gold_path(wb)), "gold")
    assert r["n"] > 0 and r["synthetic"] and "not evidence of real accuracy" in r["warnings"][0]
    assert "too easy" in r["warnings"][1]
    assert 0 <= r["coverage"]["share_of_value"] <= 1


def test_gold_labels_are_not_loaded_into_tables(loaded):
    conn, _, _ = loaded
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert not any("gold" in t for t in tables)
    assert not conn.execute("SELECT COUNT(*) FROM dq_issue WHERE message LIKE '%gold%'").fetchone()[0]
