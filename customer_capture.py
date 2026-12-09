"""
customer_capture.py
===================
GSTIN format & Mod-36 checksum validation, state code derivation,
customer name/phone normalization, fuzzy deduplication, and autonomous
customer creation (ACTIVE vs PENDING_REVIEW/DRAFT) with linked activity tickets.
"""

import re
import datetime
from difflib import SequenceMatcher
from typing import Optional, Dict, Any, Tuple
from sqlalchemy.orm import Session

from database import Customer, AuditLog
from activity_tickets import create_activity_ticket

_GSTIN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")

GST_STATE_CODES: Dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}


def compute_gstin_checksum(prefix14: str) -> str:
    """Compute the 15th Mod-36 check character for a 14-character GSTIN prefix."""
    p = (prefix14 or "").strip().upper()
    if len(p) != 14:
        raise ValueError("GSTIN prefix must be 14 characters.")
    total = 0
    for idx, ch in enumerate(p):
        val = _GSTIN_ALPHABET.index(ch)
        factor = 1 if idx % 2 == 0 else 2
        prod = val * factor
        total += (prod // 36) + (prod % 36)
    check_idx = (36 - (total % 36)) % 36
    return _GSTIN_ALPHABET[check_idx]


def validate_gstin(gstin: Optional[str]) -> Tuple[bool, Optional[str], str]:
    """
    Validate GSTIN format & Mod-36 checksum and derive state from first two digits.
    Returns: (is_valid, derived_state, reason)
    """
    if not gstin or not gstin.strip():
        return False, None, "missing_gstin"
    g = gstin.strip().upper()
    if not _GSTIN_REGEX.match(g):
        derived = GST_STATE_CODES.get(g[:2]) if len(g) >= 2 else None
        return False, derived, "invalid_format"

    state_code = g[:2]
    derived_state = GST_STATE_CODES.get(state_code)
    if not derived_state:
        return False, None, "unknown_state_code"

    try:
        expected_check = compute_gstin_checksum(g[:14])
    except ValueError:
        return False, derived_state, "invalid_characters"

    if g[14] != expected_check:
        return False, derived_state, "invalid_checksum"

    return True, derived_state, "valid"


def normalize_customer_name(name: Optional[str]) -> str:
    """Normalize company name for fuzzy duplicate matching."""
    if not name:
        return ""
    s = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    s = re.sub(
        r"\b(pvt|private|ltd|limited|llp|inc|corp|co|company|enterprises|industries|india)\b",
        " ",
        s,
    )
    return re.sub(r"\s+", " ", s).strip()


def normalize_phone(phone: Optional[str]) -> str:
    """Normalize phone to last 10 digits for Indian mobile/landline matching."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 10:
        return digits[-10:]
    return digits


def validate_and_dedupe_customer(
    db: Session,
    *,
    name: Optional[str] = None,
    gstin: Optional[str] = None,
    phone: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None,
    contact_person: Optional[str] = None,
    email: Optional[str] = None,
    extraction_confidence: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Single validation + normalization + fuzzy-deduplication function.
    Returns normalized fields, GSTIN validity, derived state, confidence, and any matched existing customer.
    """
    clean_name = re.sub(r"\s+", " ", (name or "").strip())
    clean_gstin = gstin.strip().upper() if gstin and gstin.strip() else None
    clean_city = re.sub(r"\s+", " ", (city or "").strip())
    clean_phone = normalize_phone(phone)
    display_phone = f"+91 {clean_phone[:5]} {clean_phone[5:]}" if len(clean_phone) == 10 else (phone.strip() if phone else None)

    gstin_valid, derived_state, gstin_reason = validate_gstin(clean_gstin)
    final_state = derived_state or (state.strip() if state and state.strip() else "Haryana")

    # Dedupe against existing customers
    existing_customers = db.query(Customer).all()
    matched: Optional[Customer] = None
    match_reason: Optional[str] = None

    if clean_gstin:
        for c in existing_customers:
            if c.gstin and c.gstin.strip().upper() == clean_gstin:
                matched = c
                match_reason = "exact_gstin"
                break

    norm_in_name = normalize_customer_name(clean_name)
    norm_in_city = (clean_city or "").lower()

    if not matched and norm_in_name:
        for c in existing_customers:
            norm_c_name = normalize_customer_name(c.name)
            sim = SequenceMatcher(None, norm_in_name, norm_c_name).ratio() if norm_c_name else 0.0
            c_phone = normalize_phone(c.phone)
            c_city = (c.city or "").strip().lower()
            same_phone = bool(clean_phone and c_phone and clean_phone == c_phone)
            same_city = bool(norm_in_city and c_city and norm_in_city == c_city)

            if sim >= 0.84 and (same_city or same_phone):
                matched = c
                match_reason = "fuzzy_name_and_city_or_phone"
                break
            if same_phone and sim >= 0.65:
                matched = c
                match_reason = "phone_and_similar_name"
                break
            if sim >= 0.94:
                matched = c
                match_reason = "near_exact_name"
                break

    # Confidence calculation
    conf = 0.0
    if clean_name:
        conf += 0.50
    if gstin_valid:
        conf += 0.30
    elif clean_gstin:
        conf += 0.05
    if clean_city or derived_state:
        conf += 0.10
    if clean_phone or contact_person or email:
        conf += 0.10
    conf = round(min(1.0, conf), 2)
    if extraction_confidence is not None:
        conf = round(min(conf, float(extraction_confidence)), 2)

    if matched:
        conf = 1.0

    return {
        "matched_customer": matched,
        "match_reason": match_reason,
        "gstin_valid": gstin_valid,
        "gstin_reason": gstin_reason,
        "derived_state": derived_state,
        "confidence": conf,
        "normalized": {
            "name": clean_name or (f"Customer {clean_phone}" if clean_phone else "Unnamed Customer"),
            "gstin": clean_gstin,
            "state": final_state,
            "city": clean_city or final_state,
            "phone": display_phone,
            "contact_person": contact_person.strip() if contact_person else None,
            "email": email.strip().lower() if email else None,
        },
    }


def auto_capture_customer(
    db: Session,
    *,
    name: Optional[str] = None,
    gstin: Optional[str] = None,
    phone: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None,
    contact_person: Optional[str] = None,
    email: Optional[str] = None,
    source: str = "auto_capture",
    actor_username: str = "system",
    actor_role: str = "manager",
    extraction_confidence: Optional[float] = None,
    commit: bool = False,
) -> Dict[str, Any]:
    """
    Validate, dedupe, and autonomously create a Customer under autonomy rules:
    - Existing match -> link without overwriting existing customer data.
    - confidence >= 0.85 and valid GSTIN -> ACTIVE, credit_limit=0, payment_terms="Advance", needs_review=True, DONE ticket.
    - Lower confidence or missing/invalid GSTIN -> PENDING_REVIEW (draft), needs_review=True, PENDING_APPROVAL ticket.
    """
    res = validate_and_dedupe_customer(
        db,
        name=name,
        gstin=gstin,
        phone=phone,
        city=city,
        state=state,
        contact_person=contact_person,
        email=email,
        extraction_confidence=extraction_confidence,
    )

    if res["matched_customer"] is not None:
        return {
            "action": "linked",
            "customer": res["matched_customer"],
            "match_reason": res["match_reason"],
            "gstin_valid": res["gstin_valid"],
            "confidence": res["confidence"],
            "ticket": None,
            "toast": None,
        }

    norm = res["normalized"]
    is_auto_active = (res["confidence"] >= 0.85) and res["gstin_valid"]
    cust_status = "ACTIVE" if is_auto_active else "PENDING_REVIEW"
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")

    cust = Customer(
        name=norm["name"],
        gstin=norm["gstin"],
        state=norm["state"],
        city=norm["city"],
        contact_person=norm["contact_person"],
        phone=norm["phone"],
        email=norm["email"],
        price_tier="Standard",
        credit_limit=0.0,
        credit_days=0,
        payment_terms="Advance",
        is_active=True,
        whatsapp_opt_out=False,
        status=cust_status,
        auto_created=True,
        needs_review=True,
        source=source,
        confidence=res["confidence"],
        created_by=actor_username,
        created_at=now_iso,
    )
    db.add(cust)
    db.flush()

    action_label = "CUSTOMER_AUTO_CREATED" if is_auto_active else "CUSTOMER_DRAFT_CREATED"
    ticket_status = "DONE" if is_auto_active else "PENDING_APPROVAL"
    summary = (
        f"Auto-created customer {cust.name} ({cust.gstin}) via {source}"
        if is_auto_active
        else f"Drafted customer {cust.name} for review via {source} (conf {res['confidence']:.2f})"
    )

    db.add(AuditLog(
        timestamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        action=action_label,
        user=actor_username,
        target_id=cust.name,
        details=summary,
    ))
    ticket = create_activity_ticket(
        db,
        actor_username=actor_username,
        actor_role=actor_role,
        action_type="CUSTOMER_CREATE",
        entity_type="CUSTOMER",
        entity_ref=cust.name,
        summary=summary,
        status=ticket_status,
        meta={
            "customer_id": cust.id,
            "name": cust.name,
            "gstin": cust.gstin,
            "state": cust.state,
            "status": cust_status,
            "confidence": res["confidence"],
            "source": source,
        },
        commit=commit,
    )

    toast = (
        f"Customer auto-created: {cust.name} (ticket {ticket.ticket_no})"
        if is_auto_active
        else f"Draft customer needs review: {cust.name} (ticket {ticket.ticket_no})"
    )

    return {
        "action": "auto_created" if is_auto_active else "draft_created",
        "customer": cust,
        "gstin_valid": res["gstin_valid"],
        "gstin_reason": res["gstin_reason"],
        "derived_state": res["derived_state"],
        "confidence": res["confidence"],
        "ticket": ticket,
        "toast": toast,
    }
