import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from archforge import provider
from archforge.architect import Brief, plan_architecture
from archforge.pricing import router
from archforge.provider import provider_status


def graph():
    return {"name": "Generated API", "nodes": [
        {"id": "users", "type": "client", "label": "Visitors"},
        {"id": "backend", "type": "rest_api", "label": "Web API", "config": {"replicas": 3}},
    ], "edges": [{"id": "request", "source": "users", "target": "backend"}]}


@pytest.fixture
def endpoint(monkeypatch):
    proposal = {"architecture": graph(), "decisions": ["One API."], "risks": ["One region."],
                "assumptions": ["Three replicas."], "alternative": "Use a queue."}
    state = {"body": {"choices": [{"message": {"content": json.dumps(proposal)}}]}, "calls": [], "status": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["content-length"])))
            state["calls"].append((self.path, self.headers.get("Authorization"), data))
            self.send_response(state["status"])
            self.end_headers()
            self.wfile.write(json.dumps(state["body"]).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("ARCHFORGE_LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        monkeypatch.setenv("ARCHFORGE_LLM_MODEL", "local-test")
        monkeypatch.setenv("ARCHFORGE_LLM_API_KEY", "test-only")
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield state
        finally:
            server.shutdown()
            thread.join()


def brief(use_provider=False, language="en"):
    return Brief(name="Prototype", requirements="Payments for commerce with video, chat and news feeds.",
                 use_provider=use_provider, language=language)


def test_consent_language_bounded_retrieval_and_provider_graph(endpoint):
    local = plan_architecture(brief(language="tr"))
    assert not endpoint["calls"]
    assert local["fallback_reason"] is None and local["method"] == "rules-based"
    assert "Tepe trafik" in local["assumptions"][0]
    assert provider_status() == {"configured": True, "host": "127.0.0.1", "model": "local-test"}
    result = plan_architecture(brief(True, "tr"))
    assert result["method"] == "llm" and result["model"] == "local-test" and result["fallback_reason"] is None
    assert result["architecture"].name == "Prototype"
    assert result["architecture"].nodes[1].position.x > result["architecture"].nodes[0].position.x
    path, auth, payload = endpoint["calls"][0]
    assert (path, auth, payload["model"]) == ("/v1/chat/completions", "Bearer test-only", "local-test")
    assert "Turkish" in payload["messages"][0]["content"]
    context = json.loads(payload["messages"][1]["content"])
    assert len(context["patterns"]) == 3
    assert [item["id"] for item in context["patterns"]] == result["retrieved_patterns"]
    assert "use_provider" not in context["brief"]


@pytest.mark.parametrize("problem", ["empty", "unknown_node", "unexpected", "coerced", "cycle", "disconnected", "oversize"])
def test_invalid_model_output_preserves_local_result(endpoint, problem):
    message = endpoint["body"]["choices"][0]["message"]
    value = json.loads(message["content"])
    topology = value["architecture"]
    if problem == "empty":
        topology["nodes"] = topology["edges"] = []
    if problem == "unknown_node":
        topology["edges"][0]["target"] = "missing"
    if problem == "unexpected":
        value["commands"] = ["extra"]
    if problem == "coerced":
        topology["nodes"][1]["config"]["replicas"] = "3"
    if problem == "cycle":
        topology["edges"].append({"id": "reverse", "source": "backend", "target": "users"})
    if problem == "disconnected":
        topology["nodes"].append({"id": "island", "label": "Island", "type": "redis"})
    message["content"] = "x" * (provider.MAX_RESPONSE_BYTES + 1) if problem == "oversize" else json.dumps(value)
    result = plan_architecture(brief(True))
    assert result == {**plan_architecture(brief()), "fallback_reason": "provider_invalid"}


def test_configuration_redirect_and_deadline_fallback(endpoint, monkeypatch):
    endpoint["status"] = 307
    assert plan_architecture(brief(True))["fallback_reason"] == "provider_unavailable"
    monkeypatch.setattr(provider, "DEADLINE_SECONDS", 0)
    assert plan_architecture(brief(True))["fallback_reason"] == "provider_timeout"
    monkeypatch.setenv("ARCHFORGE_LLM_BASE_URL", "https://provider.invalid/v1?secret=example")
    assert provider_status() == {"configured": False, "model": None, "host": None}
    assert plan_architecture(brief(True))["fallback_reason"] == "provider_configuration"
    monkeypatch.delenv("ARCHFORGE_LLM_BASE_URL")
    assert plan_architecture(brief(True))["fallback_reason"] == "provider_unconfigured"


@pytest.fixture
def pricing_api():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_catalog_quotes_per_provider_and_discloses_meter_sources(pricing_api):
    catalog = pricing_api.get("/api/pricing/catalog").json()
    assert catalog["currency"] == "USD"
    assert catalog["retrieved_at"] == "2026-11-30"
    for cloud in catalog["providers"]:
        assert {sku["profile"] for sku in cloud["skus"]} == {"small", "medium", "storage", "transfer"}
        assert all(sku["rate"] > 0 and sku["unit"] and sku["source"].startswith("https://") for sku in cloud["skus"])
    req = {"architecture": graph(), "hours": 100, "storage_gib": 100, "egress_gib": 200,
           "profiles": {"backend": "medium"}}
    quote = pricing_api.post("/api/pricing/compare", json=req).json()
    assert quote == pricing_api.post("/api/pricing/compare", json=req).json()
    assert quote["version"] == catalog["version"]
    assert [(p["id"], p["items"][0]["sku"], p["compute"], p["storage"], p["transfer"], p["total"])
            for p in quote["providers"]] == [
        ("aws", "t3.medium", 12.48, 2.30, 9.00, 23.78),
        ("azure", "Standard_B2s", 12.48, 2.08, 9.98, 24.54),
        ("gcp", "e2-medium", 11.32, 2.30, 24.00, 37.62),
    ]
    assert all(len(p["items"]) == 1 and p["items"][0]["metered_hours"] == 300 for p in quote["providers"])


def test_unsupported_usage_and_free_allowances(pricing_api):
    req = {"architecture": graph()}
    for invalid in ({"profiles": {"users": "small"}}, {"profiles": {"missing": "medium"}},
                    {"hours": 745}, {"storage_gib": 51201}, {"egress_gib": 1025}):
        assert pricing_api.post("/api/pricing/compare", json={**req, **invalid}).status_code == 422
    empty = pricing_api.post("/api/pricing/compare", json={**req, "hours": 0, "egress_gib": 1}).json()
    assert [p["total"] for p in empty["providers"]] == [0, 0, 0.12]
