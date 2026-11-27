"""Local tests for the ChurnRadar Lambdas. Bedrock is mocked, so they run
without credentials or network.

Run from the repository root:
    pip install boto3
    python -m unittest discover tests
"""
import base64
import importlib.util
import json
import os
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
os.environ.update(AGENT_ID="AGENT12345", ORIGIN_VERIFY_SECRET="s3cr3t", AWS_DEFAULT_REGION="us-east-1")
DEMOS = json.loads((ROOT / "data" / "cuentas_demo.json").read_text())


def load(name):
    path = ROOT / "lambdas" / name / "lambda_function.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def event(name):
    return json.loads((ROOT / "events" / name).read_text())


def agent_event(function, account, risk_level=None):
    params = [] if risk_level is None else [{"name": "risk_level", "type": "string", "value": risk_level}]
    return {
        "actionGroup": function, "function": function, "parameters": params,
        "sessionAttributes": {"account_data": json.dumps(account)},
    }


def body(out):
    return json.loads(out["response"]["functionResponse"]["responseBody"]["TEXT"]["body"])


risk = load("churnradar-calculate-risk")
plan = load("churnradar-action-plan")
escalation = load("churnradar-escalation")


class RiskTests(unittest.TestCase):
    def level(self, account):
        return body(risk.lambda_handler(agent_event("calculateRiskLevel", account), None))

    def test_demo_levels(self):
        self.assertEqual(self.level(DEMOS[0])["risk_level"], "Crítico")
        self.assertEqual(self.level(DEMOS[0])["risk_score"], 14)
        self.assertEqual(self.level(DEMOS[1])["risk_level"], "En Riesgo")
        self.assertEqual(self.level(DEMOS[1])["risk_score"], 4)
        self.assertEqual(self.level(DEMOS[2])["risk_level"], "Saludable")
        self.assertEqual(self.level(DEMOS[2])["risk_score"], 1)

    def test_missing_fields_are_reported(self):
        account = json.loads((ROOT / "events" / "cuenta-incompleta.json").read_text())
        result = self.level(account)
        self.assertEqual(result["missing_fields"], ["adoption_rate", "last_nps"])
        self.assertEqual(result["risk_level"], "Saludable")

    def test_numbers_as_strings(self):
        account = {k: str(v) for k, v in DEMOS[0].items()}
        self.assertEqual(self.level(account)["risk_level"], "Crítico")

    def test_no_session_attribute(self):
        out = risk.lambda_handler({"function": "calculateRiskLevel", "parameters": []}, None)
        self.assertIn("missing", body(out)["error"])

    def test_event_file(self):
        out = risk.lambda_handler(event("calculate-risk.json"), None)
        self.assertEqual(out["messageVersion"], "1.0")
        self.assertEqual(out["response"]["function"], "calculateRiskLevel")


class PlanAndEscalationTests(unittest.TestCase):
    def test_critical_plan(self):
        actions = body(plan.lambda_handler(agent_event("recommendActionPlan", DEMOS[0], "Crítico"), None))["actions"]
        self.assertEqual(actions[0], "Agendar reunión de recuperación en las próximas 48 horas")
        self.assertIn("Crear un plan de adopción enfocado en Reporting", actions)
        self.assertEqual(actions[-1], "Establecer un checkpoint de seguimiento en 7 días")

    def test_healthy_plan(self):
        actions = body(plan.lambda_handler(agent_event("recommendActionPlan", DEMOS[2], "Saludable"), None))["actions"]
        self.assertIn("Mantener la cadencia actual y buscar oportunidades de expansión", actions)
        self.assertFalse(any("SLA" in a for a in actions))

    def test_escalation(self):
        critical = body(escalation.lambda_handler(agent_event("classifyEscalation", DEMOS[0], "Crítico"), None))
        self.assertEqual(critical["escalation_area"], "Soporte")
        self.assertTrue(critical["account_manager_required"])
        self.assertTrue(critical["leadership_visibility"])
        smb = body(escalation.lambda_handler(agent_event("classifyEscalation", DEMOS[1], "En Riesgo"), None))
        self.assertFalse(smb["account_manager_required"])
        self.assertFalse(smb["leadership_visibility"])


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.fake = mock.MagicMock()
        with mock.patch("boto3.client", return_value=self.fake):
            self.orch = load("churnradar-orchestrator")

    def http_event(self, body_text, secret="s3cr3t", b64=False):
        ev = event("orchestrator-http-api.json")
        ev["headers"]["x-origin-verify"] = secret
        ev["body"] = base64.b64encode(body_text.encode()).decode() if b64 else body_text
        ev["isBase64Encoded"] = b64
        return ev

    def test_rejects_without_cloudfront_header(self):
        out = self.orch.lambda_handler(self.http_event(json.dumps(DEMOS[0]), secret="wrong"), None)
        self.assertEqual(out["statusCode"], 403)
        self.fake.invoke_agent.assert_not_called()

    def test_bad_json(self):
        self.assertEqual(self.orch.lambda_handler(self.http_event("{nope"), None)["statusCode"], 400)
        self.assertEqual(self.orch.lambda_handler(self.http_event(""), None)["statusCode"], 400)

    def test_happy_path_uses_session_attributes(self):
        self.fake.invoke_agent.return_value = {"completion": [
            {"chunk": {"bytes": "**Nivel de riesgo:** ".encode()}},
            {"trace": {}},
            {"chunk": {"bytes": "En Riesgo".encode()}},
        ]}
        out = self.orch.lambda_handler(self.http_event(json.dumps(DEMOS[1]), b64=True), None)
        self.assertEqual(out["statusCode"], 200)
        self.assertEqual(json.loads(out["body"])["diagnosis"], "**Nivel de riesgo:** En Riesgo")
        kwargs = self.fake.invoke_agent.call_args.kwargs
        self.assertEqual(kwargs["agentId"], "AGENT12345")
        self.assertEqual(kwargs["agentAliasId"], "TSTALIASID")
        sent = json.loads(kwargs["sessionState"]["sessionAttributes"]["account_data"])
        self.assertEqual(sent["health_score"], 55)

    def test_agent_error_returns_502(self):
        self.fake.invoke_agent.side_effect = RuntimeError("boom")
        out = self.orch.lambda_handler(self.http_event(json.dumps(DEMOS[0])), None)
        self.assertEqual(out["statusCode"], 502)


if __name__ == "__main__":
    unittest.main()
