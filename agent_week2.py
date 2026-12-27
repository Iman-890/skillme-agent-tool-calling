import os, json, time, requests

API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

def classify_ticket(message):
    print(f"[TOOL CALL] classify_ticket({message})")
    text = message.lower()
    rules = {
        "billing": ["charged", "charge", "paid", "refund", "money", "subscription"],
        "account": ["log in", "login", "password", "account"],
        "shipping": ["order", "arrived", "delivery", "package", "ships", "delayed", "address"],
        "bug": ["crashes", "not working", "slow", "not loading", "error"],
    }
    found = [c for c, words in rules.items() if any(w in text for w in words)]
    return {"categories": found or ["general"], "issue_count": len(found)}

def check_refund_eligibility(message):
    print(f"[TOOL CALL] check_refund_eligibility({message})")
    text = message.lower()
    ok = any(w in text for w in ["charged twice", "paid twice", "cancelled", "wrong size", "extra"])
    return {"refund_eligible": ok, "reason": "Duplicate/extra charge or valid request" if ok else "Needs manual review"}

def create_handoff(categories, message):
    print(f"[TOOL CALL] create_handoff({categories})")
    primary = categories[0] if categories else "general"
    secondary = categories[1:] if len(categories) > 1 else []
    return {"primary_queue": primary, "secondary_issues": secondary,
            "handoff_note": f"Primary: {primary}. Also handle: {', '.join(secondary) if secondary else 'none'}. Original: {message}"}

TOOLS = [{"functionDeclarations": [
    {"name": "classify_ticket", "description": "Classify ticket into ALL matching categories",
     "parameters": {"type": "OBJECT", "properties": {"message": {"type": "STRING"}}, "required": ["message"]}},
    {"name": "check_refund_eligibility", "description": "Check if customer can get a refund",
     "parameters": {"type": "OBJECT", "properties": {"message": {"type": "STRING"}}, "required": ["message"]}},
    {"name": "create_handoff", "description": "Create handoff note preserving secondary issues",
     "parameters": {"type": "OBJECT", "properties": {
         "categories": {"type": "ARRAY", "items": {"type": "STRING"}},
         "message": {"type": "STRING"}}, "required": ["categories", "message"]}},
]}]

FUNCTIONS = {"classify_ticket": classify_ticket,
             "check_refund_eligibility": check_refund_eligibility,
             "create_handoff": create_handoff}

def fallback(ticket, trace):
    print("[FALLBACK] Gemini unavailable, using local tools so no ticket is lost.")
    c = classify_ticket(ticket["message"])
    trace.append({"tool": "classify_ticket", "result": c})
    if "billing" in c["categories"]:
        r = check_refund_eligibility(ticket["message"])
        trace.append({"tool": "check_refund_eligibility", "result": r})
    h = create_handoff(c["categories"], ticket["message"])
    trace.append({"tool": "create_handoff", "result": h})
    reply = f"Thanks {ticket['customer']}, we received your ticket. Primary queue: {h['primary_queue']}. Secondary issues preserved: {h['secondary_issues'] or 'none'}."
    print(f"Agent: {reply}")
    return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"],
            "tools_used": trace, "reply": reply}

def run_agent(ticket):
    print(f"\n--- Ticket {ticket['id']} ({ticket['customer']}): {ticket['message']}")
    prompt = ("You are TicketPilot. First call classify_ticket. If billing is a category, "
              "call check_refund_eligibility. Then call create_handoff with ALL categories. "
              "Never drop a second issue. End with a short reply covering ALL issues.\n"
              f"Ticket: {ticket['message']}")
    contents = [{"role": "user", "parts": [{"text": prompt}]}]
    trace = []
    try:
        for step in range(5):
            for attempt in range(4):
                r = requests.post(URL, headers={"x-goog-api-key": API_KEY, "Content-Type": "application/json"},
                                  json={"contents": contents, "tools": TOOLS}, timeout=60)
                if r.status_code not in (429, 503):
                    break
                print(f"Gemini busy ({r.status_code}), waiting 20s and retrying...")
                time.sleep(20)
            r.raise_for_status()
            content = r.json()["candidates"][0]["content"]
            contents.append(content)
            calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
            if not calls:
                answer = "".join(p.get("text", "") for p in content.get("parts", []))
                print(f"Agent: {answer}")
                return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"],
                        "tools_used": trace, "reply": answer}
            parts = []
            for call in calls:
                result = FUNCTIONS[call["name"]](**call.get("args", {}))
                print(f"[TOOL RESULT] {result}")
                trace.append({"tool": call["name"], "result": result})
                parts.append({"functionResponse": {"name": call["name"], "response": {"result": result}}})
            contents.append({"role": "user", "parts": parts})
    except Exception as e:
        print(f"[ERROR] {e}")
        return fallback(ticket, trace)
    print("Agent: Stopped after 5 steps (safety limit).")
    return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"],
            "tools_used": trace, "reply": "Stopped after 5 steps (safety limit)."}

if __name__ == "__main__":
    with open("tickets.json") as f:
        tickets = json.load(f)
    results = []
    for t in tickets:
        results.append(run_agent(t))
        time.sleep(5)
    with open("results.json", "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nDone. Processed {len(results)}/{len(tickets)} tickets. Saved results.json")
