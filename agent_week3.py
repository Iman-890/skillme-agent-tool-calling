import os, json, time, math, hashlib, re, requests
from pathlib import Path

API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
CACHE_FILE = Path("embeddings_cache.json")
STOP = set("the a an and or to of in is are i my me can you please for with on it this that".split())

# 1) Load + chunk policies, har chunk ke sath source file ka naam
def load_chunks():
    chunks = []
    for path in sorted(Path("policies").glob("*.txt")):
        for line in path.read_text().splitlines():
            line = line.strip()
            if len(line) > 25:  # title wali chhoti line chor do
                chunks.append({"text": line, "source": path.name})
    return chunks

# 2) Embedding: text ko numbers ki list me badalna, cache ke sath
def embed(text, cache):
    key = hashlib.sha256(text.encode()).hexdigest()
    if key in cache:
        return cache[key], True
    vec = [0.0] * 256
    for word in re.findall(r"[a-z]+", text.lower()):
        if word not in STOP:
            vec[hash(word) % 256] += 1.0
    cache[key] = vec
    return vec, False

def build_index(chunks):
    cache = json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}
    hits = 0
    for c in chunks:
        c["vector"], was_cached = embed(c["text"], cache)
        hits += was_cached
    CACHE_FILE.write_text(json.dumps(cache))
    print(f"Indexed {len(chunks)} chunks. Cache hits: {hits}/{len(chunks)}")
    return cache

def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1
    nb = math.sqrt(sum(y * y for y in b)) or 1
    return dot / (na * nb)

CHUNKS = load_chunks()
CACHE = build_index(CHUNKS)
print("Rebuilding index to prove cache works (no re-embedding):")
build_index(CHUNKS)

# 3) Retrieval tool
def search_policy(query, top_k=3):
    print(f"[TOOL CALL] search_policy({query}, top_k={top_k})")
    qvec, _ = embed(query, {})
    scored = sorted(CHUNKS, key=lambda c: cosine(qvec, c["vector"]), reverse=True)
    results = [{"text": c["text"], "source": c["source"],
                "score": round(cosine(qvec, c["vector"]), 3)} for c in scored[:top_k]]
    for r in results:
        print(f"  [{r['score']}] {r['source']}: {r['text']}")
    if not results or results[0]["score"] < 0.10:
        return {"found": False, "results": results,
                "note": "No policy covers this. Say you cannot confirm. Do not invent a rule."}
    return {"found": True, "results": results}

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

TOOLS = [{"functionDeclarations": [
    {"name": "search_policy", "description": "Search company policy documents. MUST call before answering any policy question.",
     "parameters": {"type": "OBJECT", "properties": {
         "query": {"type": "STRING"}, "top_k": {"type": "INTEGER"}}, "required": ["query"]}},
    {"name": "classify_ticket", "description": "Classify ticket into ALL matching categories",
     "parameters": {"type": "OBJECT", "properties": {"message": {"type": "STRING"}}, "required": ["message"]}},
]}]
FUNCTIONS = {"search_policy": search_policy, "classify_ticket": classify_ticket}

def fallback(ticket, trace):
    print("[FALLBACK] Gemini unavailable, answering from retrieved policy only.")
    s = search_policy(ticket["message"])
    trace.append({"tool": "search_policy", "result": s})
    if s["found"]:
        top = s["results"][0]
        reply = f"According to {top['source']}: \"{top['text']}\""
    else:
        reply = "I cannot confirm this, as no policy document covers it."
    print(f"Agent: {reply}")
    return {"id": ticket["id"], "customer": ticket["customer"], "message": ticket["message"],
            "tools_used": trace, "reply": reply}

def run_agent(ticket):
    print(f"\n--- Ticket {ticket['id']} ({ticket['customer']}): {ticket['message']}")
    prompt = ("You are TicketPilot. First call classify_ticket, then call search_policy for EACH issue. "
              "Answer ONLY using retrieved policy text. Quote the exact rule and cite its source filename. "
              "If search_policy says found=false, say you cannot confirm and do not invent a rule.\n"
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
                trace.append({"tool": call["name"], "result": result})
                parts.append({"functionResponse": {"name": call["name"], "response": {"result": result}}})
            contents.append({"role": "user", "parts": parts})
    except Exception as e:
        print(f"[ERROR] {e}")
        return fallback(ticket, trace)
    return fallback(ticket, trace)

if __name__ == "__main__":
    print("\n=== top_k comparison (stretch) ===")
    search_policy("charged twice refund", top_k=1)
    search_policy("charged twice refund", top_k=3)

    with open("tickets.json") as f:
        all_tickets = json.load(f)
    sample = [t for t in all_tickets if t["id"] in (1, 3, 6, 8)]
    sample.append({"id": 13, "customer": "TestUnknown",
                   "message": "Can I pay with cryptocurrency and get gift wrapping?"})
    results = []
    for t in sample:
        results.append(run_agent(t))
        time.sleep(5)
    with open("results_week3.json", "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nDone. Processed {len(results)}/{len(sample)} tickets. Saved results_week3.json")
