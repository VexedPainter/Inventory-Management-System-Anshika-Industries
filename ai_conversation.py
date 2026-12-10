"""
Conversation layer for the Ani copilot's offline (no-LLM) mode.

When no LLM provider is reachable the copilot must still feel like a helpful assistant,
never a dead end. This module is pure text/regex logic (no database access) so it is easy
to test:

  detect_lang()            English / Hinglish (Roman Hindi) / Hindi (Devanagari)
  classify_smalltalk()     greeting, how-are-you, thanks, bye, identity, help, ack
  smalltalk_reply()        friendly reply in the user's language, with a live stock one-liner
  classify_business()      which inventory topic the user is asking about, and whether they
                           want a count or a list ("kitne items out of stock hain?")
  format_status_answer()   grounded answer built from a snapshot dict
  default_reply()          the never-a-dead-end answer: what I understood, a live snapshot,
                           and concrete things to ask next
  search_keywords()        meaningful words for per-word catalog search

`snap` is the dict produced by ai_copilot.inventory_snapshot().
"""

import re
import datetime
from typing import Any, Dict, List, Optional


# ─── Language detection ─────────────────────────────────────────────

_HINGLISH_MARKERS = {
    "hai", "hain", "hoon", "hu", "ho", "tha", "thi", "kya", "kitna", "kitne", "kitni", "kaun", "kaunsa",
    "kaunse", "konsa", "kaise", "kaisa", "kab", "kyun", "kyu", "kahan", "mujhe", "mujhko", "mera", "meri",
    "mere", "hume", "humein", "aap", "aapka", "tum", "tumhara", "mai", "mein", "main", "ka", "ki", "ke",
    "ko", "se", "par", "pe", "nahi", "nahin", "haan", "han", "accha", "achha", "theek", "thik", "batao",
    "bata", "bataiye", "dikhao", "dikha", "karo", "kijiye", "karna", "kar", "chahiye", "chaiye", "dena",
    "do", "wala", "wali", "bacha", "bache", "baki", "baaki", "zyada", "jyada", "kam", "sabse", "abhi",
    "aaj", "kal", "hafte", "maal", "samaan", "paise", "paisa", "udhaar", "udhari", "bhai", "yaar", "sab",
    "sabhi", "bhejo", "mangao", "mangwao", "khatam", "namaste", "dhanyavaad", "shukriya", "alvida",
}
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def detect_lang(message: str) -> str:
    """Return 'hi' (Devanagari), 'hinglish' (Roman Hindi) or 'en'."""
    if _DEVANAGARI.search(message or ""):
        return "hi"
    words = re.findall(r"[a-z]+", (message or "").lower())
    hits = sum(1 for w in words if w in _HINGLISH_MARKERS)
    # one marker in a very short message ("kaise ho") is enough; longer text needs two
    if hits >= 2 or (hits == 1 and len(words) <= 3):
        return "hinglish"
    return "en"


# ─── Small talk ─────────────────────────────────────────────────────

def _norm(msg: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\wऀ-ॿ\s']", " ", (msg or "").lower())).strip()


_SMALLTALK = [
    ("thanks", r"\b(thanks?|thank you|thx|ty|shukriya|dhanyavaad|dhanyavad|dhanyawad|appreciate)\b|धन्यवाद|शुक्रिया"),
    ("bye", r"\b(bye|goodbye|see you|see ya|alvida|phir milte|tata|good night|gn)\b|अलविदा"),
    ("howareyou", r"\b(how are you|how r u|how are u|how're you|how is it going|how's it going|hows it going|"
                  r"kaise ho|kaisa hai|kaise hain|kya haal|aap kaise|tum kaise|sab theek|how do you do)\b|कैसे हो|कैसे हैं|क्या हाल"),
    ("identity", r"\b(who are you|what are you|your name|who r u|tum kaun|aap kaun|tumhara naam|aapka naam|apna naam|"
                 r"are you (a )?(chatgpt|gpt|bot|ai|robot|human|real|llm)|which (model|ai)|what model|who made you|who built you|"
                 r"who created you|introduce yourself|about yourself)\b|आप कौन|तुम कौन|आपका नाम|तुम्हारा नाम"),
    ("help", r"\b(help|what can you do|what do you do|capabilities|how to use|how do i use|what should i ask|"
             r"kya kar sakte|kya kar sakta|kya kar sakti|madad|features|commands|guide me|options|menu)\b|मदद|क्या कर सकते"),
    ("greeting", r"^(hi+|hello+|hey+|heya|hii+|yo|hola|namaste|namaskar|namaskaram|pranam|ram ram|sat sri akal|"
                 r"good (morning|afternoon|evening|day)|gm|sup|wassup|whats up|what's up|howdy|greetings)\b|^(नमस्ते|नमस्कार|प्रणाम|हेलो|हैलो|हाय)"),
    ("ack", r"^(ok|okay|okk+|k|kk|cool|nice|great|good|awesome|perfect|fine|theek hai|thik hai|accha|achha|haan|han|ya|yeah|yes|sure|got it|alright|hmm+|oh|wow|lol)$|^(ठीक है|अच्छा|हाँ|हां)$"),
]


def classify_smalltalk(message: str) -> Optional[str]:
    """Return the small-talk kind, or None if the message is a real question."""
    n = _norm(message)
    if not n:
        return "empty"
    words = n.split()
    if len(words) > 9:
        return None
    for kind, pat in _SMALLTALK:
        if re.search(pat, n):
            # "hello, show me low stock" / "help me reorder stock" are real requests
            if len(words) > 3 and classify_business(message):
                return None
            return kind
    return None


def _time_greeting(lang: str) -> str:
    # server clock may not match the user's timezone, so keep the greeting neutral
    if lang == "hi":
        return "नमस्ते"
    if lang == "hinglish":
        return "Namaste"
    return "Hello"


def snapshot_line(snap: Dict[str, Any], lang: str) -> str:
    if not snap or not snap.get("total_items"):
        return ""
    t, o, c, l, p = snap["total_items"], snap["out"], snap["critical"], snap["low"], snap.get("open_pos", 0)
    if lang == "hi":
        return f"अभी की स्थिति: {t} सक्रिय SKUs में से **{o} आउट ऑफ़ स्टॉक**, **{c} क्रिटिकल**, **{l} लो**; {p} PO खुले हैं।"
    if lang == "hinglish":
        return f"Abhi ki situation: {t} active SKUs mein se **{o} out of stock**, **{c} critical**, **{l} low** hain; {p} PO open hain."
    return f"Right now: of {t} active SKUs, **{o} are out of stock**, **{c} critical** and **{l} low**; {p} purchase orders are open."


_SUGGEST = {
    "en": ["Which items are out of stock?", "Show critical stock", "What should I reorder?", "Open purchase orders",
           "Who owes us money?", "Dead stock report", "Stock of MIG contact tips"],
    "hinglish": ["Kaunse items out of stock hain?", "Critical stock dikhao", "Kya reorder karna chahiye?",
                 "Open purchase orders dikhao", "Kiska paisa baaki hai?", "Dead stock report batao"],
    "hi": ["कौन से आइटम आउट ऑफ़ स्टॉक हैं?", "क्रिटिकल स्टॉक दिखाओ", "क्या रीऑर्डर करना चाहिए?",
           "खुले परचेज़ ऑर्डर दिखाओ", "किसका पैसा बाकी है?"],
}


def _suggestions(lang: str, n: int = 4) -> str:
    return "\n".join(f"- {s}" for s in _SUGGEST[lang][:n])


def smalltalk_reply(kind: str, lang: str, snap: Dict[str, Any], role: str = "") -> str:
    line = snapshot_line(snap, lang)
    if kind == "greeting":
        g = _time_greeting(lang)
        if lang == "hi":
            return f"{g}! मैं **Ani** हूँ, Anishka Industries का वेयरहाउस AI असिस्टेंट। 😊\n\n{line}\n\nआप मुझसे ये पूछ सकते हैं:\n{_suggestions(lang)}"
        if lang == "hinglish":
            return f"{g}! Main **Ani** hoon, Anishka Industries ka warehouse AI assistant. 😊\n\n{line}\n\nAap mujhse yeh pooch sakte hain:\n{_suggestions(lang)}"
        return f"{g}! I'm **Ani**, the warehouse assistant for Anishka Industries. 😊\n\n{line}\n\nYou could ask me:\n{_suggestions(lang)}"
    if kind == "howareyou":
        if lang == "hi":
            return f"मैं बिल्कुल ठीक हूँ, पूछने के लिए धन्यवाद! 😊 आपके वेयरहाउस पर नज़र रखे हुए हूँ।\n\n{line}\n\nबताइए, आज क्या देखना है?"
        if lang == "hinglish":
            return f"Main bilkul badhiya hoon, poochne ke liye shukriya! 😊 Aapke warehouse par nazar rakhe hue hoon.\n\n{line}\n\nBataiye, aaj kya dekhna hai?"
        return f"Doing great, thanks for asking! 😊 I've been keeping an eye on your warehouse.\n\n{line}\n\nWhat would you like to look at today?"
    if kind == "thanks":
        return {"hi": "आपका स्वागत है! 😊 और कुछ चाहिए तो बताइए।",
                "hinglish": "Aapka swagat hai! 😊 Aur kuch chahiye toh bataiye.",
                "en": "You're welcome! 😊 Let me know if you need anything else."}[lang]
    if kind == "bye":
        return {"hi": "फिर मिलते हैं! स्टॉक पर नज़र रखूँगा। 👋",
                "hinglish": "Phir milte hain! Stock par nazar rakhunga. 👋",
                "en": "See you soon! I'll keep watching the stock. 👋"}[lang]
    if kind == "ack":
        return {"hi": "बढ़िया! आगे क्या देखना है?",
                "hinglish": "Badhiya! Aage kya dekhna hai?",
                "en": "Great! What would you like to check next?"}[lang]
    if kind == "empty":
        return {"hi": "मैं सुन रहा हूँ, कुछ लिखिए! 🙂", "hinglish": "Main sun raha hoon, kuch likhiye! 🙂",
                "en": "I'm listening, type anything! 🙂"}[lang]
    if kind == "identity":
        if lang == "hi":
            return ("मैं **Ani** हूँ, Anishka Industries का इन-हाउस वेयरहाउस AI कोपायलट। मैं आपके लाइव डेटा (स्टॉक, PO, ग्राहक, बकाया) "
                    "से सीधे जवाब देता हूँ, और PO, स्टॉक-आउट, कोटेशन जैसे काम **आपकी मंज़ूरी के बाद** ही करता हूँ।\n\n" + line)
        if lang == "hinglish":
            return ("Main **Ani** hoon, Anishka Industries ka in-house warehouse AI copilot. Main aapke live data (stock, PO, customers, "
                    "receivables) se seedha jawab deta hoon, aur PO, stock-out, quotation jaise kaam **aapki approval ke baad** hi karta hoon.\n\n" + line)
        return ("I'm **Ani**, the in-house warehouse AI copilot for Anishka Industries. I answer straight from your live data "
                "(stock, purchase orders, customers, receivables) and only perform actions like POs, stock-outs or quotes **after you approve them**.\n\n" + line)
    if kind == "help":
        if lang == "hi":
            return ("मैं ये कर सकता हूँ:\n- **स्टॉक**: आउट/क्रिटिकल/लो आइटम, किसी SKU का स्टॉक, डेड स्टॉक\n"
                    "- **खरीद**: खुले PO, रीऑर्डर सुझाव, ड्राफ्ट PO\n- **बिक्री**: कोटेशन ड्राफ्ट, बकाया, ग्राहक की जानकारी\n"
                    "- **ग्राहक जोड़ना**: \"Add customer ABC Industries, GSTIN ...\"\n\nकोशिश करें:\n" + _suggestions(lang))
        if lang == "hinglish":
            return ("Main yeh sab kar sakta hoon:\n- **Stock**: out/critical/low items, kisi SKU ka stock, dead stock\n"
                    "- **Purchase**: open PO, reorder suggestions, draft PO\n- **Sales**: quotation draft, outstanding, customer details\n"
                    "- **Customer add karna**: \"Add customer ABC Industries, GSTIN ...\"\n\nYeh try kijiye:\n" + _suggestions(lang))
        return ("Here is what I can do:\n- **Stock**: out / critical / low items, stock of any SKU, dead stock\n"
                "- **Purchasing**: open POs, reorder suggestions, draft POs\n- **Sales**: draft quotes, receivables, customer details\n"
                "- **Customers**: \"Add customer ABC Industries, GSTIN ...\"\n- **Actions** (stock-out, PO, reorder level) always wait for your approval\n\n"
                "Try one of these:\n" + _suggestions(lang))
    return ""


# ─── Business intent classification ─────────────────────────────────

_Q_COUNT = re.compile(r"\b(how many|how much|count|number of|total|kitne|kitni|kitna|ginti)\b|कितने|कितनी|कितना")
_RE_OUT = re.compile(
    r"\b(out of stocks?|out-of-stocks?|outofstock|stock ?outs?|sold out|zero stock|0 stock|no stock|nil stock|"
    r"ran out|run out|running out|finished|khatam|khalas|empty|missing|unavailable|not available|nahi hai|nahin hai|"
    r"out)\b|ख़त्म|खत्म|आउट")
_RE_CRIT = re.compile(r"\b(critical|critic|urgent|dangerously low|emergency|crisis|nazuk|zaroori)\b|क्रिटिकल|जरूरी|ज़रूरी")
_RE_LOW = re.compile(r"\b(low|running low|less stock|kam|kam hai|shortage|short|below|replenish)\b|कम")
_RE_OVERVIEW = re.compile(
    r"\b(stocks?|inventory|warehouse|items?|products?|parts?|spares?|goods|maal|samaan|summary|overview|status|report|"
    r"health|situation|update|dashboard|how is|hows|how's|kya chal|kya haal|snapshot|details|info)\b|स्टॉक|इन्वेंटरी|सामान|माल")
_RE_ORDERS = re.compile(r"\b(orders?|pos?|purchase|purchases|procurement|buying|bought|delivery|deliveries|shipments?|history)\b|ऑर्डर|परचेज़|खरीद")
_RE_SALES = re.compile(r"\b(sales?|sold|sell|selling|invoices?|invoiced|revenue|turnover|quotes?|quotations?|billing|bikri|income)\b|बिक्री|इनवॉइस")
_RE_CUSTOMERS = re.compile(r"\b(customers?|clients?|buyers?|parties|party|grahak)\b|ग्राहक|कस्टमर")
_RE_SUPPLIERS = re.compile(r"\b(suppliers?|vendors?)\b|सप्लायर|वेंडर")


def classify_business(message: str) -> Optional[Dict[str, Any]]:
    """Map a free-form message to an inventory topic, or None if nothing recognisable."""
    q = (message or "").lower()
    count_only = bool(_Q_COUNT.search(q))

    statuses: List[str] = []
    if _RE_OUT.search(q):
        statuses.append("OUT")
    if _RE_CRIT.search(q):
        statuses.append("CRITICAL")
    if _RE_LOW.search(q):
        statuses.append("LOW")
    if statuses:
        return {"intent": "status", "statuses": statuses, "count_only": count_only}

    sales = bool(_RE_SALES.search(q))
    orders = bool(_RE_ORDERS.search(q))
    if sales and not orders:
        return {"intent": "orders", "kind": "sales", "count_only": count_only}
    if orders:
        return {"intent": "orders", "kind": "sales" if sales else "both", "count_only": count_only}
    if _RE_CUSTOMERS.search(q):
        return {"intent": "customers", "count_only": count_only}
    if _RE_SUPPLIERS.search(q):
        return {"intent": "suppliers", "count_only": count_only}
    if _RE_OVERVIEW.search(q):
        return {"intent": "overview", "count_only": count_only}
    return None


# ─── Grounded answer formatting ─────────────────────────────────────

_STATUS_LABEL = {
    "en": {"OUT": "out of stock", "CRITICAL": "critical", "LOW": "low"},
    "hinglish": {"OUT": "out of stock", "CRITICAL": "critical", "LOW": "low"},
    "hi": {"OUT": "आउट ऑफ़ स्टॉक", "CRITICAL": "क्रिटिकल", "LOW": "लो"},
}


def _item_line(it: Dict[str, Any], lang: str) -> str:
    qty = it.get("available_quantity", it.get("quantity_on_hand", 0))
    unit = it.get("unit", "units")
    sup = it.get("supplier") or "-"
    po = {"en": " · open PO exists", "hinglish": " · open PO hai", "hi": " · PO खुला है"}[lang] if it.get("has_open_po") else ""
    if lang == "hi":
        return f"- **{it['name']}** (`{it['sku']}`): {qty} {unit} उपलब्ध · न्यूनतम {it['reorder_level']} · सप्लायर: {sup}{po}"
    if lang == "hinglish":
        return f"- **{it['name']}** (`{it['sku']}`): {qty} {unit} available · min {it['reorder_level']} · supplier: {sup}{po}"
    return f"- **{it['name']}** (`{it['sku']}`): {qty} {unit} available · min {it['reorder_level']} · supplier: {sup}{po}"


def format_status_answer(intent: Dict[str, Any], snap: Dict[str, Any], lang: str) -> str:
    statuses = intent["statuses"]
    total = snap.get("total_items", 0)
    labels = _STATUS_LABEL[lang]
    parts: List[str] = []
    counts = {s: snap.get({"OUT": "out", "CRITICAL": "critical", "LOW": "low"}[s], 0) for s in statuses}

    if intent.get("count_only"):
        bits = [f"**{counts[s]}** {labels[s]}" for s in statuses]
        joined = " · ".join(bits)
        if lang == "hi":
            head = f"{total} सक्रिय SKUs में से: {joined}।"
        elif lang == "hinglish":
            head = f"Kul {total} active SKUs mein se: {joined} hain."
        else:
            head = f"Out of {total} active SKUs: {joined}."
        parts.append(head)

    shown_any = False
    for s in statuses:
        items = snap.get("by_status", {}).get(s, [])
        if not intent.get("count_only") or items:
            if lang == "hi":
                title = f"**{labels[s]} आइटम ({counts[s]}):**"
            elif lang == "hinglish":
                title = f"**{labels[s].capitalize()} items ({counts[s]}):**"
            else:
                title = f"**{labels[s].capitalize()} items ({counts[s]}):**"
            if not items:
                none = {"hi": "कोई नहीं, सब ठीक है ✅", "hinglish": "Koi nahi, sab theek hai ✅", "en": "None right now ✅"}[lang]
                parts.append(f"{title} {none}")
                continue
            lines = [title] + [_item_line(it, lang) for it in items[:8]]
            if len(items) > 8:
                more = len(items) - 8
                lines.append({"hi": f"…और {more} आइटम", "hinglish": f"…aur {more} items", "en": f"…and {more} more"}[lang])
            parts.append("\n".join(lines))
            shown_any = True

    if shown_any:
        parts.append({
            "hi": "चाहें तो कहिए **\"reorder stock\"**, मैं इनके लिए ड्राफ्ट PO तैयार कर दूँगा।",
            "hinglish": "Chahein toh bolein **\"reorder stock\"**, main inke liye draft PO bana dunga.",
            "en": "Say **\"reorder stock\"** and I'll prepare a draft PO for the most urgent one.",
        }[lang])
    return "\n\n".join(parts)


def format_overview(snap: Dict[str, Any], lang: str) -> str:
    t, o, c, l = snap["total_items"], snap["out"], snap["critical"], snap["low"]
    dead, ok = snap.get("dead", 0), snap.get("ok", 0)
    val = snap.get("stock_value")
    pos = snap.get("open_pos", 0)
    if lang == "hi":
        head = "**इन्वेंटरी स्थिति (लाइव):**"
        rows = [f"- सक्रिय SKUs: **{t}**", f"- ठीक (OK): **{ok}**", f"- लो: **{l}** · क्रिटिकल: **{c}** · आउट: **{o}**",
                f"- डेड स्टॉक: **{dead}**", f"- कुल स्टॉक मूल्य: **₹{(val or 0):,.0f}**", f"- खुले PO: **{pos}**"]
    elif lang == "hinglish":
        head = "**Inventory status (live):**"
        rows = [f"- Active SKUs: **{t}**", f"- OK: **{ok}**", f"- Low: **{l}** · Critical: **{c}** · Out: **{o}**",
                f"- Dead stock: **{dead}**", f"- Total stock value: **₹{(val or 0):,.0f}**", f"- Open POs: **{pos}**"]
    else:
        head = "**Inventory status (live):**"
        rows = [f"- Active SKUs: **{t}**", f"- Healthy (OK): **{ok}**", f"- Low: **{l}** · Critical: **{c}** · Out of stock: **{o}**",
                f"- Dead stock: **{dead}**", f"- Total stock value: **₹{(val or 0):,.0f}**", f"- Open purchase orders: **{pos}**"]
    if val is None:  # hidden for storekeepers
        rows = [r for r in rows if "₹" not in r]
    tail = {"hi": "किसी भी लाइन के बारे में पूछिए, जैसे \"आउट ऑफ़ स्टॉक आइटम दिखाओ\"।",
            "hinglish": "Kisi bhi line ke baare mein poochiye, jaise \"out of stock items dikhao\".",
            "en": "Ask about any line, e.g. \"show out of stock items\"."}[lang]
    return head + "\n" + "\n".join(rows) + "\n\n" + tail


# ─── Never-a-dead-end default ───────────────────────────────────────

_STOP = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for", "and", "or", "me", "my", "you",
    "your", "i", "we", "our", "it", "this", "that", "please", "pls", "can", "could", "would", "will", "do", "does",
    "tell", "show", "give", "get", "about", "any", "some", "all", "what", "which", "who", "how", "there", "have", "has",
    "mujhe", "mera", "meri", "mere", "hai", "hain", "ka", "ki", "ke", "ko", "se", "mein", "mai", "main", "pe", "par",
    "kya", "kitne", "kitna", "kitni", "batao", "bata", "dikhao", "karo", "aur", "ya", "bhai", "yaar", "stocks", "stock",
}


def search_keywords(message: str) -> List[str]:
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\.]{2,}", message or "")
    out = []
    for w in words:
        lw = w.lower()
        if lw in _STOP or lw in _HINGLISH_MARKERS:
            continue
        if lw not in out:
            out.append(lw)
    return out[:5]


_GENERAL_Q = re.compile(r"\b(who is|who was|what is|what are|what's|explain|define|meaning of|capital of|tell me about|"
                        r"write|poem|joke|story|recipe|weather|news|translate|code|calculate|why|when did|history of)\b")


def default_reply(message: str, lang: str, snap: Dict[str, Any], provider_reasons: str = "") -> str:
    """Used when nothing matched. Honest about what happened and still useful."""
    line = snapshot_line(snap, lang)
    general = bool(_GENERAL_Q.search((message or "").lower()))
    if lang == "hi":
        if general:
            intro = ("यह सवाल मेरे वेयरहाउस डेटा से बाहर का लगता है, और अभी मैं **ऑफ़लाइन मोड** में हूँ "
                     "(कोई LLM API key जुड़ी नहीं है), इसलिए खुली बातचीत नहीं कर सकता। ")
        else:
            intro = "मैं आपका सवाल पूरी तरह समझ नहीं पाया, पर मदद ज़रूर करूँगा। "
        return (f"{intro}\n\n{line}\n\nआप ये पूछ सकते हैं:\n{_suggestions(lang)}\n\n"
                "💡 पूरी चैट के लिए `.env` में `GROQ_API_KEY` या `GEMINI_API_KEY` जोड़ें।")
    if lang == "hinglish":
        if general:
            intro = ("Yeh sawaal mere warehouse data se bahar ka lagta hai, aur abhi main **offline mode** mein hoon "
                     "(koi LLM API key connected nahi hai), isliye khuli baatchit nahi kar sakta. ")
        else:
            intro = "Main aapka sawaal poori tarah samajh nahi paya, par madad zaroor karunga. "
        return (f"{intro}\n\n{line}\n\nAap yeh pooch sakte hain:\n{_suggestions(lang)}\n\n"
                "💡 Poori chat ke liye `.env` mein `GROQ_API_KEY` ya `GEMINI_API_KEY` add kijiye.")
    if general:
        intro = ("That sounds like a general question, and I'm currently in **offline mode** (no LLM API key is connected), "
                 "so I can only chat about your warehouse data. ")
    else:
        intro = "I didn't fully catch that, but I can still help with your warehouse. "
    why = f" (AI providers: {provider_reasons})" if provider_reasons else ""
    return (f"{intro}\n\n{line}\n\nTry asking:\n{_suggestions(lang)}\n\n"
            f"💡 For full ChatGPT-style conversation, add `GROQ_API_KEY` or `GEMINI_API_KEY` to `.env`.{why}")
