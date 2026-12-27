import os
import requests

API_KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

ORDERS = {
    "101": {"status": "Shipped", "item": "Wireless Mouse", "delivery": "2 days"},
    "102": {"status": "Delivered", "item": "Keyboard", "delivery": "Done"},
}

CUSTOMERS = {
    "C001": {"name": "Ali Khan", "city": "Lahore", "plan": "Premium"},
    "C002": {"name": "Sara Ahmed", "city": "Karachi", "plan": "Basic"},
}

def get_order_status(order_id):
    print(f"[TOOL CALL] get_order_status(order_id={order_id})")
    return ORDERS.get(str(order_id), {"error": "Order not found"})

def get_customer_info(customer_id):
    print(f"[TOOL CALL] get_customer_info(customer_id={customer_id})")
    return CUSTOMERS.get(str(customer_id), {"error": "Customer not found"})

TOOLS = [
    {
        "functionDeclarations": [
            {
                "name": "get_order_status",
                "description": "Get status, item and delivery time of an order by order ID",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "order_id": {"type": "STRING", "description": "Order ID, e.g. 101"}
                    },
                    "required": ["order_id"],
                },
            },
            {
                "name": "get_customer_info",
                "description": "Get name, city and plan of a customer by customer ID",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "customer_id": {"type": "STRING", "description": "Customer ID, e.g. C001"}
                    },
                    "required": ["customer_id"],
                },
            },
        ]
    }
]

FUNCTIONS = {
    "get_order_status": get_order_status,
    "get_customer_info": get_customer_info,
}

def ask_agent(question):
    print(f"\nUser: {question}")
    contents = [{"role": "user", "parts": [{"text": question}]}]

    for step in range(5):
        response = requests.post(
            URL,
            headers={"x-goog-api-key": API_KEY, "Content-Type": "application/json"},
            json={"contents": contents, "tools": TOOLS},
            timeout=60,
        )
        response.raise_for_status()
        content = response.json()["candidates"][0]["content"]
        contents.append(content)

        function_calls = [p["functionCall"] for p in content["parts"] if "functionCall" in p]

        if not function_calls:
            answer = "".join(p.get("text", "") for p in content["parts"])
            print(f"Agent: {answer}")
            return answer

        response_parts = []
        for call in function_calls:
            result = FUNCTIONS[call["name"]](**call.get("args", {}))
            print(f"[TOOL RESULT] {result}")
            response_parts.append(
                {"functionResponse": {"name": call["name"], "response": {"result": result}}}
            )
        contents.append({"role": "user", "parts": response_parts})

    print("Agent: Sorry, I could not finish in 5 steps.")

if __name__ == "__main__":
    ask_agent("What is the status of order 101?")
    ask_agent("Tell me about customer C001")
    ask_agent("What is the status of order 999?")
