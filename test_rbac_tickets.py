import os
import re
import uuid
import datetime
import pytest
from fastapi.testclient import TestClient

os.environ["ALLOW_TEST_ROLE_HEADER"] = "true"

from app import app
from database import SessionLocal, Inventory, ActivityTicket

client = TestClient(app)

ADMIN = {"X-User-Role": "admin"}
MGR = {"X-User-Role": "manager"}
SK = {"X-User-Role": "storekeeper"}


# ─── 1. Server-Side Permission Matrix Test ────────────────────────────

PERMISSION_MATRIX = [
    # (method, path, body, admin_status, manager_status, storekeeper_status)
    ("GET", "/api/stats", None, 200, 200, 200),
    ("GET", "/api/dashboard", None, 200, 200, 200),
    ("GET", "/api/inventory", None, 200, 200, 200),
    ("GET", "/api/stock-movements", None, 200, 200, 200),
    ("GET", "/api/procurement", None, 200, 200, 200),
    ("GET", "/api/sales/orders", None, 200, 200, 200),
    ("GET", "/api/activity", None, 200, 200, 200),

    # Manager + Admin only (Storekeeper -> 403)
    ("GET", "/api/analytics/abc-xyz", None, 200, 200, 403),
    ("GET", "/api/analytics/kpis", None, 200, 200, 403),
    ("GET", "/api/analytics/anomalies", None, 200, 200, 403),
    ("GET", "/api/inventory/reorders", None, 200, 200, 403),
    ("GET", "/api/inventory/reorder-level-suggestions", None, 200, 200, 403),
    ("GET", "/api/inventory/dead-stock", None, 200, 200, 403),
    ("GET", "/api/suppliers", None, 200, 200, 403),
    ("GET", "/api/invoices", None, 200, 200, 403),
    ("GET", "/api/reports/owner-summary", None, 200, 200, 403),
    ("GET", "/api/reports/gst/gstr1", None, 200, 200, 403),
    ("GET", "/api/audit", None, 200, 200, 403),
    ("GET", "/api/business-impact/pilot-kpis", None, 200, 200, 403),
    ("GET", "/api/outbox", None, 200, 200, 403),
    ("GET", "/api/digest/latest", None, 200, 200, 403),
    ("POST", "/api/procurement", {"supplier_id": "V001", "items": []}, 200, 200, 403),
    ("POST", "/api/customers", {"name": "Matrix Test Co", "state": "Haryana", "city": "Gurugram"}, 200, 200, 403),

    # Admin only (Manager -> 403, Storekeeper -> 403)
    ("GET", "/api/users", None, 200, 403, 403),
    ("GET", "/api/backup/list", None, 200, 403, 403),
    ("GET", "/api/settings/automation", None, 200, 403, 403),
    ("GET", "/api/settings/service-level", None, 200, 403, 403),
    ("GET", "/api/ai/usage", None, 200, 403, 403),
    ("GET", "/api/security/overview", None, 200, 403, 403),
]


@pytest.mark.parametrize(
    "method,path,body,exp_admin,exp_mgr,exp_sk",
    PERMISSION_MATRIX,
    ids=[f"{m} {p}" for m, p, *_ in PERMISSION_MATRIX],
)
def test_permission_matrix(method, path, body, exp_admin, exp_mgr, exp_sk):
    os.environ["ALLOW_TEST_ROLE_HEADER"] = "true"
    for headers, expected in [(ADMIN, exp_admin), (MGR, exp_mgr), (SK, exp_sk)]:
        if method == "GET":
            res = client.get(path, headers=headers)
        else:
            res = client.post(path, json=body, headers=headers)
        assert res.status_code == expected, f"{method} {path} as {headers}: got {res.status_code}, expected {expected}: {res.text}"

    # Unauthenticated must get 401 when test header mode is off
    os.environ["ALLOW_TEST_ROLE_HEADER"] = "false"
    try:
        res_unauth = client.get(path) if method == "GET" else client.post(path, json=body)
        assert res_unauth.status_code == 401, f"Unauthenticated {method} {path} returned {res_unauth.status_code}"
    finally:
        os.environ["ALLOW_TEST_ROLE_HEADER"] = "true"


def test_storekeeper_network_responses_strip_financials():
    """Storekeeper responses must not contain prices, margins, revenue, or receivables."""
    dash = client.get("/api/dashboard", headers=SK).json()
    for forbidden in ("stock_value", "dead_stock_value", "pending_po_value", "sales_funnel", "receivables_ageing"):
        assert forbidden not in dash

    inv = client.get("/api/inventory?limit=5", headers=SK).json()
    if inv:
        for forbidden in ("unit_cost", "selling_price", "unit_price"):
            assert forbidden not in inv[0]

    pos = client.get("/api/procurement", headers=SK).json()
    if pos:
        assert "total_amount" not in pos[0]


# ─── 2. Ticket Format, Linking, Approval & Real-time WS ───────────────

def test_po_receipt_ticket_chain_and_ws():
    """Manager creates & approves PO -> Storekeeper receives -> SK ticket links to MG approval & pushes WS toast."""
    db = SessionLocal()
    item = db.query(Inventory).filter(Inventory.is_active == True).first()
    item_id = item.id
    item_sku = item.sku
    db.close()

    with client.websocket_connect("/ws?token=manager") as ws:
        # Drain initial welcome/stats messages
        ws.receive_json()

        po_res = client.post(
            "/api/procurement",
            headers=MGR,
            json={"supplier_id": "V001", "items": [{"item_id": item_id, "qty": 5}]},
        )
        assert po_res.status_code == 200
        po_data = po_res.json()
        po_id = po_data["id"]
        create_ticket = po_data["ticket_no"]
        assert re.match(r"^MG-\d{6}-\d{4}$", create_ticket)

        app_res = client.post(f"/api/procurement/{po_id}/approve", headers=MGR)
        assert app_res.status_code == 200
        approve_ticket = app_res.json()["ticket_no"]
        assert re.match(r"^MG-\d{6}-\d{4}$", approve_ticket)

        rec_res = client.post(f"/api/procurement/{po_id}/receive", headers=SK)
        assert rec_res.status_code == 200
        rec_ticket = rec_res.json()["ticket_no"]
        assert re.match(r"^SK-\d{6}-\d{4}$", rec_ticket)

        # Look for WS activity_ticket event for rec_ticket
        found_ws_toast = False
        for _ in range(25):
            msg = ws.receive_json()
            if msg.get("type") == "activity_ticket" and msg.get("data", {}).get("ticket_no") == rec_ticket:
                assert rec_ticket in msg.get("toast", "")
                assert item_sku in msg.get("data", {}).get("summary", "")
                found_ws_toast = True
                break
        assert found_ws_toast, "Did not receive WebSocket activity_ticket event for storekeeper PO receipt"

    # Admin can open full chain by pasting any ticket ID in the chain
    chain_res = client.get(f"/api/activity/{rec_ticket}", headers=ADMIN)
    assert chain_res.status_code == 200
    chain = chain_res.json()["chain"]
    nos = [t["ticket_no"] for t in chain]
    assert create_ticket in nos
    assert approve_ticket in nos
    assert rec_ticket in nos
    rec_row = [t for t in chain if t["ticket_no"] == rec_ticket][0]
    assert rec_row["parent_ticket_no"] == approve_ticket


def test_storekeeper_adjust_and_large_out_approval_workflow():
    """Storekeeper ADJUST & large Stock Out (>100) are held as PENDING_APPROVAL until Manager approves."""
    sku = f"ANI-TKT-{uuid.uuid4().hex[:6].upper()}"
    res_item = client.post(
        "/api/items",
        headers=ADMIN,
        json={
            "sku": sku,
            "name": "Ticket Workflow Test Tip",
            "category": "MIG Welding",
            "quantity": 200,
            "reorder_level": 20,
            "reorder_qty": 50,
        },
    )
    assert res_item.status_code == 200

    # 1. Storekeeper submits adjustment -> PENDING_APPROVAL, stock unchanged (200)
    adj1 = client.post(
        "/api/stock/adjust",
        headers=SK,
        json={"sku": sku, "quantity_change": -10, "reason": "Damaged in bin"},
    )
    assert adj1.status_code == 200
    assert adj1.json()["status"] == "pending_approval"
    t_rej = adj1.json()["ticket_no"]

    # Storekeeper cannot approve own ticket (403)
    assert client.post(f"/api/activity/{t_rej}/approve", headers=SK).status_code == 403

    # Manager rejects -> stock remains 200
    rej_res = client.post(f"/api/activity/{t_rej}/reject", headers=MGR, json={"reason": "Recount needed"})
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "REJECTED"
    inv1 = [i for i in client.get(f"/api/inventory?search={sku}", headers=MGR).json() if i["sku"] == sku][0]
    assert inv1["quantity"] == 200

    # 2. Storekeeper submits adjustment -> Manager approves -> stock becomes 190, chain linked
    adj2 = client.post(
        "/api/stock/adjust",
        headers=SK,
        json={"sku": sku, "quantity_change": -10, "reason": "Confirmed damage"},
    )
    t_app = adj2.json()["ticket_no"]
    app_res = client.post(f"/api/activity/{t_app}/approve", headers=MGR)
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    inv2 = [i for i in client.get(f"/api/inventory?search={sku}", headers=MGR).json() if i["sku"] == sku][0]
    assert inv2["quantity"] == 190

    chain = client.get(f"/api/activity/{t_app}", headers=ADMIN).json()["chain"]
    assert len(chain) == 2
    assert chain[0]["ticket_no"] == t_app
    assert chain[1]["parent_ticket_no"] == t_app

    # 3. Storekeeper Stock Out > 100 units -> PENDING_APPROVAL, stock unchanged (190) until approved
    out_big = client.post(
        "/api/stock/out",
        headers=SK,
        json={"sku": sku, "quantity": 120, "customer": "Big Line"},
    )
    assert out_big.status_code == 200
    assert out_big.json()["status"] == "pending_approval"
    t_big = out_big.json()["ticket_no"]

    inv3 = [i for i in client.get(f"/api/inventory?search={sku}", headers=MGR).json() if i["sku"] == sku][0]
    assert inv3["quantity"] == 190

    assert client.post(f"/api/activity/{t_big}/approve", headers=MGR).status_code == 200
    inv4 = [i for i in client.get(f"/api/inventory?search={sku}", headers=MGR).json() if i["sku"] == sku][0]
    assert inv4["quantity"] == 70

    # 4. Manager action is never held
    mgr_adj = client.post(
        "/api/stock/adjust",
        headers=MGR,
        json={"sku": sku, "quantity_change": 5, "reason": "Found extra box"},
    )
    assert mgr_adj.status_code == 200
    assert mgr_adj.json()["status"] == "success"
    assert mgr_adj.json()["current_quantity"] == 75


def test_ticket_visibility_and_non_reuse():
    """Storekeeper sees only own; Manager sees storekeeper + own; Admin sees all; Ticket numbers never reused."""
    # Admin creates a user-change or backup ticket (AD-...)
    b_res = client.post("/api/backup/create", headers=ADMIN, json={"tag": "vis-test"})
    assert b_res.status_code == 200
    ad_ticket = b_res.json()["ticket_no"]
    assert re.match(r"^AD-\d{6}-\d{4}$", ad_ticket)

    # Storekeeper cannot see AD ticket in list or detail
    sk_list = client.get("/api/activity?limit=100", headers=SK).json()
    assert all(t["actor_username"] == "storekeeper" for t in sk_list)
    assert client.get(f"/api/activity/{ad_ticket}", headers=SK).status_code == 403

    # Manager cannot see admin-only ticket
    mgr_list = client.get("/api/activity?limit=100", headers=MGR).json()
    assert all(t["actor_role"] in ("storekeeper", "manager") for t in mgr_list)
    assert client.get(f"/api/activity/{ad_ticket}", headers=MGR).status_code == 403

    # Admin sees all
    adm_list = client.get("/api/activity?limit=100", headers=ADMIN).json()
    assert any(t["ticket_no"] == ad_ticket for t in adm_list)

    # Ticket number non-reuse even if deleted
    db = SessionLocal()
    row = db.query(ActivityTicket).filter(ActivityTicket.ticket_no == ad_ticket).first()
    db.delete(row)
    db.commit()
    db.close()

    b_res2 = client.post("/api/backup/create", headers=ADMIN, json={"tag": "vis-test-2"})
    assert b_res2.status_code == 200
    assert b_res2.json()["ticket_no"] != ad_ticket
