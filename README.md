# SkillMe Agent - Tool Calling

A simple AI agent built with the Gemini API that uses function calling (tools) instead of guessing answers.

## How it works
The agent has 2 tools:
- `get_order_status(order_id)` - looks up an order
- `get_customer_info(customer_id)` - looks up a customer

When the user asks a question, Gemini decides which tool to call, Python runs that function, sends the result back, and Gemini writes the final answer.

## How to run
1. Add your Gemini API key as a GitHub Secret named `GEMINI_API_KEY`
2. Go to Actions > Run Agent > Run workflow
3. Open the run and expand "Run python agent.py" to see the output

## Sample output

USER: Where is my order 101?
TOOL CALL: get_order_status({'order_id': '101'}) -> {'status': 'Shipped', 'item': 'Wireless Mouse', 'eta_days': 2}
AGENT: Your order 101 has been shipped! It contains a Wireless Mouse and is estimated to arrive in 2 days.

USER: Tell me about customer C001
TOOL CALL: get_customer_info({'customer_id': 'C001'}) -> {'name': 'Ali Khan', 'city': 'Lahore', 'plan': 'Premium'}
AGENT: Customer C001 is Ali Khan from Lahore, and he is on the Premium plan.

USER: Where is my order 999?
TOOL CALL: get_order_status({'order_id': '999'}) -> {'error': 'Order not found'}
AGENT: I'm sorry, I couldn't find any information for order 999.

## Week 2: Multi-Tool Agent Loop

TicketPilot now processes 12 support tickets from `tickets.json` in a loop (max 5 tool steps per ticket).

Tools:
- `classify_ticket` - returns ALL matching categories, not just one
- `check_refund_eligibility` - checks refund for billing tickets
- `create_handoff` - primary queue + secondary issues, so a second issue is never lost in handoff

Advanced handling:
- Multi-issue tickets (e.g. "charged twice and cannot log in") are split into primary + secondary queues
- Retries on Gemini 429/503 errors
- Local fallback so no ticket is lost if the API is unavailable

Result: 12/12 tickets processed.
