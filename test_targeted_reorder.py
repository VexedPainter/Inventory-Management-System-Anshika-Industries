from fastapi.testclient import TestClient
from app import app, SessionLocal, Inventory, AuditLog, Procurement, compute_items_status_map


client = TestClient(app)


def _login(username: str, password: str) -> dict:
    r = client.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200
    tok = r.json().get("access_token") or r.json().get("token")
    return {"Authorization": f"Bearer {tok}"}


def test_ai_reorder_only_out_of_stock_and_missing():
    hdr = _login("admin", "admin@2026")
    db = SessionLocal()
    try:
        items = db.query(Inventory).filter(Inventory.is_active == True).all()
        smap = compute_items_status_map(items, db)
        out_skus = {i.sku for i in items if smap.get(i.id) == "OUT"}
        crit_skus = {i.sku for i in items if smap.get(i.id) == "CRITICAL"}
    finally:
        db.close()

    assert out_skus, "Expected at least one OUT SKU in seeded DB"

    for prompt in ["reorder only the out of stocks", "reorder the missing stocks"]:
        res = client.post("/api/ai/chat", json={"message": prompt}, headers=hdr)
        assert res.status_code == 200
        body = res.json()
        prop = body.get("proposed_action")
        assert prop is not None, f"Expected proposed_action for {prompt!r}"
        assert prop["endpoint"] == "/api/procurement/reorder-by-status"
        assert prop["payload"]["status_filter"] == "OUT"
        proposed_skus = set(prop["payload"]["skus"])
        assert proposed_skus == out_skus
        assert proposed_skus.isdisjoint(crit_skus)
        for c_sku in crit_skus:
            assert c_sku not in body["response"]


def test_ai_reorder_only_critical():
    hdr = _login("admin", "admin@2026")
    db = SessionLocal()
    try:
        items = db.query(Inventory).filter(Inventory.is_active == True).all()
        smap = compute_items_status_map(items, db)
        out_skus = {i.sku for i in items if smap.get(i.id) == "OUT"}
        crit_skus = {i.sku for i in items if smap.get(i.id) == "CRITICAL"}
    finally:
        db.close()

    assert crit_skus, "Expected at least one CRITICAL SKU in seeded DB"

    for prompt in ["reorder critical stocks", "replace critical stocks"]:
        res = client.post("/api/ai/chat", json={"message": prompt}, headers=hdr)
        assert res.status_code == 200
        body = res.json()
        prop = body.get("proposed_action")
        assert prop is not None
        assert prop["payload"]["status_filter"] == "CRITICAL"
        proposed_skus = set(prop["payload"]["skus"])
        assert proposed_skus == crit_skus
        assert proposed_skus.isdisjoint(out_skus)


def test_execute_targeted_reorder_creates_pos_audit_and_inventory_badge():
    hdr_mgr = _login("manager", "manager@2026")
    hdr_sk = _login("storekeeper", "storekeeper@2026")

    # Storekeeper forbidden
    r_sk = client.post("/api/procurement/reorder-by-status", json={"status_filter": "OUT"}, headers=hdr_sk)
    assert r_sk.status_code == 403

    # Manager executes targeted OUT reorder
    r = client.post("/api/procurement/reorder-by-status", json={"status_filter": "OUT"}, headers=hdr_mgr)
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "success"
    assert data["status_filter"] == "OUT"
    assert data["reordered_count"] >= 1
    assert all(it["status"] == "OUT" for it in data["items"])
    reordered_skus = {it["sku"] for it in data["items"]}

    # Verify AuditLog recorded AI_TARGETED_REORDER
    db = SessionLocal()
    try:
        audit = db.query(AuditLog).filter(AuditLog.action == "AI_TARGETED_REORDER").order_by(AuditLog.id.desc()).first()
        assert audit is not None
        for sku in reordered_skus:
            assert sku in audit.details
    finally:
        db.close()

    # Verify /api/inventory shows open_po_number for reordered items
    inv_res = client.get("/api/inventory", headers=hdr_mgr)
    assert inv_res.status_code == 200
    inv_map = {row["sku"]: row for row in inv_res.json()}
    for sku in reordered_skus:
        assert inv_map[sku]["open_po_number"] in data["po_numbers"]
