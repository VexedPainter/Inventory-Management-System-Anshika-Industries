"""
dataset_manager.py
==================
Enterprise Dataset Upload, Dry-Run Validation, Fuzzy Column Mapping,
MERGE/REPLACE Atomic Apply with Pre-Import Backup, Rollback/Restore,
and Background Metric Recomputation.
"""

import io
import os
import re
import csv
import json
import uuid
import zipfile
import datetime
import threading
from difflib import SequenceMatcher
from typing import Dict, Any, List, Optional, Tuple

import pandas as pd
from sqlalchemy.orm import Session

from database import (
    SessionLocal, Inventory, Vendor, Customer, StockMovement,
    Procurement, POItem, SalesOrder, SalesOrderItem, Invoice, Payment,
    CycleCount, CycleCountItem, DocExtraction, Outbox, AuditLog,
    Dataset, PilotReading, AIChatLog,
)
from backup_manager import create_backup, restore_backup, BACKUP_DIR
from customer_capture import validate_gstin
from activity_tickets import create_activity_ticket

MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB

# In-memory background recompute job tracker
_RECOMPUTE_JOBS: Dict[str, Dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()

# Canonical schemas & column guides
TABLE_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "items": {
        "required": ["sku", "name", "quantity"],
        "columns": [
            ("sku", True, "string", "Unique part / SKU code", "MIG-CT-M8-12"),
            ("name", True, "string", "Item description", "M8 Contact Tip 1.2mm"),
            ("category", False, "string", "Product category", "MIG Welding"),
            ("unit", False, "string", "Unit of measure (pcs, kg, mtr)", "pcs"),
            ("location", False, "string", "Warehouse bin / rack", "R1-B01"),
            ("quantity", True, "integer", "Current on-hand stock (>= 0)", "120"),
            ("reorder_level", False, "integer", "Min threshold before LOW alert", "30"),
            ("reorder_qty", False, "integer", "Default PO batch quantity", "100"),
            ("unit_cost", False, "float", "Purchase cost per unit", "45.0"),
            ("selling_price", False, "float", "Selling price per unit", "75.0"),
            ("supplier_id", False, "string", "Supplier ID", "SUP-01"),
            ("hsn_code", False, "string", "4-8 digit Indian HSN tariff code", "8515"),
            ("gst_rate", False, "float", "GST % (e.g. 18)", "18"),
        ],
        "aliases": {
            "sku": ["sku", "part no", "part number", "item code", "item_code", "code", "material code", "part_no"],
            "name": ["name", "item name", "part name", "part description", "description", "product name", "title"],
            "category": ["category", "type", "group", "product group", "dept"],
            "unit": ["unit", "uom", "units"],
            "location": ["location", "bin", "rack", "bin location", "rack bin", "shelf"],
            "quantity": ["quantity", "qty", "stock", "on hand", "on_hand", "qty on hand", "balance", "available"],
            "reorder_level": ["reorder_level", "reorder level", "min level", "min stock", "min_qty", "rol"],
            "reorder_qty": ["reorder_qty", "reorder qty", "order qty", "roq", "batch qty"],
            "unit_cost": ["unit_cost", "unit cost", "cost", "cost price", "purchase price", "rate"],
            "selling_price": ["selling_price", "selling price", "price", "mrp", "sale price"],
            "supplier_id": ["supplier_id", "supplier", "vendor_id", "vendor"],
            "hsn_code": ["hsn_code", "hsn", "hsn code"],
            "gst_rate": ["gst_rate", "gst", "tax rate", "gst %"],
        },
    },
    "movements": {
        "required": ["sku", "type", "quantity"],
        "columns": [
            ("sku", True, "string", "SKU of moved item", "MIG-CT-M8-12"),
            ("type", True, "string", "IN, OUT, or ADJUST", "OUT"),
            ("quantity", True, "integer", "Units moved (> 0)", "15"),
            ("timestamp", False, "datetime", "ISO date/time of movement", "2026-11-01 10:30:00"),
            ("reference", False, "string", "PO, invoice, or job ref", "INV-101"),
            ("party", False, "string", "Customer or supplier name", "Hero Chassis"),
        ],
        "aliases": {
            "sku": ["sku", "part no", "item code", "code"],
            "type": ["type", "movement type", "txn type", "direction"],
            "quantity": ["quantity", "qty", "units", "moved qty"],
            "timestamp": ["timestamp", "date", "txn date", "movement date", "created_at"],
            "reference": ["reference", "ref", "doc no", "invoice_no", "po_no"],
            "party": ["party", "customer", "supplier", "account"],
        },
    },
    "suppliers": {
        "required": ["name"],
        "columns": [
            ("id", False, "string", "Unique supplier ID (e.g. SUP-01)", "SUP-01"),
            ("name", True, "string", "Supplier company name", "Binzel Precision India"),
            ("city", False, "string", "City", "Pune"),
            ("state", False, "string", "State", "Maharashtra"),
            ("phone", False, "string", "Contact phone", "9822011001"),
            ("lead_time_days", False, "integer", "Average delivery lead time (days)", "3"),
            ("rating", False, "float", "Supplier rating (0-5)", "4.7"),
            ("gstin", False, "string", "15-char GSTIN", "27AABCB1234F1Z5"),
        ],
        "aliases": {
            "id": ["id", "supplier_id", "vendor_id", "code"],
            "name": ["name", "supplier name", "vendor name", "company"],
            "city": ["city", "location", "town"],
            "state": ["state", "region"],
            "phone": ["phone", "mobile", "contact", "tel"],
            "lead_time_days": ["lead_time_days", "lead time", "lead_time", "delivery days"],
            "rating": ["rating", "score", "stars"],
            "gstin": ["gstin", "gst", "gst no"],
        },
    },
    "customers": {
        "required": ["name"],
        "columns": [
            ("name", True, "string", "Customer company name", "Hero Chassis Works"),
            ("gstin", False, "string", "15-char Indian GSTIN", "06AABCH1234F1Z2"),
            ("state", False, "string", "State (auto-derived if GSTIN valid)", "Haryana"),
            ("city", False, "string", "City", "Gurugram"),
            ("phone", False, "string", "Phone number", "9811144001"),
            ("credit_limit", False, "float", "Credit limit in INR", "500000"),
            ("credit_days", False, "integer", "Credit days", "30"),
        ],
        "aliases": {
            "name": ["name", "customer name", "client name", "company", "party"],
            "gstin": ["gstin", "gst", "gst no"],
            "state": ["state", "region"],
            "city": ["city", "town"],
            "phone": ["phone", "mobile", "contact"],
            "credit_limit": ["credit_limit", "credit limit", "limit"],
            "credit_days": ["credit_days", "credit days", "terms days"],
        },
    },
    "purchase_orders": {
        "required": ["po_number", "sku", "qty"],
        "columns": [
            ("po_number", True, "string", "PO number", "DS-PO-001"),
            ("supplier_id", False, "string", "Supplier ID", "SUP-01"),
            ("sku", True, "string", "Item SKU", "DS-CLEAN-01"),
            ("qty", True, "integer", "Ordered quantity", "60"),
            ("unit_cost", False, "float", "Unit cost", "160.0"),
            ("status", False, "string", "DRAFT, APPROVED, RECEIVED", "APPROVED"),
        ],
        "aliases": {
            "po_number": ["po_number", "po no", "po#", "order no"],
            "supplier_id": ["supplier_id", "supplier", "vendor_id", "vendor"],
            "sku": ["sku", "part no", "item code"],
            "qty": ["qty", "quantity", "ordered qty"],
            "unit_cost": ["unit_cost", "cost", "rate", "price"],
            "status": ["status", "po status"],
        },
    },
}


def generate_dataset_template(entity_type: str, fmt: str = "xlsx") -> Tuple[bytes, str, str]:
    """Generate CSV or multi-sheet XLSX template with sample row + Column Guide."""
    if entity_type not in TABLE_SCHEMAS:
        raise ValueError(f"Unsupported template type '{entity_type}'.")
    schema = TABLE_SCHEMAS[entity_type]
    cols = [c[0] for c in schema["columns"]]
    sample_row = {c[0]: c[4] for c in schema["columns"]}
    df_data = pd.DataFrame([sample_row], columns=cols)

    if fmt.lower() == "csv":
        buf = io.StringIO()
        df_data.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8"), f"template_{entity_type}.csv", "text/csv"

    guide_rows = [
        {
            "Column": c[0],
            "Required": "YES" if c[1] else "NO",
            "Type": c[2],
            "Meaning": c[3],
            "Example": c[4],
        }
        for c in schema["columns"]
    ]
    df_guide = pd.DataFrame(guide_rows)
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df_data.to_excel(writer, sheet_name="Data", index=False)
        df_guide.to_excel(writer, sheet_name="Column Guide", index=False)
    out.seek(0)
    return (
        out.getvalue(),
        f"template_{entity_type}.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def detect_file_type_by_content(file_bytes: bytes, filename: str) -> str:
    """
    Detect file type strictly by magic bytes / content, NOT just extension.
    Rejects macro-enabled workbooks (.xlsm / vbaProject.bin) and non-tabular binaries.
    """
    if len(file_bytes) > MAX_FILE_BYTES:
        raise ValueError(f"File '{filename}' exceeds 20 MB limit.")
    if len(file_bytes) == 0:
        raise ValueError(f"File '{filename}' is empty.")

    low_name = (filename or "").lower()
    if low_name.endswith(".xlsm"):
        raise ValueError(f"Macro-enabled workbook '{filename}' is rejected for security.")

    # ZIP / OOXML check (XLSX)
    if file_bytes[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                names = [n.lower() for n in zf.namelist()]
                if any("vbaproject.bin" in n or n.endswith(".bin") and "vba" in n for n in names):
                    raise ValueError(f"Workbook '{filename}' contains VBA macros and was rejected.")
                if any(n.startswith("xl/") for n in names) or "[content_types].xml" in names:
                    return "xlsx"
        except zipfile.BadZipFile:
            pass
        raise ValueError(f"File '{filename}' is a ZIP archive, not a valid XLSX workbook.")

    # OLE2 check (legacy XLS)
    if file_bytes[:8] == b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1":
        if b"_VBA_PROJECT" in file_bytes or b"VBA" in file_bytes[:4096]:
            raise ValueError(f"Legacy workbook '{filename}' contains macros and was rejected.")
        return "xls"

    # Reject common binary formats (PDF, PNG, JPEG, EXE)
    for sig in (b"%PDF", b"\x89PNG", b"\xff\xd8\xff", b"MZ", b"\x7fELF", b"GIF8"):
        if file_bytes.startswith(sig):
            raise ValueError(f"Unsupported binary file '{filename}'. Only CSV, XLSX, and XLS are allowed.")

    # Text / CSV check
    if b"\x00" in file_bytes[:2048]:
        raise ValueError(f"Binary content detected in '{filename}'. Only CSV, XLSX, and XLS are allowed.")
    try:
        sample = file_bytes[:4096].decode("utf-8")
    except UnicodeDecodeError:
        sample = file_bytes[:4096].decode("latin-1")

    if not any(d in sample for d in (",", ";", "\t", "\n")):
        raise ValueError(f"File '{filename}' does not appear to be a valid CSV.")
    return "csv"


def _clean_hdr(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(h).strip().lower()).strip()


def auto_detect_table_and_map(
    headers: List[str],
    sheet_name: str = "",
    override_table: Optional[str] = None,
    override_mapping: Optional[Dict[str, str]] = None,
) -> Tuple[str, Dict[str, str]]:
    """Auto-detect which table a sheet/file represents and fuzzy-map its columns."""
    clean_sheet = _clean_hdr(sheet_name)
    norm_headers = {_clean_hdr(h): str(h) for h in headers}

    best_table = override_table if override_table in TABLE_SCHEMAS else None
    if not best_table:
        # Check sheet name hints first
        if "movement" in clean_sheet or "history" in clean_sheet or "sales" in clean_sheet:
            best_table = "movements"
        elif "supplier" in clean_sheet or "vendor" in clean_sheet:
            best_table = "suppliers"
        elif "customer" in clean_sheet or "client" in clean_sheet:
            best_table = "customers"
        elif "purchase" in clean_sheet or clean_sheet in ("po", "pos", "purchase orders"):
            best_table = "purchase_orders"
        elif "item" in clean_sheet or "catalog" in clean_sheet or "inventory" in clean_sheet:
            best_table = "items"

    if not best_table:
        # Score against each schema's aliases
        scores: Dict[str, int] = {}
        for tbl, sch in TABLE_SCHEMAS.items():
            score = 0
            for canon, aliases in sch["aliases"].items():
                for nh in norm_headers:
                    if nh in aliases:
                        score += (3 if canon in sch["required"] else 1)
                        break
            scores[tbl] = score
        best_table = max(scores, key=lambda k: scores[k])

    schema = TABLE_SCHEMAS[best_table]
    mapping: Dict[str, str] = {}  # original_header -> canonical_field
    used_canon = set()

    for orig_h in headers:
        nh = _clean_hdr(orig_h)
        if override_mapping and orig_h in override_mapping:
            c_field = override_mapping[orig_h]
            if c_field:
                mapping[orig_h] = c_field
                used_canon.add(c_field)
            continue

        matched_canon = None
        best_sim = 0.0
        for canon, aliases in schema["aliases"].items():
            if canon in used_canon:
                continue
            if nh in aliases:
                matched_canon = canon
                best_sim = 1.0
                break
            for al in aliases:
                sim = SequenceMatcher(None, nh, al).ratio()
                if sim > best_sim and sim >= 0.78:
                    best_sim = sim
                    matched_canon = canon
        if matched_canon:
            mapping[orig_h] = matched_canon
            used_canon.add(matched_canon)

    return best_table, mapping


def parse_uploaded_tables(
    files: List[Tuple[str, bytes]],
    mapping_overrides: Optional[Dict[str, Dict[str, str]]] = None,
    table_overrides: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Parse one or more CSV/XLSX/XLS files into normalized table descriptors."""
    tables_out: List[Dict[str, Any]] = []
    for filename, file_bytes in files:
        ftype = detect_file_type_by_content(file_bytes, filename)
        if ftype == "csv":
            df = pd.read_csv(io.BytesIO(file_bytes))
            df = df.dropna(how="all")
            key = filename
            tbl, mp = auto_detect_table_and_map(
                list(df.columns),
                filename,
                override_table=(table_overrides or {}).get(key),
                override_mapping=(mapping_overrides or {}).get(key),
            )
            tables_out.append({"source_key": key, "filename": filename, "sheet": "CSV", "table": tbl, "mapping": mp, "df": df})
        else:
            xls = pd.ExcelFile(io.BytesIO(file_bytes))
            for sheet in xls.sheet_names:
                if _clean_hdr(sheet) in ("column guide", "guide", "readme", "instructions"):
                    continue
                df = xls.parse(sheet).dropna(how="all")
                if df.empty and len(df.columns) == 0:
                    continue
                key = f"{filename}::{sheet}"
                tbl, mp = auto_detect_table_and_map(
                    list(df.columns),
                    sheet,
                    override_table=(table_overrides or {}).get(key),
                    override_mapping=(mapping_overrides or {}).get(key),
                )
                tables_out.append({"source_key": key, "filename": filename, "sheet": sheet, "table": tbl, "mapping": mp, "df": df})
    return tables_out


def dry_run_dataset(
    db: Session,
    files: List[Tuple[str, bytes]],
    mode: str = "REPLACE",
    mapping_overrides: Optional[Dict[str, Dict[str, str]]] = None,
    table_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Validate uploaded tables and produce a full Data Quality + Diff report before saving."""
    parsed = parse_uploaded_tables(files, mapping_overrides, table_overrides)

    skipped_rows: List[Dict[str, Any]] = []
    warnings: List[str] = []
    fatal_errors: List[str] = []
    table_summaries: List[Dict[str, Any]] = []

    uploaded_supplier_ids = set()
    existing_supplier_ids = {v.id for v in db.query(Vendor.id).all()}
    existing_items_map = {it.sku: it for it in db.query(Inventory).filter(Inventory.is_active == True).all()}

    valid_tables: Dict[str, List[Dict[str, Any]]] = {k: [] for k in TABLE_SCHEMAS}

    # First pass: collect supplier IDs if suppliers sheet is present
    for entry in parsed:
        if entry["table"] == "suppliers":
            mp = entry["mapping"]
            inv_mp = {v: k for k, v in mp.items()}
            for _, row in entry["df"].iterrows():
                sid = str(row.get(inv_mp.get("id", ""), "")).strip()
                if sid and sid.lower() != "nan":
                    uploaded_supplier_ids.add(sid)

    total_rows_all = 0
    valid_rows_all = 0
    seen_skus = set()

    for entry in parsed:
        tbl = entry["table"]
        df = entry["df"]
        mp = entry["mapping"]
        inv_mp = {v: k for k, v in mp.items()}
        schema = TABLE_SCHEMAS[tbl]

        missing_req_cols = [r for r in schema["required"] if r not in inv_mp]
        if missing_req_cols:
            fatal_errors.append(f"{entry['source_key']} ({tbl}): missing required columns {missing_req_cols}")

        t_valid = 0
        t_total = len(df)
        total_rows_all += t_total

        for idx, row in df.iterrows():
            row_num = int(idx) + 2
            raw_dict = {str(k): (None if pd.isna(v) else v) for k, v in row.to_dict().items()}
            mapped = {}
            for canon, orig in inv_mp.items():
                val = raw_dict.get(orig)
                mapped[canon] = val

            reason = None
            if tbl == "items":
                sku = str(mapped.get("sku") or "").strip()
                name = str(mapped.get("name") or "").strip()
                try:
                    qty = int(float(mapped.get("quantity"))) if mapped.get("quantity") is not None else None
                except (ValueError, TypeError):
                    qty = None

                if not sku:
                    reason = "Missing required SKU"
                elif sku in seen_skus:
                    reason = f"Duplicate SKU '{sku}' in upload"
                elif not name:
                    reason = "Missing required Item Name"
                elif qty is None:
                    reason = "Invalid or missing quantity"
                elif qty < 0:
                    reason = f"Negative quantity ({qty})"
                else:
                    cost = float(mapped.get("unit_cost") or 0.0) if mapped.get("unit_cost") is not None else 0.0
                    if cost < 0:
                        reason = f"Negative unit_cost ({cost})"
                    else:
                        hsn = str(mapped.get("hsn_code") or "").strip()
                        if hsn and not re.match(r"^\d{4,8}$", hsn):
                            warnings.append(f"Items row {row_num} ({sku}): non-standard HSN '{hsn}'")
                        sup = str(mapped.get("supplier_id") or "").strip()
                        if sup and sup not in uploaded_supplier_ids and (mode == "REPLACE" or sup not in existing_supplier_ids):
                            warnings.append(f"Items row {row_num} ({sku}): unknown supplier '{sup}'")
                        if qty > 100000 or cost > 1000000:
                            warnings.append(f"Items row {row_num} ({sku}): outlier value (qty={qty}, cost={cost})")
                        seen_skus.add(sku)
                        mapped["sku"] = sku
                        mapped["name"] = name
                        mapped["quantity"] = qty
                        mapped["unit_cost"] = cost

            elif tbl == "movements":
                sku = str(mapped.get("sku") or "").strip()
                mtype = str(mapped.get("type") or "").strip().upper()
                try:
                    qty = int(float(mapped.get("quantity"))) if mapped.get("quantity") is not None else None
                except (ValueError, TypeError):
                    qty = None
                ts = str(mapped.get("timestamp") or "").strip()
                if not sku:
                    reason = "Missing SKU"
                elif mtype not in ("IN", "OUT", "ADJUST"):
                    reason = f"Invalid movement type '{mtype}'"
                elif qty is None or qty <= 0:
                    reason = f"Invalid movement quantity ({qty})"
                elif ts:
                    try:
                        pd.to_datetime(ts)
                    except Exception:
                        reason = f"Bad date '{ts}'"

            elif tbl == "suppliers":
                name = str(mapped.get("name") or "").strip()
                if not name:
                    reason = "Missing supplier name"
                gst = str(mapped.get("gstin") or "").strip()
                if gst:
                    ok_g, _, _ = validate_gstin(gst)
                    if not ok_g:
                        warnings.append(f"Suppliers row {row_num} ({name}): invalid GSTIN '{gst}'")

            elif tbl == "customers":
                name = str(mapped.get("name") or "").strip()
                if not name:
                    reason = "Missing customer name"
                gst = str(mapped.get("gstin") or "").strip()
                if gst:
                    ok_g, _, _ = validate_gstin(gst)
                    if not ok_g:
                        warnings.append(f"Customers row {row_num} ({name}): invalid GSTIN '{gst}'")

            elif tbl == "purchase_orders":
                po_no = str(mapped.get("po_number") or "").strip()
                sku = str(mapped.get("sku") or "").strip()
                try:
                    qty = int(float(mapped.get("qty"))) if mapped.get("qty") is not None else None
                except (ValueError, TypeError):
                    qty = None
                if not po_no or not sku:
                    reason = "Missing po_number or sku"
                elif qty is None or qty <= 0:
                    reason = f"Invalid PO qty ({qty})"

            if reason:
                skipped_rows.append({"table": tbl, "row": row_num, "reason": reason, "raw": raw_dict})
            else:
                t_valid += 1
                valid_rows_all += 1
                valid_tables[tbl].append(mapped)

        table_summaries.append({
            "source_key": entry["source_key"],
            "filename": entry["filename"],
            "sheet": entry["sheet"],
            "detected_table": tbl,
            "headers": [str(c) for c in df.columns],
            "mapping": mp,
            "total_rows": t_total,
            "valid_rows": t_valid,
            "skipped_rows": t_total - t_valid,
        })

    if valid_rows_all == 0:
        fatal_errors.append("No valid rows found across uploaded files.")

    # MERGE diff preview for items
    new_count = 0
    updated_count = 0
    unchanged_count = 0
    for it in valid_tables["items"]:
        ex = existing_items_map.get(it["sku"])
        if not ex:
            new_count += 1
        else:
            if ex.quantity != it["quantity"] or ex.name != it["name"]:
                updated_count += 1
            else:
                unchanged_count += 1

    quality_score = round(max(0.0, (valid_rows_all / max(1, total_rows_all)) * 100.0 - min(15.0, len(warnings) * 1.5)), 1)

    return {
        "can_apply": len(fatal_errors) == 0,
        "fatal_errors": fatal_errors,
        "warnings": warnings[:50],
        "warning_count": len(warnings),
        "quality_score": quality_score,
        "total_rows": total_rows_all,
        "valid_rows": valid_rows_all,
        "skipped_count": len(skipped_rows),
        "skipped_rows": skipped_rows[:100],
        "has_movement_history": len(valid_tables["movements"]) > 0,
        "merge_diff": {
            "new": new_count,
            "updated": updated_count,
            "unchanged": unchanged_count,
        },
        "tables": table_summaries,
        "row_counts": {k: len(v) for k, v in valid_tables.items()},
        "_valid_tables": valid_tables,
    }


def skipped_rows_to_csv(skipped_rows: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["table", "row", "reason", "raw_data"])
    for r in skipped_rows:
        writer.writerow([r.get("table"), r.get("row"), r.get("reason"), json.dumps(r.get("raw", {}))])
    return buf.getvalue()


def _run_recompute_job(job_id: str, dataset_name: str):
    """Background recomputation of reorder levels, forecasts, ABC/XYZ, KPIs, and WS refresh."""
    from preventive_intelligence import (
        compute_abc_xyz_classification,
        compute_business_kpis,
        detect_robust_z_anomalies,
        compute_portfolio_accuracy,
    )
    db = SessionLocal()
    try:
        with _JOBS_LOCK:
            _RECOMPUTE_JOBS[job_id] = {"job_id": job_id, "status": "RUNNING", "progress": 15, "stage": "Computing reorder levels"}

        items = db.query(Inventory).filter(Inventory.is_active == True).all()
        for it in items:
            if not it.reorder_level or it.reorder_level <= 0:
                it.reorder_level = max(5, int((it.quantity or 20) * 0.25))
        db.commit()

        with _JOBS_LOCK:
            _RECOMPUTE_JOBS[job_id].update({"progress": 45, "stage": "Computing ABC-XYZ & KPIs"})
        compute_abc_xyz_classification(db)
        compute_business_kpis(db)

        with _JOBS_LOCK:
            _RECOMPUTE_JOBS[job_id].update({"progress": 75, "stage": "Computing Forecasts & Anomalies"})
        detect_robust_z_anomalies(db)
        compute_portfolio_accuracy(db)

        with _JOBS_LOCK:
            _RECOMPUTE_JOBS[job_id].update({"status": "DONE", "progress": 100, "stage": f"Dataset '{dataset_name}' ready"})
    except Exception as e:
        with _JOBS_LOCK:
            _RECOMPUTE_JOBS[job_id] = {"job_id": job_id, "status": "FAILED", "progress": 100, "stage": str(e)}
    finally:
        db.close()


def get_recompute_job_status(job_id: str) -> Dict[str, Any]:
    with _JOBS_LOCK:
        return dict(_RECOMPUTE_JOBS.get(job_id, {"job_id": job_id, "status": "UNKNOWN", "progress": 0, "stage": ""}))


def apply_dataset(
    db: Session,
    *,
    dataset_name: str,
    files: List[Tuple[str, bytes]],
    mode: str = "REPLACE",
    confirm_name: Optional[str] = None,
    mapping_overrides: Optional[Dict[str, Dict[str, str]]] = None,
    table_overrides: Optional[Dict[str, str]] = None,
    actor_username: str = "admin",
    simulate_failure: bool = False,
) -> Dict[str, Any]:
    """
    Apply a validated dataset atomically:
    - Requires confirm_name == dataset_name in REPLACE mode.
    - Takes a full SQLite/DB backup before touching any table.
    - Applies all tables in one DB transaction (all or nothing).
    - Creates Dataset registry row, AuditLog, and AD-... ActivityTicket.
    """
    clean_mode = (mode or "REPLACE").upper()
    if clean_mode not in ("REPLACE", "MERGE"):
        raise ValueError("Mode must be REPLACE or MERGE.")
    if not dataset_name or not dataset_name.strip():
        raise ValueError("Dataset name is required.")
    clean_name = dataset_name.strip()

    if clean_mode == "REPLACE" and (confirm_name or "").strip() != clean_name:
        raise ValueError("REPLACE mode requires typing the exact dataset name to confirm.")

    dry = dry_run_dataset(db, files, mode=clean_mode, mapping_overrides=mapping_overrides, table_overrides=table_overrides)
    if not dry["can_apply"]:
        raise ValueError("; ".join(dry["fatal_errors"]))

    # 1. Always take a full backup BEFORE mutating data
    backup_res = create_backup(tag=f"pre_{clean_mode.lower()}")
    backup_filename = backup_res["filename"]
    valid_tables = dry["_valid_tables"]
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    try:
        if clean_mode == "REPLACE":
            # Clear all operational/master tables so zero old demo numbers remain
            db.query(Payment).delete()
            db.query(Invoice).delete()
            db.query(SalesOrderItem).delete()
            db.query(SalesOrder).delete()
            db.query(POItem).delete()
            db.query(Procurement).delete()
            db.query(CycleCountItem).delete()
            db.query(CycleCount).delete()
            db.query(DocExtraction).delete()
            db.query(Outbox).delete()
            db.query(PilotReading).delete()
            db.query(AIChatLog).delete()
            db.query(StockMovement).delete()
            db.query(Inventory).delete()
            db.query(Customer).delete()
            db.query(Vendor).delete()

        # 2. Insert Suppliers
        sup_map = {v.id: v for v in db.query(Vendor).all()}
        for s in valid_tables["suppliers"]:
            sid = str(s.get("id") or f"SUP-{len(sup_map) + 1:03d}").strip()
            sname = str(s["name"]).strip()
            if sid in sup_map:
                sup_map[sid].name = sname
                if s.get("city"):
                    sup_map[sid].city = str(s["city"])
            else:
                v = Vendor(
                    id=sid,
                    name=sname,
                    city=str(s.get("city") or "Delhi-NCR"),
                    state=str(s.get("state") or "Haryana"),
                    phone=str(s.get("phone") or ""),
                    lead_time_days=int(float(s.get("lead_time_days") or 3)),
                    rating=float(s.get("rating") or 4.5),
                    gstin=str(s.get("gstin") or "") or None,
                )
                db.add(v)
                sup_map[sid] = v
        db.flush()

        # 3. Insert / Merge Customers
        cust_by_name = {c.name.lower(): c for c in db.query(Customer).all()}
        for c in valid_tables["customers"]:
            cname = str(c["name"]).strip()
            gst = str(c.get("gstin") or "").strip().upper() or None
            _, derived_state, _ = validate_gstin(gst) if gst else (False, None, "")
            cstate = derived_state or str(c.get("state") or "Haryana")
            if cname.lower() not in cust_by_name:
                cust = Customer(
                    name=cname,
                    gstin=gst,
                    state=cstate,
                    city=str(c.get("city") or cstate),
                    phone=str(c.get("phone") or "") or None,
                    credit_limit=float(c.get("credit_limit") or 100000.0),
                    credit_days=int(float(c.get("credit_days") or 30)),
                    is_active=True,
                    status="ACTIVE",
                    source="dataset_upload",
                    created_by=actor_username,
                    created_at=now_iso,
                )
                db.add(cust)
                cust_by_name[cname.lower()] = cust
        db.flush()

        # 4. Insert / Merge Items
        item_by_sku = {it.sku: it for it in db.query(Inventory).all()}
        for it in valid_tables["items"]:
            sku = it["sku"]
            sup_id = str(it.get("supplier_id") or "").strip() or None
            if sup_id and sup_id not in sup_map:
                sup_id = None
            rl = it.get("reorder_level")
            rl_val = int(float(rl)) if rl is not None else max(5, int(it["quantity"] * 0.25))
            rq = it.get("reorder_qty")
            rq_val = int(float(rq)) if rq is not None else max(10, rl_val * 2)
            uc = float(it.get("unit_cost") or 0.0)
            sp = float(it.get("selling_price") or (uc * 1.35 if uc > 0 else 0.0))

            if sku in item_by_sku:
                ex = item_by_sku[sku]
                ex.name = it["name"]
                ex.quantity = it["quantity"]
                if it.get("category"):
                    ex.category = str(it["category"])
                if it.get("location"):
                    ex.location = str(it["location"])
                if rl is not None:
                    ex.reorder_level = rl_val
                if it.get("unit_cost") is not None:
                    ex.unit_cost = uc
                if it.get("selling_price") is not None:
                    ex.selling_price = sp
                ex.last_updated = now_iso
                ex.is_active = True
            else:
                new_it = Inventory(
                    sku=sku,
                    name=it["name"],
                    category=str(it.get("category") or "General Spares"),
                    unit=str(it.get("unit") or "pcs"),
                    location=str(it.get("location") or "R1-B1"),
                    quantity=it["quantity"],
                    reorder_level=rl_val,
                    reorder_qty=rq_val,
                    unit_cost=uc,
                    selling_price=sp,
                    supplier_id=sup_id,
                    hsn_code=str(it.get("hsn_code") or "8515"),
                    gst_rate=float(it.get("gst_rate") or 18.0),
                    last_updated=now_iso,
                    is_active=True,
                )
                db.add(new_it)
                item_by_sku[sku] = new_it
        db.flush()

        if simulate_failure:
            raise RuntimeError("Simulated failure midway during dataset import.")

        # 5. Insert Stock Movements
        for mv in valid_tables["movements"]:
            inv_it = item_by_sku.get(str(mv["sku"]).strip())
            if not inv_it:
                continue
            ts = str(mv.get("timestamp") or now_iso).strip()
            db.add(StockMovement(
                item_id=inv_it.id,
                type=str(mv["type"]).upper(),
                quantity=int(float(mv["quantity"])),
                reference=str(mv.get("reference") or "Dataset Import"),
                party=str(mv.get("party") or "Imported"),
                performed_by=actor_username,
                timestamp=ts[:19].replace("T", " "),
                balance_after=inv_it.quantity,
            ))

        # 6. Insert Purchase Orders
        po_by_no = {p.po_number: p for p in db.query(Procurement).all()}
        for po_row in valid_tables["purchase_orders"]:
            po_no = str(po_row["po_number"]).strip()
            inv_it = item_by_sku.get(str(po_row["sku"]).strip())
            if not inv_it:
                continue
            qty = int(float(po_row["qty"]))
            cost = float(po_row.get("unit_cost") or inv_it.unit_cost or 0.0)
            po_obj = po_by_no.get(po_no)
            if not po_obj:
                sup_id = str(po_row.get("supplier_id") or inv_it.supplier_id or "").strip()
                if sup_id not in sup_map:
                    sup_id = next(iter(sup_map.keys()), None)
                po_obj = Procurement(
                    po_number=po_no,
                    supplier_id=sup_id,
                    status=str(po_row.get("status") or "APPROVED").upper(),
                    created_at=now_iso,
                    total_value=0.0,
                )
                db.add(po_obj)
                db.flush()
                po_by_no[po_no] = po_obj
            db.add(POItem(po_id=po_obj.id, item_id=inv_it.id, qty=qty, unit_cost=cost))
            po_obj.total_value = round((po_obj.total_value or 0.0) + qty * cost, 2)

        # 7. Archive previous ACTIVE datasets & record new Dataset
        for old_ds in db.query(Dataset).filter(Dataset.status == "ACTIVE").all():
            old_ds.status = "ARCHIVED"

        final_counts = {
            "items": db.query(Inventory).filter(Inventory.is_active == True).count(),
            "suppliers": db.query(Vendor).count(),
            "customers": db.query(Customer).count(),
            "movements": db.query(StockMovement).count(),
            "purchase_orders": db.query(Procurement).count(),
        }
        ds_row = Dataset(
            name=clean_name,
            uploaded_by=actor_username,
            uploaded_at=now_iso,
            source_files=json.dumps([f[0] for f in files]),
            row_counts_json=json.dumps(final_counts),
            quality_score=dry["quality_score"],
            mode=clean_mode,
            status="ACTIVE",
            mapping_json=json.dumps({t["source_key"]: t["mapping"] for t in dry["tables"]}),
            is_synthetic=False,
            backup_filename=backup_filename,
        )
        db.add(ds_row)
        db.add(AuditLog(
            timestamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            action="DATASET_APPLIED",
            user=actor_username,
            target_id=clean_name,
            details=f"Applied dataset '{clean_name}' ({clean_mode}): {final_counts}. Backup: {backup_filename}",
        ))
        ticket = create_activity_ticket(
            db,
            actor_username=actor_username,
            actor_role="admin",
            action_type="DATASET_UPLOAD",
            entity_type="DATASET",
            entity_ref=clean_name,
            summary=f"{actor_username} applied dataset '{clean_name}' ({clean_mode}, {final_counts['items']} items)",
            status="DONE",
            meta={"dataset_name": clean_name, "mode": clean_mode, "counts": final_counts, "backup": backup_filename},
        )
        db.commit()
        db.refresh(ds_row)
        db.refresh(ticket)
    except Exception:
        db.rollback()
        raise

    job_id = f"recomp-{uuid.uuid4().hex[:8]}"
    threading.Thread(target=_run_recompute_job, args=(job_id, clean_name), daemon=True).start()

    return {
        "status": "success",
        "dataset": dataset_to_dict(ds_row),
        "ticket": ticket,
        "backup_filename": backup_filename,
        "recompute_job_id": job_id,
        "has_movement_history": dry["has_movement_history"],
    }


def dataset_to_dict(ds: Dataset) -> Dict[str, Any]:
    return {
        "id": ds.id,
        "name": ds.name,
        "uploaded_by": ds.uploaded_by,
        "uploaded_at": ds.uploaded_at,
        "source_files": json.loads(ds.source_files) if ds.source_files else [],
        "row_counts": json.loads(ds.row_counts_json) if ds.row_counts_json else {},
        "quality_score": ds.quality_score,
        "mode": ds.mode,
        "status": ds.status,
        "mapping": json.loads(ds.mapping_json) if ds.mapping_json else {},
        "is_synthetic": bool(ds.is_synthetic),
        "backup_filename": ds.backup_filename,
    }


def get_dataset_overview(db: Session) -> Dict[str, Any]:
    """Return active dataset summary, date range, stock value, and module coverage for all roles."""
    active = db.query(Dataset).filter(Dataset.status == "ACTIVE").order_by(Dataset.id.desc()).first()
    items = db.query(Inventory).filter(Inventory.is_active == True).all()
    categories = sorted({it.category for it in items if it.category})
    stock_val = round(sum((it.quantity or 0) * (it.unit_cost or 0.0) for it in items), 2)
    movs = db.query(StockMovement).order_by(StockMovement.timestamp.asc()).all()
    min_dt = movs[0].timestamp[:10] if movs else None
    max_dt = movs[-1].timestamp[:10] if movs else None
    items_with_history = len({m.item_id for m in movs if m.type == "OUT"})

    counts = {
        "items": len(items),
        "categories": len(categories),
        "suppliers": db.query(Vendor).count(),
        "customers": db.query(Customer).count(),
        "movements": len(movs),
        "purchase_orders": db.query(Procurement).count(),
    }

    return {
        "active_dataset": dataset_to_dict(active) if active else {
            "id": 0,
            "name": "Active Workspace Dataset",
            "uploaded_by": "system",
            "uploaded_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "row_counts": counts,
            "quality_score": 100.0,
            "mode": "SEED",
            "status": "ACTIVE",
            "is_synthetic": True,
        },
        "counts": counts,
        "categories": categories,
        "total_stock_value": stock_val,
        "movement_date_range": {"start": min_dt, "end": max_dt},
        "items_with_movement_history": items_with_history,
        "module_basis": {
            "forecasts": f"Forecasts use movement history ({min_dt or 'N/A'} to {max_dt or 'N/A'}) for {items_with_history} items.",
            "abc_xyz": f"ABC-XYZ classifies {len(items)} active SKUs across {len(categories)} categories.",
            "status_engine": f"Status & Reorders track {len(items)} SKUs and {counts['purchase_orders']} POs.",
        },
    }


def restore_previous_dataset(db: Session, dataset_id: int, actor_username: str = "admin") -> Dict[str, Any]:
    """Restore the pre-import backup associated with a Dataset upload (undo last import)."""
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise ValueError("Dataset record not found.")
    if not ds.backup_filename:
        raise ValueError("No pre-import backup snapshot recorded for this dataset.")

    path = os.path.join(BACKUP_DIR, os.path.basename(ds.backup_filename))
    if not os.path.exists(path):
        raise ValueError(f"Backup file '{ds.backup_filename}' not found on disk.")

    res = restore_backup(path, force=True)

    # Re-open fresh session after SQLite file swap
    fresh_db = SessionLocal()
    try:
        fresh_db.add(AuditLog(
            timestamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            action="DATASET_RESTORED",
            user=actor_username,
            target_id=ds.name,
            details=f"Restored pre-import snapshot '{ds.backup_filename}' (undo dataset '{ds.name}').",
        ))
        ticket = create_activity_ticket(
            fresh_db,
            actor_username=actor_username,
            actor_role="admin",
            action_type="DATASET_RESTORE",
            entity_type="DATASET",
            entity_ref=ds.name,
            summary=f"{actor_username} restored previous dataset (undo '{ds.name}')",
            status="DONE",
            commit=True,
        )
        return {"status": "success", "restored_from": ds.backup_filename, "ticket_no": ticket.ticket_no, "safety_snapshot": res.get("safety_snapshot")}
    finally:
        fresh_db.close()
