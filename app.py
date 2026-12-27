import json, time
from datetime import datetime, timezone
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from agent_week3 import classify_ticket, search_policy

app = FastAPI(title="TicketPilot API")
REQUESTS = {}  # rate limiting: ip -> [timestamps]

def log_request(ticket_id, category, tools):
    entry = {"ticket_id": ticket_id, "category": category, "tools_called": tools,
             "timestamp": datetime.now(timezone.utc).isoformat()}
    with open("requests.log", "a") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"[LOG] {entry}")

def triage_ticket(ticket):
    """Same agent function used by the API and by evaluate.py."""
    message = (ticket.get("message") or ticket.get("body") or "").strip()
    subject = (ticket.get("subject") or "").strip()
    if not message and not subject:
        return {"error": "Empty ticket: subject or message is required."}, 400
    text = f"{subject} {message}".strip()
    tools = []
    try:
        c = classify_ticket(text)
        tools.append("classify_ticket")
        s = search_policy(text, top_k=3)
        tools.append("search_policy")
    except Exception as e:
        return {"error": f"Agent failed safely: {e}", "outcome": "escalate_to_human"}, 200

    categories = c["categories"]
    # Guardrail: low confidence / ungrounded -> escalate, never guess
    if categories == ["general"] or not s["found"]:
        result = {"id": ticket.get("id"), "category": categories[0], "categories": categories,
                  "outcome": "escalate_to_human", "confidence": "low",
                  "reply": "I cannot confirm this from our policies, so I am escalating to a human agent.",
                  "tools_used": tools, "policy_cited": None}
        log_request(ticket.get("id"), categories[0], tools)
        return result, 200

    top = s["results"][0]
    result = {"id": ticket.get("id"), "category": categories[0], "categories": categories,
              "outcome": "answered", "confidence": "high",
              "reply": f"According to {top['source']}: \"{top['text']}\"",
              "tools_used": tools, "policy_cited": top["source"]}
    log_request(ticket.get("id"), categories[0], tools)
    return result, 200

@app.post("/triage")
async def triage(request: Request):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    REQUESTS[ip] = [t for t in REQUESTS.get(ip, []) if now - t < 60]
    if len(REQUESTS[ip]) >= 30:
        return JSONResponse({"error": "Rate limit exceeded, try again in a minute."}, status_code=429)
    REQUESTS[ip].append(now)
    try:
        ticket = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
    result, status = triage_ticket(ticket)
    return JSONResponse(result, status_code=status)

@app.post("/triage/batch")
async def triage_batch(request: Request):
    try:
        tickets = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
    start = time.time()
    results = []
    for t in tickets:
        t0 = time.time()
        result, _ = triage_ticket(t)
        result["latency_ms"] = round((time.time() - t0) * 1000, 1)
        results.append(result)
    return {"results": results, "total_latency_ms": round((time.time() - start) * 1000, 1)}

@app.get("/")
def health():
    return {"status": "ok", "service": "TicketPilot"}
