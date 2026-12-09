import os
import uuid
import pytest
from fastapi.testclient import TestClient

os.environ["ALLOW_TEST_ROLE_HEADER"] = "true"
os.environ.pop("GROQ_API_KEY", None)

from app import app
from database import SessionLocal, Customer, Inventory
from customer_capture import (
    compute_gstin_checksum,
    validate_gstin,
    validate_and_dedupe_customer,
    auto_capture_customer,
)
from ai_copilot import run_fallback_agent

client = TestClient(app)

ADMIN = {"X-User-Role": "admin"}
MGR = {"X-User-Role": "manager"}
SK = {"X-User-Role": "storekeeper"}


def _make_valid_gstin(state_code: str, pan_suffix: str) -> str:
    prefix14 = f"{state_code}ABCDE{pan_suffix}F1Z"
    return prefix14 + compute_gstin_checksum(prefix14)


def test_gstin_checksum_and_state_derivation():
    valid_hr = _make_valid_gstin("06", "1234")
    ok, state, reason = validate_gstin(valid_hr)
    assert ok is True
    assert state == "Haryana"
    assert reason == "valid"

    valid_mh = _make_valid_gstin("27", "5678")
    ok2, state2, reason2 = validate_gstin(valid_mh)
    assert ok2 is True
    assert state2 == "Maharashtra"
    assert reason2 == "valid"

    # Bad checksum
    bad_chk = valid_hr[:-1] + ("0" if valid_hr[-1] != "0" else "1")
    ok_bad, state_bad, reason_bad = validate_gstin(bad_chk)
    assert ok_bad is False
    assert state_bad == "Haryana"
    assert reason_bad == "invalid_checksum"

    # Bad format
    ok_fmt, _, reason_fmt = validate_gstin("INVALID123")
    assert ok_fmt is False
    assert reason_fmt == "invalid_format"


def test_dedupe_and_never_overwrite():
    db = SessionLocal()
    try:
        gstin = _make_valid_gstin("06", "4321")
        res1 = auto_capture_customer(
            db,
            name="Apex Welding Works Pvt Ltd",
            gstin=gstin,
            city="Gurugram",
            phone="9811122233",
            contact_person="Vikram",
            source="test_suite",
            actor_username="manager",
            actor_role="manager",
            commit=True,
        )
        assert res1["action"] == "auto_created"
        c1 = res1["customer"]
        assert c1.status == "ACTIVE"
        assert c1.credit_limit == 0.0
        assert c1.payment_terms == "Advance"
        assert c1.auto_created is True
        assert c1.needs_review is True
        assert res1["ticket"] is not None
        assert "Customer auto-created:" in res1["toast"]

        # Same GSTIN with different name/phone -> links without overwriting
        res2 = auto_capture_customer(
            db,
            name="Apex Different Name",
            gstin=gstin,
            city="Faridabad",
            phone="9999988888",
            source="test_suite",
            actor_username="manager",
            actor_role="manager",
            commit=True,
        )
        assert res2["action"] == "linked"
        assert res2["customer"].id == c1.id
        db.refresh(c1)
        assert c1.name == "Apex Welding Works Pvt Ltd"

        # Fuzzy name + same city (without GSTIN) -> links without creating duplicate
        res3 = auto_capture_customer(
            db,
            name="Apex Welding Works Ltd",
            city="Gurugram",
            source="test_suite",
            actor_username="manager",
            actor_role="manager",
            commit=True,
        )
        assert res3["action"] == "linked"
        assert res3["customer"].id == c1.id
    finally:
        db.close()


def test_auto_vs_draft_paths_and_confirm_review():
    # Missing GSTIN -> PENDING_REVIEW draft via WhatsApp opt-in
    res_draft = client.post(
        "/api/customers/whatsapp-opt-in",
        headers=MGR,
        json={"name": f"Draft Fab {uuid.uuid4().hex[:5]}", "phone": "9876501234", "city": "Manesar"},
    )
    assert res_draft.status_code == 200
    d = res_draft.json()
    assert d["action"] == "draft_created"
    assert d["customer"]["status"] == "PENDING_REVIEW"
    assert d["customer"]["needs_review"] is True
    cust_id = d["customer"]["id"]

    # Manager one-click confirms with GSTIN & credit terms
    valid_up = _make_valid_gstin("09", "7788")
    res_conf = client.post(
        f"/api/customers/{cust_id}/confirm-review",
        headers=MGR,
        json={"gstin": valid_up, "credit_limit": 250000, "payment_terms": "Net 30"},
    )
    assert res_conf.status_code == 200
    c_upd = res_conf.json()["customer"]
    assert c_upd["status"] == "ACTIVE"
    assert c_upd["needs_review"] is False
    assert c_upd["state"] == "Uttar Pradesh"
    assert c_upd["credit_limit"] == 250000


def test_auto_capture_from_quote_and_doc_scanner():
    db = SessionLocal()
    item = db.query(Inventory).filter(Inventory.is_active == True).first()
    item_id = item.id
    db.close()

    # 1. Quote auto-capture with valid Maharashtra GSTIN (IGST state)
    mh_gstin = _make_valid_gstin("27", "8899")
    q_res = client.post(
        "/api/sales/orders",
        headers=MGR,
        json={
            "customer_name": f"Pune Robotics {uuid.uuid4().hex[:4]}",
            "customer_gstin": mh_gstin,
            "customer_city": "Pune",
            "customer_phone": "9822011223",
            "is_quote": True,
            "items": [{"item_id": item_id, "qty": 2, "unit_price": 150.0, "gst_rate": 18.0}],
        },
    )
    assert q_res.status_code == 200
    so = q_res.json()
    assert so["customer_state"] == "Maharashtra"

    # 2. Doc scanner customer PO / GST certificate
    scan_res = client.post(
        "/api/customers/scan-document",
        headers=MGR,
        data={
            "raw_text": f"Company: Bharat Torch Traders\nGSTIN: {_make_valid_gstin('07', '3344')}\nCity: New Delhi\nContact: Suresh\nPhone: +91 98100 55667"
        },
    )
    assert scan_res.status_code == 200
    sd = scan_res.json()
    assert sd["action"] == "auto_created"
    assert sd["customer"]["state"] == "Delhi"
    assert sd["ticket_no"].startswith("MG-")


def test_ai_create_customer_fallback_en_hi_hinglish():
    db = SessionLocal()
    try:
        gstin_en = _make_valid_gstin("06", "6543")
        res_en = run_fallback_agent(
            f"Add customer Sharma Auto Components {uuid.uuid4().hex[:4]}, GSTIN {gstin_en}, Gurugram, contact Rajesh 9876543210",
            db,
            user="manager",
            role="manager",
        )
        assert res_en["tool_calls"][0]["tool"] == "create_customer"
        assert res_en["proposed_action"] is None
        assert "Customer auto-created" in res_en["response"]

        # Missing GSTIN -> proposal card in Hinglish
        res_hi_lat = run_fallback_agent(
            f"customer add karo Verma Welding Works {uuid.uuid4().hex[:4]}, Faridabad, contact Amit 9811198111",
            db,
            user="manager",
            role="manager",
        )
        assert res_hi_lat["tool_calls"][0]["tool"] == "create_customer"
        assert res_hi_lat["proposed_action"] is not None
        assert res_hi_lat["proposed_action"]["endpoint"] == "/api/customers"

        # Hindi script
        res_hi = run_fallback_agent(
            f"नया ग्राहक जोड़ें गुप्ता इंजीनियरिंग {uuid.uuid4().hex[:4]}, पानीपत",
            db,
            user="manager",
            role="manager",
        )
        assert res_hi["tool_calls"][0]["tool"] == "create_customer"
        assert res_hi["proposed_action"] is not None

        # Storekeeper blocked in AI tool
        res_sk = run_fallback_agent(
            f"Add customer Blocked Co, GSTIN {_make_valid_gstin('06', '1122')}, Gurugram",
            db,
            user="storekeeper",
            role="storekeeper",
        )
        assert "Permission denied" in res_sk["response"]
    finally:
        db.close()


def test_storekeeper_cannot_create_customers_api():
    assert client.post("/api/customers", headers=SK, json={"name": "SK Blocked", "state": "Haryana", "city": "Gurugram"}).status_code == 403
    assert client.post("/api/customers/whatsapp-opt-in", headers=SK, json={"name": "SK Blocked", "phone": "9811100000"}).status_code == 403
    assert client.post("/api/customers/scan-document", headers=SK, data={"raw_text": "Company: Test"}).status_code == 403
    assert client.post("/api/customers/1/confirm-review", headers=SK, json={}).status_code == 403
