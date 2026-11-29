import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import PurePosixPath
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from archforge.generation import GenerationRequest, generate, router
from archforge.templates import list_templates


def fixture_graph():
    return list_templates()[0]["architecture"].model_dump(mode="json")


def bundle(runtime):
    return generate(GenerationRequest(architecture=fixture_graph(), runtime=runtime))


def extract(file_list, target):
    for file in file_list:
        path = target / file["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(file["content"], encoding="utf-8")


@pytest.mark.parametrize("runtime", ["fastapi", "typescript", "go", "java"])
def test_preview_matches_repeatable_archive(runtime):
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        payload = {"architecture": fixture_graph(), "runtime": runtime}
        preview = client.post("/api/generation/preview", json=payload).json()
        first = client.post("/api/generation/archive", json=payload)
        assert first.status_code == 200
        assert first.content == client.post("/api/generation/archive", json=payload).content
        assert first.headers["content-type"] == "application/zip"
        assert preview["archive_name"] in first.headers["content-disposition"]
        expected = {file["path"]: file["content"] for file in preview["files"]}
        with ZipFile(io.BytesIO(first.content)) as archive:
            assert expected == {path: archive.read(path).decode() for path in archive.namelist()}
        assert preview["entrypoint"] in expected
        assert len(preview["workloads"]) == 4
        assert len(preview["references"]) == 4
        assert json.loads(expected["architecture.json"]) == payload["architecture"]
        assert client.post("/api/generation/preview", json={**payload, "runtime": "missing"}).status_code == 422


def test_resources_topology_and_colliding_names_are_grounded_in_graph():
    graph = fixture_graph()
    graph["nodes"].extend([
        {"id": "A_b", "label": '../"unsafe\nname"', "type": "microservice"},
        {"id": "a-b", "label": "..\\escape", "type": "worker"},
    ])
    result = generate(GenerationRequest(architecture=graph))
    files = {f["path"]: f["content"] for f in result["files"]}
    services = {s["id"]: s["service"] for s in result["workloads"]}
    assert len(services) == len(set(services.values()))
    assert all(re.fullmatch(r"svc-[a-z0-9-]+", value) for value in services.values())
    assert all(not PurePosixPath(p).is_absolute() and ".." not in PurePosixPath(p).parts for p in files)
    unusual = json.loads(files[f"services/{services['A_b']}.json"])
    assert unusual["label"] == '../"unsafe\nname"'
    order = json.loads(files["services/svc-orders.json"])
    assert {e["target"] for e in order["outbound"]} == {"postgres", "queue"}
    assert all(e["service"] is None for e in order["outbound"])
    manifests = json.loads(files["k8s/workloads.json"])["items"]
    deployments = [r for r in manifests if r["kind"] == "Deployment"]
    compose = json.loads(files["compose.json"])["services"]
    assert sum("build" in c for c in compose.values()) == 1
    for deployment in deployments:
        name = deployment["metadata"]["name"]
        node = next(n for n in graph["nodes"] if services.get(n["id"]) == name)
        config = node.get("config", {})
        spec = deployment["spec"]
        container = spec["template"]["spec"]["containers"][0]
        assert spec["replicas"] == compose[name]["deploy"]["replicas"] == config.get("replicas", 1)
        assert container["resources"]["limits"]["memory"] == f"{config.get('memory_mb', 1024)}Mi"
        assert container["image"] == compose[name]["image"]
        assert container["env"][0]["value"] == name
        assert container["readinessProbe"]["httpGet"]["path"] == "/health"
        assert spec["selector"]["matchLabels"] == spec["template"]["metadata"]["labels"]


def test_reference_only_graph_downloads_design_and_explanation():
    request = GenerationRequest(architecture={"nodes": [{"id": "db", "label": "Database", "type": "postgresql"}]})
    result = generate(request)
    assert result["workloads"] == []
    assert {f["path"] for f in result["files"]} == {"architecture.json", "README.md"}
    assert result["entrypoint"] == "README.md"


@pytest.mark.parametrize("runtime", ["fastapi", "typescript", "go", "java"])
def test_generated_service_http_contract(tmp_path, runtime):
    commands = {
        "fastapi": [[sys.executable, "-m", "pytest", "-q", "tests/test_service.py"]],
        "typescript": [["node", "--experimental-strip-types", "--test", "tests/service.test.ts"]],
        "go": [["go", "test", "./..."]],
        "java": [["javac", "--release", "21", "-d", "classes", "src/Main.java", "tests/ServiceTest.java"],
                 ["java", "-cp", "classes", "ServiceTest"]],
    }[runtime]
    if not all(shutil.which(command[0]) for command in commands):
        pytest.skip(f"{runtime} toolchain unavailable")
    if runtime == "typescript":
        version = subprocess.check_output(["node", "--version"], text=True).strip().lstrip("v")
        if tuple(map(int, version.split(".")[:2])) < (22, 13):
            pytest.skip("Generated TypeScript starter requires Node 22.13+")
    if runtime == "java":
        version = subprocess.check_output(["javac", "-version"], text=True).strip()
        if int(version.split()[-1].split(".")[0]) < 21:
            pytest.skip("Generated Java starter requires JDK 21+")
    extract(bundle(runtime)["files"], tmp_path)
    env = {**os.environ, "GOTOOLCHAIN": "local", "GOPROXY": "off"}
    env.pop("SERVICE_ID", None)
    for command in commands:
        subprocess.run(command, cwd=tmp_path, check=True, timeout=120, capture_output=True, text=True, env=env)
