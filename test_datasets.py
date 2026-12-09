import os
import io
import time
import zipfile
import pytest
from fastapi.testclient import TestClient

os.environ["ALLOW_TEST_ROLE_HEADER"] = "true"
os.environ.pop("GROQ_API_KEY", None)

from app import app
from database import SessionLocal, init_db
from ai_copilot import run_fallback_agent

client = TestClient(app)

ADMIN = {"X-User-Role": "admin"}
MGR = {"X-User-Role": "manager"}
SK = {"X-User-Role": "storekeeper"}


def test_01_permissions_and_file_security():
    """Non-admin gets 403 on dataset write endpoints; overview is 200 for all; bad/macro/oversized rejected."""
    for h in (MGR, SK):
        assert client.get("/api/datasets", headers=h).status_code == 403
        assert client.get("/api/datasets/template?type=items&format=xlsx", headers=h).status_code == 403
        assert client.post("/api/datasets/reset-demo", headers=h).status_code == 403
        assert client.post("/api/datasets/1/restore", headers=h).status_code == 403
        assert client.get("/api/datasets/overview", headers=h).status_code == 200

    assert client.get("/api/datasets/overview", headers=ADMIN).status_code == 200

    # Template download works for admin
    tpl = client.get("/api/datasets/template?type=items&format=xlsx", headers=ADMIN)
    assert tpl.status_code == 200
    assert tpl.content[:2] == b"PK"

    # Reject PDF disguised as .csv
    bad_pdf = client.post(
        "/api/datasets/dry-run",
        headers=ADMIN,
        files={"files": ("fake.csv", b"%PDF-1.4 fake binary", "text/csv")},
    )
    assert bad_pdf.status_code == 400

    # Reject macro-enabled .xlsm
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/vbaProject.bin", b"macro")
        zf.writestr("[Content_Types].xml", b"<Types/>")
    bad_macro = client.post(
        "/api/datasets/dry-run",
        headers=ADMIN,
        files={"files": ("evil.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_macro.status_code == 400

    # Reject >20 MB
    too_big = b"sku,name,quantity\n" + (b"A,B,1\n" * 4_200_000)
    assert len(too_big) > 20 * 1024 * 1024
    res_big = client.post(
        "/api/datasets/dry-run",
        headers=ADMIN,
        files={"files": ("huge.csv", too_big, "text/csv")},
    )
    assert res_big.status_code == 400


def test_02_messy_csv_mapping_and_skipped_rows():
    """Messy CSV with renamed headers maps cleanly; bad rows are skipped with reasons & downloadable CSV."""
    with open("sample_datasets/messy.csv", "rb") as f:
        messy_bytes = f.read()

    dry = client.post(
        "/api/datasets/dry-run",
        headers=ADMIN,
        data={"mode": "MERGE"},
        files={"files": ("messy.csv", messy_bytes, "text/csv")},
    )
    assert dry.status_code == 200
    rep = dry.json()
    assert rep["can_apply"] is True
    assert rep["valid_rows"] == 3
    assert rep["skipped_count"] == 2
    assert rep["tables"][0]["detected_table"] == "items"
    mp = rep["tables"][0]["mapping"]
    assert mp.get("Part No") == "sku"
    assert mp.get("On Hand") == "quantity"
    assert rep["merge_diff"]["new"] == 3

    csv_res = client.post("/api/datasets/skipped-csv", headers=ADMIN, json={"skipped_rows": rep["skipped_rows"]})
    assert csv_res.status_code == 200
    assert "Negative quantity" in csv_res.text


def test_03_replace_multisheet_reactivity_rollback_and_restore():
    """
    Upload small_clean.xlsx -> REPLACE requires confirmation -> all screens & AI reflect ONLY new data ->
    simulate_failure rolls back cleanly -> restore returns previous dataset.
    """
    with open("sample_datasets/small_clean.xlsx", "rb") as f:
        xlsx_bytes = f.read()

    # 1. REPLACE without exact confirm_name -> 400
    bad_conf = client.post(
        "/api/datasets/apply",
        headers=ADMIN,
        data={"dataset_name": "Clean Welding Q4", "mode": "REPLACE", "confirm_name": "wrong"},
        files={"files": ("small_clean.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_conf.status_code == 400

    # 2. Failure midway -> rolled back, old data intact
    old_count = len(client.get("/api/inventory?limit=500", headers=ADMIN).json())
    fail_res = client.post(
        "/api/datasets/apply",
        headers=ADMIN,
        data={"dataset_name": "Fail Test", "mode": "REPLACE", "confirm_name": "Fail Test", "simulate_failure": "true"},
        files={"files": ("small_clean.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert fail_res.status_code == 500
    assert len(client.get("/api/inventory?limit=500", headers=ADMIN).json()) == old_count

    # 3. Apply REPLACE validly
    app_res = client.post(
        "/api/datasets/apply",
        headers=ADMIN,
        data={"dataset_name": "Clean Welding Q4", "mode": "REPLACE", "confirm_name": "Clean Welding Q4"},
        files={"files": ("small_clean.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert app_res.status_code == 200
    ds_id = app_res.json()["dataset"]["id"]
    assert app_res.json()["ticket_no"].startswith("AD-")

    # Every endpoint now shows ONLY the 5 new items, 3 suppliers, 2 customers, 1 PO
    inv = client.get("/api/inventory?limit=100", headers=ADMIN).json()
    skus = {i["sku"] for i in inv}
    assert skus == {"DS-CLEAN-01", "DS-CLEAN-02", "DS-CLEAN-03", "DS-CLEAN-04", "DS-CLEAN-05"}

    sups = client.get("/api/suppliers", headers=ADMIN).json()
    assert len(sups) == 3

    custs = client.get("/api/customers", headers=ADMIN).json()
    assert len(custs) == 2

    # ABC-XYZ and Forecast reflect the new dataset
    abc = client.get("/api/analytics/abc-xyz", headers=ADMIN).json()
    assert len(abc.get("items", [])) == 5

    # Honest forecast: DS-CLEAN-05 has 0 movements -> "Not enough history"
    fc_sparse = client.get("/api/analytics/forecast/DS-CLEAN-05", headers=ADMIN).json()
    assert fc_sparse["backtest_metrics"]["has_enough_history"] is False
    assert fc_sparse["backtest_metrics"]["history_status"] == "Not enough history"

    # AI answers with the active dataset name and counts
    db = SessionLocal()
    try:
        ai_ans = run_fallback_agent("which dataset are you using?", db, user="admin", role="admin")
        assert "Clean Welding Q4" in ai_ans["response"]
        assert "5" in ai_ans["response"]
    finally:
        db.close()

    # 4. MERGE diff check on same workbook -> all 5 unchanged
    dry_merge = client.post(
        "/api/datasets/dry-run",
        headers=ADMIN,
        data={"mode": "MERGE"},
        files={"files": ("small_clean.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert dry_merge.status_code == 200
    assert dry_merge.json()["merge_diff"]["unchanged"] == 5

    # 5. Undo / Restore previous dataset
    rest = client.post(f"/api/datasets/{ds_id}/restore", headers=ADMIN)
    assert rest.status_code == 200
    inv_restored = client.get("/api/inventory?limit=500", headers=ADMIN).json()
    assert len(inv_restored) == old_count


def test_04_large_5000_items_performance():
    """5,000-item CSV imports in reasonable time (<25s) and resets cleanly to demo."""
    with open("sample_datasets/large_5000_items.csv", "rb") as f:
        large_bytes = f.read()

    try:
        t0 = time.perf_counter()
        res = client.post(
            "/api/datasets/apply",
            headers=ADMIN,
            data={"dataset_name": "Large 5000 Catalog", "mode": "REPLACE", "confirm_name": "Large 5000 Catalog"},
            files={"files": ("large_5000_items.csv", large_bytes, "text/csv")},
        )
        elapsed = time.perf_counter() - t0
        assert res.status_code == 200
        assert res.json()["dataset"]["row_counts"]["items"] == 5000
        assert elapsed < 25.0, f"5000-item import took {elapsed:.2f}s"
    finally:
        # Always reset back to demo catalog so subsequent tests see the 62-item catalog
        reset_res = client.post("/api/datasets/reset-demo", headers=ADMIN)
        assert reset_res.status_code == 200
        assert reset_res.json()["dataset"]["row_counts"]["items"] == 62
