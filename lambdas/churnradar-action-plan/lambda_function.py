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
    actions = []

    if risk_level == "Crítico":
        actions.append("Agendar reunión de recuperación en las próximas 48 horas")
    elif risk_level == "En Riesgo":
        actions.append("Agendar check-in con el cliente en los próximos 5 días")

    if num(account, "tickets_outside_sla") > 0:
        actions.append("Escalar los incumplimientos de SLA al equipo de soporte")

    if account.get("segment") == "Enterprise" and num(account, "mrr") > 2000:
        actions.append("Alinear la estrategia de la cuenta con el Account Manager")

    if num(account, "last_meeting_days_ago") > 30:
        actions.append("Retomar la cadencia de reuniones con el cliente")

    if num(account, "adoption_rate") < 50 and account.get("main_module"):
        actions.append(f"Crear un plan de adopción enfocado en {account['main_module']}")

    if risk_level == "Saludable":
        actions.append("Mantener la cadencia actual y buscar oportunidades de expansión")

    actions.append("Establecer un checkpoint de seguimiento en 7 días")
    return build_response(event, {"risk_level": risk_level, "actions": actions})
