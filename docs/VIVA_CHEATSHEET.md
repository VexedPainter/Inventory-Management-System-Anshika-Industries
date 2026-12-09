# Anishka Inventory ERP — Viva Cheatsheet

## 1. Screens & Role Desks

### Warehouse Desk (Storekeeper)
- **What it is**: The Storekeeper's dedicated home screen showing today's receiving POs, pending dispatches, assigned cycle counts, quick Stock In/Out/Scan actions, and own activity tickets (`SK-*`).
- **What is hidden**: All prices, margins, revenue, receivables, supplier ratings, analytics, reports, users, settings, and audit logs (enforced on both UI and server).
- **Likely question**: *How do you prevent a storekeeper from seeing prices via DevTools?*
  **Answer**: The FastAPI backend strips `unit_cost`, `selling_price`, `margin`, `total_amount`, and financial keys from `/api/inventory`, `/api/procurement`, `/api/sales/orders`, `/api/dashboard`, and `/api/stats` for `storekeeper`, and returns `403` on financial/analytics/admin endpoints.

### Operations Desk (Manager)
- **What it is**: The Manager's home screen with an Approvals Queue (POs, cycle counts, held stock adjustments/large stock-outs, auto-created customers), live Storekeeper Activity feed, low-stock reorders, receivables, and supplier performance.
- **What is hidden**: User management, database backups, system settings, and demo reset (`403` on server).
- **Likely question**: *Why are storekeeper stock adjustments held for manager approval?*
  **Answer**: Adjustments (damage/loss) and Stock Outs > 100 units create a `PENDING_APPROVAL` ticket without mutating stock until a Manager approves, preventing unverified shrinkage.

### Control Room (Admin)
- **What it is**: The Admin's command center combining company-wide Activity Timeline across all roles, security events (failed logins/lockouts), user management, backups, AI token usage, and system health.
- **Likely question**: *How are actions traced across roles?*
  **Answer**: Every operation generates a monotonic `<ROLE>-<YYMMDD>-<4-digit>` ticket linked via `parent_ticket_no`, so pasting any ticket ID in the TopBar opens the full chronological chain.

### Inventory Catalog
- **What it is**: Searchable SKU ledger with bin locations, available vs reserved stock, reorder buffers, and live `OK / LOW / CRITICAL / OUT / DEAD` status chips.
- **Likely question**: *What is the difference between `quantity` and `available_quantity`?*
  **Answer**: `available_quantity = max(0, quantity - reserved_qty)`, where `reserved_qty` is stock locked by confirmed sales orders awaiting dispatch.

### Stock Movements
- **What it is**: Chronological ledger of all `IN`, `OUT`, and `ADJUST` movements with actor, reference, balance-after, and offline `client_id` idempotency.
- **Likely question**: *How do offline/retried mobile scans avoid double-counting?*
  **Answer**: Each movement carries a unique `client_id`; duplicate submissions return `idempotent_replay` without modifying stock.

### Purchase Orders & Challan Scanner
- **What it is**: End-to-end procurement from `DRAFT` -> `APPROVED` -> `PARTIALLY_RECEIVED` / `RECEIVED`, plus OCR delivery challan scanning and PO matching.
- **Likely question**: *How do you prevent duplicate auto-reorders?*
  **Answer**: `check_and_trigger_auto_reorder` checks for any open `DRAFT` or `APPROVED` PO containing the SKU before creating a new one.

### Sales, Quotes & Tax Invoices
- **What it is**: Manages customer Quotations, Confirmed Sales Orders (with credit-limit checks), Storekeeper Dispatches, GST Tax Invoices, and Payments.
- **Likely question**: *How does the system choose CGST+SGST vs IGST?*
  **Answer**: It compares the customer's state (derived from the first 2 digits of their GSTIN) with Anishka Industries' state (`Haryana`, code `06`): same state uses CGST + SGST (half each), different state uses IGST.

### Customers
- **What it is**: B2B client directory with automatic capture from quotes, sales orders, WhatsApp opt-ins, doc scans, and Ani AI chat; manual entry is only a fallback.
- **Likely question**: *How do you avoid duplicate customers during auto-capture?*
  **Answer**: `validate_and_dedupe_customer` checks exact GSTIN first, then fuzzy-matches normalized name + city/phone, linking to the existing record without overwriting it.

### Suppliers
- **What it is**: Approved welding OEM directory tracking lead times, star ratings, trust scores, risk levels, and open PO exposure.
- **Likely question**: *Where are supplier ratings used in automation?*
  **Answer**: Auto-approval only approves a PO if its value is `<= auto_approve_limit` AND the supplier's rating is `>= auto_approve_min_supplier_rating` (default 4.0).

### Reports & GST / Tally
- **What it is**: Statutory GSTR-1, HSN summary, Sales/Purchase registers, Tally XML vouchers, and PDF/Excel/CSV exports.
- **Likely question**: *Why are HSN codes tracked on every SKU?*
  **Answer**: Indian GST compliance requires grouping outward supplies by 4–8 digit HSN tariff codes in GSTR-1.

### Analytics & Demand Forecasting
- **What it is**: ABC-XYZ Pareto matrix, per-SKU multi-model forecast selection (Naive, MA-8w, SES, Holt's Trend, Croston-SBA), portfolio accuracy, and What-If simulator.
- **Likely question**: *Why not use Holt-Winters for all SKUs?*
  **Answer**: Seasonal Holt-Winters requires at least 2 full seasons of history; with 52 weeks or sparse spares, we truthfully select from SES, Holt's Trend, MA-8w, Naive, or Croston-SBA.

### Audit Trail, Users, Business Impact, Settings & Help
- **What they are**: Tamper-evident AuditLog, Argon2id RBAC User Accounts, Pilot KPI & ROI tracker, editable Governance Settings, and searchable Help & Glossary.
- **Likely question**: *Are settings changes tracked?*
  **Answer**: Yes, every `PUT /api/settings/automation` logs the changed keys and user in `audit_logs`.

---

## 2. Key Metrics & Rules

- **OK / LOW / CRITICAL / OUT / DEAD**: `OUT` when `qty = 0`; `CRITICAL` when `qty <= 50%` of `reorder_level`; `LOW` when `qty <= reorder_level`; `DEAD` when no `OUT` in `>= 60` days; else `OK`.
  *Q: Can those thresholds be tuned?* — Yes, `critical_ratio_pct` and `dead_stock_days` are editable in Settings and audited.
- **Reorder Level & Reorder Quantity**: Minimum stock trigger and default PO batch size (`smart_qty` adjusts for target days cover).
  *Q: How are reorder level suggestions computed?* — Based on 30-day average daily demand × (lead time + safety days); flagged when differing by >25%.
- **Safety Stock & Reorder Point (ROP)**: `Safety Stock = z * demand_std * sqrt(lead_time_days)`; `ROP = avg_daily_demand * lead_time_days + Safety Stock`.
  *Q: What is `z` for 95% service level?* — `1.645` (`1.282` for 90%, `2.054` for 98%).
- **ABC-XYZ**: `ABC` ranks annual consumption value (80%/15%/5%); `XYZ` measures weekly demand CV (`<=0.5`, `0.5-1.0`, `>1.0`).
  *Q: Which class needs tightest control?* — `AX` (high spend, steady demand) and `AZ` (high spend, erratic demand).
- **WAPE, Bias, MASE, Accuracy & Reliable Forecast**: `WAPE = sum(|A-F|)/sum(A)*100`; `Accuracy = 100 - WAPE`; `Bias = sum(F-A)/sum(A)*100`; `MASE = test_MAE / naive_in_sample_MAE`. Reliable if `WAPE <= 50%` and `sum(A) > 0`.
  *Q: Why use WAPE and MASE instead of MAPE?* — Weekly spare-part demand has zeros where MAPE divides by zero; WAPE weights by volume and MASE benchmarks against naive.
- **Inventory Turnover & Days of Inventory (DIO)**: `Turnover = Annualized COGS / Avg Inventory Value`; `DIO = 365 / Turnover`.
  *Q: Is higher turnover always better?* — Higher turnover frees working capital, provided fill rate stays high without stockouts.
- **Fill Rate & Stockout Count**: `Fill Rate` = % of SKUs/orders fulfilled without stockout; `Stockout Count` = active SKUs with `qty == 0`.
  *Q: How does Fill Rate relate to Safety Stock?* — Higher target service level increases safety stock, reducing stockouts and raising fill rate.
- **Working Capital Tied Up**: `sum(quantity * unit_cost)` across all active SKUs.
  *Q: How do you reduce tied-up capital?* — Identify `DEAD` stock and trim excessive `reorder_level`s on slow movers.
- **Receivables Ageing & Overdue**: Unpaid invoice balances bucketed into `0-30`, `31-60`, `61-90`, `90+` days; Overdue flags POs past `expected_date` or invoices past `credit_days`.
  *Q: What blocks a new sales order?* — Exceeding `customer.credit_limit` blocks confirmation unless a Manager enters an override reason.
- **GST (CGST/SGST/IGST) & HSN**: Intra-state (`Haryana`) splits GST 50/50 into CGST/SGST; inter-state charges IGST; HSN groups items for GSTR-1.
  *Q: How is state determined for new customers?* — Automatically from the first 2 digits of a Mod-36 checksum-validated GSTIN.
- **Auto-Approve, Outbox (Simulated) & Automation Status**: Auto-approve promotes low-risk DRAFT POs; Outbox queues emails/WhatsApp (`SIMULATED` offline); Automation Status tracks the APScheduler interval.
  *Q: Does simulated outbox send real emails?* — No, unless `SMTP_HOST` / WhatsApp tokens are configured; it logs the exact payload safely for audit.
- **Ticket ID & Approval Status**: `<ROLE>-<YYMMDD>-<4-digit>` (`SK`, `MG`, `AD`) with `DONE`, `PENDING_APPROVAL`, `APPROVED`, `REJECTED`.
  *Q: Are ticket numbers ever reused?* — Never; a monotonic daily counter in `app_settings` ensures deleted tickets are never reissued.
- **Ani Agent Tools**: Grounded tools (`search_items`, `get_low_stock`, `get_forecast`, `create_draft_po`, `create_customer`, etc.) with EN/HI/Hinglish offline fallback.
  *Q: Can Ani mutate data without permission?* — No; `storekeeper` is blocked from admin/manager write tools, and uncertain actions return a confirmation card.
