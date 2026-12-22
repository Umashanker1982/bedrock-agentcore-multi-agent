"""Enterprise-style tools exposed through AgentCore Gateway (one Lambda, three tools).

AgentCore Gateway calls this Lambda with the tool arguments as the event and the
tool name in context.client_context.custom["bedrockAgentCoreToolName"]
(formatted "<target>___<tool>"). All data is invented test data.
"""
import json
import logging
import uuid
from datetime import datetime, timezone

log = logging.getLogger()
log.setLevel(logging.INFO)

CUSTOMERS = {
    "C-1001": {"customer_id": "C-1001", "name": "Priya Raman", "tier": "Gold",
               "email": "priya.raman@example.com", "open_tickets": 1, "region": "US-East"},
    "C-1002": {"customer_id": "C-1002", "name": "Marcus Lee", "tier": "Silver",
               "email": "marcus.lee@example.com", "open_tickets": 0, "region": "US-West"},
    "C-1003": {"customer_id": "C-1003", "name": "Elena Novak", "tier": "Bronze",
               "email": "elena.novak@example.com", "open_tickets": 3, "region": "EU-Central"},
}

ORDERS = [
    {"order_id": "O-5001", "customer_id": "C-1001", "item": "Wireless headset", "amount": 129.00,
     "status": "DELAYED", "carrier_eta": "2026-12-28", "note": "Held at regional hub"},
    {"order_id": "O-5002", "customer_id": "C-1001", "item": "USB-C dock", "amount": 89.50,
     "status": "DELIVERED", "carrier_eta": "2026-12-10", "note": ""},
    {"order_id": "O-5003", "customer_id": "C-1002", "item": "4K monitor", "amount": 349.99,
     "status": "SHIPPED", "carrier_eta": "2026-12-24", "note": ""},
    {"order_id": "O-5004", "customer_id": "C-1003", "item": "Keyboard", "amount": 59.00,
     "status": "REFUND_REQUESTED", "carrier_eta": None, "note": "Arrived damaged"},
]

ALLOWED_CHANNELS = {"email", "sms"}


def get_customer_record(args):
    cid = str(args.get("customer_id", "")).strip().upper()
    rec = CUSTOMERS.get(cid)
    if not rec:
        return {"found": False, "error": f"No customer with id {cid!r}"}
    return {"found": True, "customer": rec}


def query_orders(args):
    cid = str(args.get("customer_id", "")).strip().upper()
    status = (args.get("status") or "").strip().upper()
    rows = [o for o in ORDERS if o["customer_id"] == cid and (not status or o["status"] == status)]
    return {"customer_id": cid, "count": len(rows), "orders": rows}


def send_notification(args):
    cid = str(args.get("customer_id", "")).strip().upper()
    channel = str(args.get("channel", "email")).lower()
    message = str(args.get("message", "")).strip()
    if cid not in CUSTOMERS:
        return {"sent": False, "error": f"Unknown customer {cid!r}"}
    if channel not in ALLOWED_CHANNELS:
        return {"sent": False, "error": f"Channel must be one of {sorted(ALLOWED_CHANNELS)}"}
    if not message or len(message) > 500:
        return {"sent": False, "error": "Message must be 1-500 characters"}
    # Simulated send: nothing leaves AWS. Logged for the audit trail.
    nid = "N-" + uuid.uuid4().hex[:8]
    log.info(json.dumps({"audit": "notification", "id": nid, "customer_id": cid, "channel": channel}))
    return {"sent": True, "notification_id": nid, "channel": channel,
            "to": CUSTOMERS[cid]["email"] if channel == "email" else "+1-555-0100 (test)",
            "sent_at": datetime.now(timezone.utc).isoformat()}


HANDLERS = {"get_customer_record": get_customer_record,
            "query_orders": query_orders,
            "send_notification": send_notification}


def lambda_handler(event, context):
    full = ""
    try:
        full = context.client_context.custom["bedrockAgentCoreToolName"]
    except Exception:  # direct test invoke
        full = event.pop("_tool", "")
    tool = full.split("___")[-1]
    log.info(json.dumps({"tool_call": tool, "args": event}))
    fn = HANDLERS.get(tool)
    if not fn:
        return {"error": f"Unknown tool {tool!r}"}
    return fn(event)
