# Documentation Report — Session Changes & Architecture Summary

**Project:** Anishka Inventory Management System  
**Date:** 2026-12-09  
**Test Suite:** 333 `pytest` tests passing · **Frontend Build:** `npm run build` passing (0 TypeScript errors, 17/17 screens, 88/88 `/api/` routes verified)

---

## 1. Role-Specific Home Desks & Server-Side RBAC
- **Backend Enforcement (`app.py`)**:
  - Protected `/api/stats`, `/api/dashboard`, `/api/charts/*`, `/api/inventory`, `/api/stock-movements`, `/api/procurement*`, `/api/sales/orders*` with `get_current_user` and stripped prices, margins, revenue, and receivables (`unit_cost`, `selling_price`, `unit_price`, `total_amount`, `total_valuation`, `sales_funnel`, `receivables_ageing`, etc.) for `storekeeper`.
  - Restricted `/api/analytics/*`, `/api/inventory/reorders`, `/api/inventory/reorder-level-suggestions`, `/api/inventory/dead-stock`, `/api/suppliers`, `/api/vendors`, `/api/invoices*`, `/api/outbox`, `/api/digest/latest`, `/api/export/*`, and `/api/pdf/*` (except dispatch notes) to `["admin", "manager"]` (`403` for storekeeper).
  - Restricted `/api/users*`, `/api/backup/*`, `/api/settings/automation`, `/api/settings/service-level`, `/api/ai/usage`, `/api/security/overview`, and `/api/datasets` write endpoints to `["admin"]` (`403` for manager & storekeeper).
- **Frontend Desks & Navigation**:
  - Created `frontend/src/views/WarehouseDeskView.tsx` (Storekeeper: today's POs to receive, pending dispatches, cycle counts, big Quick Actions for Stock In/Out/QR/Challan, recent own activity; zero financial UI).
  - Created `frontend/src/views/OperationsDeskView.tsx` (Manager: Approvals Queue for POs, cycle counts, pending stock tickets, and auto-created customers; Live Storekeeper Activity feed; low-stock reorders; receivables; supplier performance).
  - Created `frontend/src/views/ControlRoomView.tsx` (Admin: System Health, Security & Lockouts, User Accounts, AI Usage, Company-Wide Activity Timeline, Security Events, and Database Backups).
  - Updated `DashboardView.tsx`, `Sidebar.tsx`, `TopBar.tsx`, `App.tsx`, `InventoryCatalogView.tsx`, `ProcurementView.tsx`, and `SalesView.tsx` for strict role-based UI filtering and top-bar greetings + profile role badges.

## 2. Linked Activity Tickets & Stock Approval Workflow
- **Database & Helper (`database.py`, `upgrade_db_tickets.py`, `activity_tickets.py`)**:
  - Added `activity_tickets` table (`ActivityTicket` model) with monotonic, never-reused `<ROLE>-<YYMMDD>-<4-digit>` ticket numbers (`SK-...`, `MG-...`, `AD-...`) backed by `app_settings` daily sequence counters.
  - Wired `create_activity_ticket`, `find_parent_ticket_no`, and `broadcast_ticket_event` into stock in/out/adjust, PO create/approve/receive/cancel, challan scan confirm, cycle count submit/approve/reject, sales order confirm/dispatch/invoice, payment, customer create, reorder apply, user changes, backups, and dataset operations.
  - Linked chains via `parent_ticket_no` (e.g., Storekeeper `PO_RECEIVE` links to Manager `PO_APPROVE` which links to `PO_CREATE`).
- **Approval Hold Workflow**:
  - Storekeeper `POST /api/stock/adjust` and `POST /api/stock/out` exceeding `stock_out_approval_limit` (default `100` units) create `PENDING_APPROVAL` tickets without mutating stock until Manager/Admin approves via `POST /api/activity/{ticket_no}/approve` (or rejects via `/reject`). Manager/Admin actions execute immediately.
- **API & UI**:
  - Added `GET /api/activity` (role-scoped visibility + filters), `GET /api/activity/{ticket_no}` (full chronological chain), `POST /api/activity/{ticket_no}/approve` & `/reject`, and `GET /api/security/overview`.
  - Built `frontend/src/components/ActivityFeed.tsx` (avatar, role chip, summary, copyable ticket ID, status chip, filters, inline approve/reject) and `frontend/src/components/TicketTimelineDrawer.tsx`, triggered from the TopBar `"Paste ticket ID"` input or clicking any ticket, plus real-time WebSocket toast notifications.

## 3. Autonomous Customer Auto-Capture
- **Validation & Deduplication (`customer_capture.py`, `database.py`, `upgrade_db_customers.py`)**:
  - Added `status`, `auto_created`, `needs_review`, `source`, `payment_terms`, `confidence`, `created_by`, and `created_at` to `Customer`.
  - Implemented `validate_gstin` (regex + Mod-36 checksum + 2-digit Indian state code derivation for CGST/SGST vs IGST), `normalize_customer_name`, `normalize_phone`, and `validate_and_dedupe_customer` (exact GSTIN or fuzzy name + city/phone matching; never overwrites existing customers).
  - Implemented `auto_capture_customer`: confidence `>= 0.85` & valid GSTIN auto-creates `ACTIVE` (`credit_limit=0`, `payment_terms="Advance"`, `needs_review=True`) with an activity ticket & toast; lower confidence or missing/invalid GSTIN creates a `PENDING_REVIEW` draft.
- **Entry Points & AI Tool (`app.py`, `ai_copilot.py`)**:
  - Wired into `POST /api/sales/orders` (quotes/orders), `POST /api/customers/whatsapp-opt-in`, `POST /api/customers/scan-document` (reusing `doc_scanner.py`), and `POST /api/customers/{id}/confirm-review`.
  - Added `create_customer` tool to `TOOL_SCHEMAS`, `execute_tool`, and `_run_fallback_agent_impl` supporting English, Hindi, and Hinglish.
- **UI**: Updated `CustomersView.tsx` (`Auto-created` badge, `Needs review` filter, one-click `Confirm`, manual fallback button labeled `"Add manually (fallback)"`) and `OperationsDeskView.tsx` (`Review auto-created customers` queue).

## 4. Truthful Forecasting, Portfolio Accuracy & Synthetic Seeding
- **Multi-Model Selection & Metrics (`preventive_intelligence.py`)**:
  - Removed the misleading `"ExponentialSmoothing (Holt-Winters)"` label; implemented per-SKU validation selection across `Naive`, `Moving Average (8w)`, `Simple Exponential Smoothing`, `Holt's Linear Trend`, and `Croston-SBA` on an 8-week validation window, evaluated on a separate 8-week test window.
  - Added `bias` (%) and `mase` next to `wape`, `"Not enough history"` guards (`< 4` non-zero weeks), and `compute_portfolio_accuracy` (`GET /api/analytics/portfolio-accuracy`).
  - Updated `seed_twelve_month_analytics_history` with structured demand (`base * seasonal_factor [higher in Mar & Sep-Oct] * slow_trend * noise`), sporadic slow movers, injected anomalies, and `"synthetic demo data"` markers.
- **Measured Before / After (62 active SKUs)**:
  - **Before (unseeded DB)**: `mean_wape = 97.9%`, `median_wape = 100.0%`, `reliable_skus = 0 / 62`.
  - **After (unseeded DB)**: `mean_wape = 93.5%`, `median_wape = 100.0%`, `portfolio_wape = 100.0%`, `reliable_skus = 0 / 62`.
  - **After (with synthetic demo history)**: `mean_wape = 85.2%`, `median_wape = 100.0%`, `portfolio_wape = 65.2%`, `reliable_skus = 12 / 62`.
- **UI**: Added `Forecast Accuracy & Methods` tab in `AnalyticsView.tsx` with portfolio cards, per-SKU method/WAPE/Bias/MASE table, synthetic banner, and plain-language explanation box.

## 5. In-App Glossary, Editable Governance Settings & Viva Docs
- Created `frontend/src/data/glossary.ts` (25+ metrics/rules) and `frontend/src/components/InfoPopover.tsx` (`(i)` popovers across views).
- Made `critical_ratio_pct` (50%), `dead_stock_days` (60), `auto_approve_limit` (₹25,000), `auto_approve_min_supplier_rating` (4.0), and `stock_out_approval_limit` (100 units) editable & audited in `SettingsView.tsx` and `app.py`.
- Created `frontend/src/views/HelpGlossaryView.tsx` (all roles, searchable, with `Stock -> Status -> Auto PO -> Approval -> Receive -> Sell -> Invoice -> Payment -> Report` flow diagram).
- Created `docs/VIVA_CHEATSHEET.md` and `docs/VIVA_CHEATSHEET.pdf`.

## 6. Admin Dataset Upload Wizard, Registry & Overview
- Added `Dataset` model (`datasets` table) in `database.py` and `upgrade_db_datasets.py`, plus `sample_datasets/small_clean.xlsx`, `messy.csv`, and `large_5000_items.csv`.
- Built `dataset_manager.py`: CSV/XLSX templates with `Column Guide`, content-type detection (max 20 MB, macro/binary rejection), table auto-detection, fuzzy column mapping, dry-run QA report + skipped-rows CSV, `MERGE` diff / `REPLACE` name confirmation, pre-import backup, atomic apply, one-click `Undo / Restore`, `Reset to Demo Data`, background recomputation, and `Dataset Overview` (`DatasetOverviewView.tsx` + TopBar banner + `dataset_updated` WebSocket refresh + Ani `"which dataset are you using?"` response).

## 7. Automated Tests Added
- `test_rbac_tickets.py` (33 tests: route×role permission matrix, 401/403, financial stripping, WS ticket chains, approval holds, visibility, non-reuse).
- `test_customer_auto_capture.py` (6 tests: GSTIN checksum, state derivation, dedupe, auto vs draft, quote/scanner/WhatsApp, EN/HI/Hinglish AI fallback, storekeeper 403).
- `test_analytics_features.py` (`test_forecast_method_selection_bias_mase_and_portfolio`).
- `test_datasets.py` (4 tests: permissions/file-security, messy mapping & skipped CSV, multi-sheet `REPLACE` reactivity + rollback + restore + AI, 5,000-item performance).
