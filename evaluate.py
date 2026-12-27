import json
from fastapi.testclient import TestClient
from app import app

client = TestClient(app)

with open("eval_tickets.json") as f:
    tickets = json.load(f)

passed, failures = 0, []
print("=== TicketPilot Evaluation ===")
for t in tickets:
    r = client.post("/triage", json={"id": t["id"], "message": t["message"]})
    data = r.json()
    ok = (data.get("category") == t["expected_category"]
          and data.get("outcome") == t["expected_outcome"])
    print(f"Ticket {t['id']}: expected {t['expected_category']}/{t['expected_outcome']} "
          f"got {data.get('category')}/{data.get('outcome')} -> {'PASS' if ok else 'FAIL'}")
    if ok:
        passed += 1
    else:
        failures.append({"id": t["id"], "expected": t["expected_category"],
                         "got": data.get("category"), "message": t["message"]})

accuracy = passed / len(tickets) * 100
print(f"\nAccuracy: {passed}/{len(tickets)} = {accuracy:.1f}%")
print("Failures:", failures if failures else "none")

print("\n=== Malformed input test ===")
r = client.post("/triage", json={"id": 99, "message": ""})
print(f"Empty ticket -> status {r.status_code}: {r.json()}")

print("\n=== Batch endpoint test (stretch) ===")
r = client.post("/triage/batch", json=[{"id": t["id"], "message": t["message"]} for t in tickets[:3]])
print(f"Batch of 3 -> total_latency_ms: {r.json()['total_latency_ms']}")

with open("eval_results.json", "w") as f:
    json.dump({"accuracy_percent": accuracy, "passed": passed,
               "total": len(tickets), "failures": failures}, f, indent=2)
print("\nSaved eval_results.json")
