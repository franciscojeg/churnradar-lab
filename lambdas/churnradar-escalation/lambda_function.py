import json


def get_account(event):
    raw = (event.get("sessionAttributes") or {}).get("account_data")
    return json.loads(raw) if raw else None


def build_response(event, body):
    return {
        "messageVersion": "1.0",
        "response": {
            "actionGroup": event.get("actionGroup", ""),
            "function": event.get("function", ""),
            "functionResponse": {
                "responseBody": {"TEXT": {"body": json.dumps(body, ensure_ascii=False)}}
            },
        },
    }


def num(account, key):
    value = account.get(key)
    return 0.0 if value is None or value == "" else float(value)


def lambda_handler(event, context):
    print(json.dumps({"function": event.get("function"), "session": event.get("sessionId")}))
    account = get_account(event)
    if account is None:
        return build_response(event, {"error": "account_data session attribute is missing"})

    params = {p["name"]: p["value"] for p in event.get("parameters", [])}
    risk_level = params.get("risk_level", "")

    escalation_area = "Customer Success"
    if num(account, "tickets_outside_sla") > 0:
        escalation_area = "Soporte"

    return build_response(event, {
        "primary_owner": "Customer Success",
        "escalation_area": escalation_area,
        "account_manager_required": account.get("segment") == "Enterprise" and num(account, "mrr") > 2000,
        "leadership_visibility": risk_level == "Crítico",
    })
