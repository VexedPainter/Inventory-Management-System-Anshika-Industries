import pytest
from database import SessionLocal
from ai_copilot import run_fallback_agent

@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()

def test_suggestion_chip_1_zero_stock_reorder(db):
    """Chip 1: 'Analyze items with zero stock and recommend purchase orders'"""
    prompt = "Analyze items with zero stock and recommend purchase orders"
    res = run_fallback_agent(prompt, db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_low_stock" in tool_names
    assert len(res["response"]) > 10

def test_suggestion_chip_2_overdue_debtors(db):
    """Chip 2: 'Who are our top 3 overdue debtor customers?'"""
    prompt = "Who are our top 3 overdue debtor customers?"
    res = run_fallback_agent(prompt, db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_receivables" in tool_names
    assert "Accounts Receivable" in res["response"] or "Outstanding" in res["response"]

def test_suggestion_chip_3_abc_xyz_distribution(db):
    """Chip 3: 'Show ABC-XYZ distribution summary for Class-A parts'"""
    prompt = "Show ABC-XYZ distribution summary for Class-A parts"
    res = run_fallback_agent(prompt, db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "abc_xyz_analysis" in tool_names
    assert "ABC-XYZ" in res["response"]

def test_suggestion_chip_4_weekly_sales_and_invoices(db):
    """Chip 4: 'What is our total weekly sales revenue and invoice count?'"""
    prompt = "What is our total weekly sales revenue and invoice count?"
    res = run_fallback_agent(prompt, db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "owner_summary" in tool_names
    assert "Total Sales Revenue" in res["response"]

def test_direct_low_on_stock_mapping(db):
    res = run_fallback_agent("What is low on stock?", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_low_stock" in tool_names

def test_direct_who_owes_us_money_mapping(db):
    res = run_fallback_agent("who owes us money", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_receivables" in tool_names

def test_direct_summarise_this_week_mapping(db):
    res = run_fallback_agent("summarise this week", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "owner_summary" in tool_names

def test_direct_stock_valuation_mapping(db):
    res = run_fallback_agent("what is our current stock valuation?", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "business_kpis" in tool_names
    assert "Total Stock Valuation" in res["response"]

def test_direct_asset_turns_mapping(db):
    res = run_fallback_agent("calculate asset turns and efficiency", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "business_kpis" in tool_names
    assert "Asset / Inventory Turns" in res["response"]

def test_direct_inventory_value_mapping(db):
    res = run_fallback_agent("tell me our total inventory value", db)
    assert res["status"] == "success"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "business_kpis" in tool_names
    assert "Total Stock Valuation" in res["response"]


# ─── Hinglish / Hindi Intent Tests (Offline Mode) ──────────────────────

def test_hinglish_stock_order_karna_hai(db):
    """'stock order karna hai / kaise kare' -> reorder guidance (low stock + draft PO proposal)"""
    res = run_fallback_agent("stock order karna hai kaise kare", db)
    assert res["status"] == "success"
    assert res["mode"] == "offline"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_low_stock" in tool_names
    assert res["proposed_action"] is not None
    assert res["proposed_action"]["action_type"] == "create_draft_po"
    assert any(w in res["response"] for w in ["PO", "stock", "Stock", "low"])

def test_hinglish_kitna_stock_bacha_hai(db):
    """'kitna stock / kitna bacha' -> item search or low stock"""
    res = run_fallback_agent("kitna stock bacha hai warehouse mein", db)
    assert res["status"] == "success"
    assert res["mode"] == "offline"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_low_stock" in tool_names or "search_items" in tool_names or "get_item" in tool_names
    assert any(w in res["response"] for w in ["bacha", "Stock", "stock", "low"])

def test_hinglish_kisne_paise_dene_hain(db):
    """'kisne paise dene hain / baki' -> receivables"""
    res = run_fallback_agent("kisne paise dene hain kiska baki hai", db)
    assert res["status"] == "success"
    assert res["mode"] == "offline"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "get_receivables" in tool_names
    assert any(w in res["response"] for w in ["Receivable", "baki", "overdue", "Accounts"])

def test_hinglish_is_hafte_ka_summary(db):
    """'is hafte ka summary' -> owner summary"""
    res = run_fallback_agent("is hafte ka summary dikhao", db)
    assert res["status"] == "success"
    assert res["mode"] == "offline"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "owner_summary" in tool_names
    assert any(w in res["response"] for w in ["Sales", "Revenue", "Summary", "Invoices"])

def test_hinglish_trend_velocity_movement(db):
    """'trend / velocity / movement' -> movement trend and turnover summary"""
    res = run_fallback_agent("stock movement trend aur velocity kya hai", db)
    assert res["status"] == "success"
    assert res["mode"] == "offline"
    tool_names = [tc["tool"] for tc in res.get("tool_calls", [])]
    assert "business_kpis" in tool_names
    assert any(w in res["response"] for w in ["Turnover", "turnover", "DSI", "Velocity"])


# ─── Dual-Mode Tests (Live Mode & Error Raising Mode) ──────────────────

from unittest.mock import patch, MagicMock
from ai_copilot import run_chat_agent, classify_groq_error

def test_classify_groq_error_types():
    assert classify_groq_error(Exception("401 invalid_api_key provided")) == "invalid API key"
    assert classify_groq_error(Exception("404 model_not_found")) == "model not found"
    assert classify_groq_error(Exception("429 rate_limit exceeded")) == "rate limited"
    assert classify_groq_error(Exception("quota exhausted")) == "quota exceeded"
    assert classify_groq_error(Exception("connection timeout")) == "connection error"

@pytest.mark.parametrize("phrase", [
    "stock order karna hai kaise kare",
    "kitna stock bacha hai",
    "kisne paise dene hain",
    "is hafte ka summary",
    "trend velocity movement summary",
])
def test_phrase_in_live_mode(db, phrase):
    """Verify phrase handling when a live LLM provider answers successfully."""
    import llm_providers
    fake = {"content": f"Live response for {phrase}", "tool_calls": [], "provider": "groq",
            "model": "llama-3.3-70b-versatile",
            "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50}}
    with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_key_valid"}):
        with patch.object(llm_providers, "chat", return_value=fake):
            res = run_chat_agent(phrase, db)
            assert res["status"] == "success"
            assert res["mode"] == "live"
            assert res["reason"] is None
            assert "Live response" in res["response"]

@pytest.mark.parametrize("phrase", [
    "stock order karna hai kaise kare",
    "kitna stock bacha hai",
    "kisne paise dene hain",
    "is hafte ka summary",
    "trend velocity movement summary",
])
def test_phrase_in_offline_fallback_mode_on_groq_exception(db, phrase):
    """When Groq call raises, verify mode: 'offline', error reason is recorded, and fallback works."""
    import llm_providers
    with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_key"}):
        with patch.object(llm_providers, "chat", side_effect=llm_providers.LLMUnavailable({"groq": "invalid API key"})):
            res = run_chat_agent(phrase, db)
            assert res["status"] == "success"
            assert res["mode"] == "offline"
            assert "invalid API key" in res["reason"]
            assert len(res["response"]) > 10

def test_groq_rate_limit_exception_sets_reason(db):
    """When Groq is rate-limited, reason must be 'rate limited'."""
    import llm_providers
    with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_key"}):
        with patch.object(llm_providers, "chat", side_effect=llm_providers.LLMUnavailable({"groq": "rate limited"})):
            res = run_chat_agent("who owes us money", db)
            assert res["mode"] == "offline"
            assert "rate limited" in res["reason"]
            assert "get_receivables" in [tc["tool"] for tc in res["tool_calls"]]

def test_groq_model_not_found_exception_sets_reason(db):
    """When model not found, reason must be 'model not found'."""
    import llm_providers
    with patch.dict("os.environ", {"GROQ_API_KEY": "gsk_test_key"}):
        with patch.object(llm_providers, "chat", side_effect=llm_providers.LLMUnavailable({"groq": "model not found"})):
            res = run_chat_agent("stock order karna hai", db)
            assert res["mode"] == "offline"
            assert "model not found" in res["reason"]
            assert res["proposed_action"] is not None

def test_no_key_fallback_stock_valuation(db):
    """When no API key is provided, 'stock valuation' routes to business_kpis in offline mode."""
    with patch.dict("os.environ", {}, clear=True):
        res = run_chat_agent("what is our current stock valuation?", db)
        assert res["mode"] == "offline"
        assert "API key" in res["reason"]
        assert "business_kpis" in [tc["tool"] for tc in res["tool_calls"]]
        assert "Total Stock Valuation" in res["response"]

def test_no_key_fallback_asset_turns(db):
    """When no API key is provided, 'asset turns' routes to business_kpis in offline mode."""
    with patch.dict("os.environ", {}, clear=True):
        res = run_chat_agent("calculate asset turns and efficiency", db)
        assert res["mode"] == "offline"
        assert "API key" in res["reason"]
        assert "business_kpis" in [tc["tool"] for tc in res["tool_calls"]]
        assert "Asset / Inventory Turns" in res["response"]

def test_no_key_fallback_inventory_value(db):
    """When no API key is provided, 'inventory value' routes to business_kpis in offline mode."""
    with patch.dict("os.environ", {}, clear=True):
        res = run_chat_agent("tell me our total inventory value", db)
        assert res["mode"] == "offline"
        assert "API key" in res["reason"]
        assert "business_kpis" in [tc["tool"] for tc in res["tool_calls"]]
        assert "Total Stock Valuation" in res["response"]


# ─── Conversational behaviour (never a dead end) ──────────────────────

@pytest.mark.parametrize("msg", ["hi", "hello", "namaste", "how are you?", "thanks!", "who are you", "what can you do",
                                 "kya haal hai", "नमस्ते", "ok"])
def test_smalltalk_gets_friendly_reply_not_no_matches(db, msg):
    res = run_fallback_agent(msg, db)
    assert res["status"] == "success"
    assert "no direct matches" not in res["response"].lower()
    assert len(res["response"]) > 10

@pytest.mark.parametrize("msg,expect_tool", [
    ("missing stocks", "get_low_stock"),
    ("Mujhe inventory mai kitne products out of stocks hai?", "get_low_stock"),
    ("Kitne critical stocks hai?", "get_low_stock"),
    ("how many items are out of stock", "get_low_stock"),
    ("कितने आइटम आउट ऑफ़ स्टॉक हैं?", "get_low_stock"),
    ("stocks", "get_overview"),
    ("how is my business doing", "get_overview"),
    ("order history", "list_open_pos"),
    ("order items", "list_open_pos"),
])
def test_screenshot_phrases_are_understood(db, msg, expect_tool):
    res = run_fallback_agent(msg, db, role="admin")
    assert expect_tool in [tc["tool"] for tc in res["tool_calls"]]
    assert "no direct matches" not in res["response"].lower()

def test_unknown_message_still_helpful(db):
    res = run_fallback_agent("asdfgh qwerty", db)
    assert "no direct matches" not in res["response"].lower()
    assert "Try asking" in res["response"]

def test_general_question_offline_is_honest_and_points_to_key(db):
    res = run_fallback_agent("what is the capital of france", db)
    assert "offline mode" in res["response"]
    assert "GROQ_API_KEY" in res["response"] or "GEMINI_API_KEY" in res["response"]

def test_english_input_gets_english_reply(db):
    res = run_fallback_agent("stock out 5 of MIG-CT-M8-12", db)
    assert "Maine" not in res["response"]

def test_storekeeper_does_not_see_money_or_customers(db):
    r1 = run_fallback_agent("stocks", db, role="storekeeper")
    assert "₹" not in r1["response"]
    r2 = run_fallback_agent("customers", db, role="storekeeper")
    assert "managers and admins" in r2["response"]
    r3 = run_fallback_agent("order history", db, role="storekeeper")
    assert "₹" not in r3["response"]

# ─── Provider failover and role gating ────────────────────────────────

def test_placeholder_keys_are_ignored():
    import llm_providers
    with patch.dict("os.environ", {"GROQ_API_KEY": "your_groq_api_key_here", "GEMINI_API_KEY": ""}, clear=True):
        assert llm_providers.configured_providers() == []

def test_provider_order_and_failover():
    import llm_providers
    class R:
        def __init__(self, code, js=None): self.status_code, self._js, self.text = code, js or {}, "err"
        def json(self): return self._js
    ok = R(200, {"choices": [{"message": {"content": "hello from gemini"}}], "usage": {"total_tokens": 5}})
    calls = []
    def fake_post(url, **kw):
        calls.append(url)
        return R(401) if "groq" in url else ok
    llm_providers._COOLDOWN_UNTIL.clear()
    with patch.dict("os.environ", {"GROQ_API_KEY": "k1", "GEMINI_API_KEY": "k2"}, clear=True):
        with patch.object(llm_providers.httpx, "post", side_effect=fake_post):
            out = llm_providers.chat([{"role": "user", "content": "hi"}])
    assert out["provider"] == "gemini" and out["content"] == "hello from gemini"
    assert "groq" in calls[0] and "googleapis" in calls[1]
    llm_providers._COOLDOWN_UNTIL.clear()

def test_storekeeper_llm_tools_exclude_financial_tools():
    from ai_copilot import _tools_for_role
    names = {t["function"]["name"] for t in _tools_for_role("storekeeper")}
    assert "get_receivables" not in names and "create_quote_draft" not in names
    assert "get_low_stock" in names and "get_overview" in names
    admin = {t["function"]["name"] for t in _tools_for_role("admin")}
    assert "get_receivables" in admin
