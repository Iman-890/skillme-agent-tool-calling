import os, json
from groq import Groq

client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "llama-3.3-70b-versatile"

# Tool 1: ek nahi, SARI categories pakarta hai (Parry wala point)
def classify_ticket(message):
    text = message.lower()
    rules = {
        "billing": ["charged", "charge", "payment", "paid", "refund", "money", "subscription"],
        "account": ["log in", "login", "password", "account"],
        "shipping": ["order", "arrived", "delivery", "package", "ships", "delayed", "address"],
        "bug": ["crashes", "not working", "slow", "not loading", "error"],
    }
    found = [cat for cat, words in rules.items() if any(w in text for w in words)]
    return {"categories": found or ["general"], "issue_count": len(found)}

# Tool 2: refund check
def check_refund_eligibility(message):
    text = message.lower()
    eligible = any(w in text for w in ["charged twice", "paid twice", "cancelled", "wrong size", "extra"])
    return {"refund_eligible": eligible, "reason": "Duplicate/extra charge or valid request" if eligible else "Needs manual review"}

# Tool 3: handoff note, dusra masla ghayab nahi hoga
def create_handoff(categories, message):
    primary = categories[0] if categories else "general"
    secondary = categories[1:] if len(categories) > 1 else []
    return {
        "primary_queue": primary,
        "secondary_issues": secondary,
        "handoff_note": f"Primary: {primary}. Also handle: {', '.join(secondary) if secondary else 'none'}. Original: {message}"
    }

TOOLS = [
    {"type": "function", "function": {"name": "classify_ticket", "description": "Classify a ticket into ALL matching categories", "parameters": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}}},
    {"type": "function", "function": {"name": "check_refund_eligibility", "description": "Check if customer can get a refund", "parameters": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}}},
    {"type": "function", "function": {"name": "create_handoff", "description": "Create handoff note preserving secondary issues", "parameters": {"type": "object", "properties": {"categories": {"type": "array", "items": {"type": "string"}}, "message": {"type": "string"}}, "required": ["categories", "message"]}}},
]
FUNCS = {"classify_ticket": classify_ticket, "check_refund_eligibility": check_refund_eligibility, "create_handoff": create_handoff}

def run_agent(ticket):
    messages = [
        {"role": "system", "content": "You are TicketPilot. Use tools. First classify_ticket, then check_refund_eligibility if billing, then create_handoff. Never drop a second issue. End with a short reply to the customer covering ALL issues."},
        {"role": "user", "content": ticket["message"]},
    ]
    trace = []
    for step in range(5):  # max 5 steps wali safety limit
        resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"], "tools_used": trace, "reply": msg.content}
        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            result = FUNCS[call.function.name](**args)
            trace.append({"tool": call.function.name, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"], "tools_used": trace, "reply": "Stopped after 5 steps (safety limit)."}

with open("tickets.json") as f:
    tickets = json.load(f)

results = []
for t in tickets:
    print(f"\n--- Ticket {t['id']} ({t['customer']}): {t['message']}")
    r = run_agent(t)
    print("Tools:", [x["tool"] for x in r["tools_used"]])
    print("Reply:", r["reply"])
    results.append(r)

with open("results.json", "w") as f:
    json.dump(results, f, indent=2)
print("\nDone. Saved results.json")
