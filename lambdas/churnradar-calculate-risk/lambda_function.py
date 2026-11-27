import json

# Signals expected in the account data (health_score and adoption_rate on a 0-100 scale,
# last_nps on a -100 to 100 scale)
SIGNALS = [
    "health_score", "adoption_rate", "last_nps", "open_tickets",
    "tickets_outside_sla", "last_meeting_days_ago", "segment", "mrr",
]


def get_account(event):
    # The orchestrator sends the account as a session attribute, so the model
    # never has to copy the numbers into the function call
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
    return None if value is None or value == "" else float(value)


def lambda_handler(event, context):
    params = {p["name"]: p["value"] for p in event.get("parameters", [])}
    print(json.dumps({"function": event.get("function"), "account_name": params.get("account_name")}))
    account = get_account(event)
    if account is None:
        return build_response(event, {"error": "account_data session attribute is missing"})

    missing = [s for s in SIGNALS if account.get(s) in (None, "")]
    score, reasons = 0, []

    health = num(account, "health_score")
    if health is not None and health < 50:
        score += 3
        reasons.append("Health score bajo (menor a 50)")

    adoption = num(account, "adoption_rate")
    if adoption is not None and adoption < 30:
        score += 3
        reasons.append("Adopción muy baja (menor a 30%)")

    nps = num(account, "last_nps")
    if nps is not None and nps < 0:
        score += 2
        reasons.append("NPS detractor")

    tickets = num(account, "open_tickets")
    if tickets is not None and tickets > 5:
        score += 2
        reasons.append("Alta fricción de soporte (más de 5 tickets abiertos)")

    outside_sla = num(account, "tickets_outside_sla")
    if outside_sla is not None and outside_sla > 0:
        score += 2
        reasons.append("Tickets fuera de SLA")

    last_meeting = num(account, "last_meeting_days_ago")
    if last_meeting is not None and last_meeting > 30:
        score += 1
        reasons.append("Sin reunión en más de 30 días")

    mrr = num(account, "mrr")
    if account.get("segment") == "Enterprise" and mrr is not None and mrr > 2000:
        score += 1
        reasons.append("Cuenta Enterprise de alto valor")

    if score >= 7:
        level, priority = "Crítico", "Alta"
    elif score >= 4:
        level, priority = "En Riesgo", "Media"
    else:
        level, priority = "Saludable", "Baja"

    return build_response(event, {
        "risk_level": level,
        "priority": priority,
        "risk_score": score,
        "main_reasons": reasons,
        "missing_fields": missing,
    })
