import base64
import json
import os
import uuid

import boto3
from botocore.config import Config

AGENT_ID = os.environ["AGENT_ID"]
AGENT_ALIAS_ID = os.environ.get("AGENT_ALIAS_ID", "TSTALIASID")
ORIGIN_VERIFY_SECRET = os.environ["ORIGIN_VERIFY_SECRET"]

# HTTP API cuts the request at 30 s, so fail fast and return a readable error
client = boto3.client(
    "bedrock-agent-runtime",
    config=Config(read_timeout=27, connect_timeout=3, retries={"max_attempts": 0}),
)


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def lambda_handler(event, context):
    # Only CloudFront knows this header value (set as an origin custom header)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-origin-verify") != ORIGIN_VERIFY_SECRET:
        return respond(403, {"error": "Forbidden"})

    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        account = json.loads(body)
    except json.JSONDecodeError:
        return respond(400, {"error": "El body debe ser un JSON válido"})
    if not isinstance(account, dict) or not account:
        return respond(400, {"error": "Envía los datos de una cuenta como objeto JSON"})

    account_json = json.dumps(account, ensure_ascii=False)
    prompt = (
        "Analiza el riesgo de churn de esta cuenta SaaS y entrega el diagnóstico completo. "
        f"Datos de la cuenta: {account_json}"
    )

    try:
        result = client.invoke_agent(
            agentId=AGENT_ID,
            agentAliasId=AGENT_ALIAS_ID,
            sessionId=str(uuid.uuid4()),
            inputText=prompt,
            # Action Group Lambdas read the numbers from here, not from the model
            sessionState={"sessionAttributes": {"account_data": account_json}},
        )
        diagnosis = ""
        for item in result["completion"]:
            if "chunk" in item:
                diagnosis += item["chunk"]["bytes"].decode("utf-8")
    except Exception as e:
        print(json.dumps({"error": type(e).__name__, "detail": str(e)}))
        return respond(502, {"error": "No se pudo completar el análisis. Revisa los logs de la Lambda."})

    return respond(200, {"diagnosis": diagnosis})
