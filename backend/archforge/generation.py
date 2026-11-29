"""Generate downloadable source and deployment files from a validated architecture."""

import hashlib
import io
import json
import math
import re
import zipfile
from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Response

from .schema import Architecture, Node, NodeType, Schema
from .starter_sources import COMMANDS, source_files


Runtime = Literal["fastapi", "typescript", "go", "java"]
WORKLOAD_TYPES = {
    NodeType.API_GATEWAY, NodeType.REST_API, NodeType.GRAPHQL, NodeType.MICROSERVICE,
    NodeType.AUTH, NodeType.WORKER, NodeType.KUBERNETES_POD, NodeType.CONTAINER,
}
ENTRYPOINTS = {"fastapi": "app.py", "typescript": "src/service.ts", "go": "main.go", "java": "src/Main.java"}
router = APIRouter(prefix="/api/generation", tags=["generation"])


class GenerationRequest(Schema):
    architecture: Architecture
    runtime: Runtime = "fastapi"


def json_file(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def slug(text: str, fallback: str) -> str:
    return re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")[:46].rstrip("-") or fallback


def service_ids(nodes: list[Node]) -> dict[str, str]:
    result = {}
    used = set()
    for node in sorted(nodes, key=lambda n: n.id):
        base = "svc-" + slug(node.id, "node")
        name = base
        suffix = 2
        while name in used:
            name = f"{base}-{suffix}"
            suffix += 1
        result[node.id] = name
        used.add(name)
    return result


def infrastructure(workloads: list[Node], names: dict[str, str], namespace: str, image: str) -> dict[str, str]:
    services = {}
    objects = [{"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": namespace}}]
    for node in workloads:
        name = names[node.id]
        config = node.config
        cpu_millis = max(1, math.ceil(config.cpu_cores * 1000))
        service = {
            "image": image, "pull_policy": "never", "environment": {"SERVICE_ID": name},
            "ports": ["127.0.0.1::8080"],
            "deploy": {"replicas": config.replicas, "resources": {"limits": {
                "cpus": str(cpu_millis / 1000), "memory": f"{config.memory_mb}M",
            }}},
        }
        if not services:
            service["build"] = {"context": ".", "dockerfile": "Dockerfile"}
        services[name] = service
        labels = {"app.kubernetes.io/name": name, "app.kubernetes.io/part-of": namespace}
        metadata = {"name": name, "namespace": namespace, "labels": labels}
        container = {
            "name": "app", "image": image, "imagePullPolicy": "IfNotPresent",
            "ports": [{"name": "http", "containerPort": 8080}],
            "env": [{"name": "SERVICE_ID", "value": name}],
            "readinessProbe": {"httpGet": {"path": "/health", "port": "http"}, "periodSeconds": 10},
            "resources": {"limits": {"cpu": f"{cpu_millis}m", "memory": f"{config.memory_mb}Mi"}},
            "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
            "volumeMounts": [{"name": "tmp", "mountPath": "/tmp"}],
        }
        objects.extend([
            {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata, "spec": {
                "replicas": config.replicas, "selector": {"matchLabels": labels}, "template": {
                    "metadata": {"labels": labels}, "spec": {
                        "automountServiceAccountToken": False,
                        "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
                        "containers": [container], "volumes": [{"name": "tmp", "emptyDir": {}}],
                    },
                },
            }},
            {"apiVersion": "v1", "kind": "Service", "metadata": metadata, "spec": {
                "type": "ClusterIP", "selector": labels, "ports": [{"name": "http", "port": 8080, "targetPort": "http"}],
            }},
        ])
    return {
        "compose.json": json_file({"name": namespace, "services": services}),
        "k8s/workloads.json": json_file({"apiVersion": "v1", "kind": "List", "items": objects}),
    }


def readme(runtime: Runtime, first: str, namespace: str, image: str) -> str:
    requirement, test, start = COMMANDS[runtime]
    return f"""# Architecture service starter

This bundle includes one shared HTTP service and a manifest for each application workload. Each manifest records its component label, resource configuration, and outbound graph connections. The full design is in `architecture.json`.

## Run locally

Use {requirement} from the extracted bundle root. Install the dependencies and run the included tests.

```sh
{test}
```

Start the default workload, `{first}`.

```sh
{start}
```

Open `http://127.0.0.1:8080/health` for a liveness check or `http://127.0.0.1:8080/service` for the workload manifest. Set the environment variable `SERVICE_ID` to a filename stem from `services/` to select another workload.

## Docker Compose

Compose builds the shared image `{image}`. Each replica receives an available loopback port.

```sh
docker compose -f compose.json config --quiet
docker compose -f compose.json up --build -d
docker compose -f compose.json port {first} 8080
docker compose -f compose.json down
```

## Kubernetes

`k8s/workloads.json` contains namespace `{namespace}`, a Deployment per workload, and internal ClusterIP Services. The configured replicas, CPU limits, and memory limits come from the architecture. Build the Dockerfile and load the image into your cluster, or replace the image references with a registry image accessible to the cluster.

With a configured Kubernetes context, validate the resources using `kubectl apply --dry-run=server -f k8s/workloads.json` after the target namespace exists.

## Integration work

The starter implements health and component metadata endpoints. Supply business logic, gateway routing, authentication, worker processing, and integrations for the graph connections. Databases, caches, queues, clients, and managed infrastructure are recorded as references. Provision these dependencies separately and supply connection settings through your runtime environment.
"""


def generate(request: GenerationRequest) -> dict:
    graph = request.architecture
    runtime = request.runtime
    ordered = sorted(graph.nodes, key=lambda n: n.id)
    workloads = [node for node in ordered if node.type in WORKLOAD_TYPES]
    names = service_ids(workloads)
    project = slug(graph.name, "architecture")
    digest = hashlib.sha256(graph.name.encode()).hexdigest()[:7]
    namespace = f"arch-{project}-{digest}"
    image = f"archforge/{project}-{runtime}:starter"
    files = {"architecture.json": json_file(graph.model_dump(mode="json"))}
    entries = [{"id": n.id, "name": n.label, "type": n.type.value, "service": names[n.id]} for n in workloads]
    refs = [{"id": n.id, "name": n.label, "type": n.type.value} for n in ordered if n.type not in WORKLOAD_TYPES]
    if workloads:
        first = names[workloads[0].id]
        files.update(source_files(runtime, first))
        files.update(infrastructure(workloads, names, namespace, image))
        outgoing = defaultdict(list)
        types = {node.id: node.type.value for node in ordered}
        for edge in sorted(graph.edges, key=lambda e: e.id):
            outgoing[edge.source].append({
                "target": edge.target, "target_type": types[edge.target], "service": names.get(edge.target),
                "connection": edge.config.model_dump(mode="json"),
            })
        for node in workloads:
            name = names[node.id]
            files[f"services/{name}.json"] = json_file({
                "service_id": name, "node_id": node.id, "label": node.label, "type": node.type.value,
                "configuration": node.config.model_dump(mode="json"), "outbound": outgoing[node.id],
            })
        files["README.md"] = readme(runtime, first, namespace, image)
        files[".dockerignore"] = ".git\nnode_modules\n.venv\n__pycache__\n.pytest_cache\nclasses\n*.zip\n"
    else:
        files["README.md"] = (
            "# Architecture references\n\nThe complete design is in `architecture.json`. "
            "Add an application service, API gateway, worker, container, or Kubernetes pod to generate source and infrastructure.\n"
        )
    return {
        "archive_name": f"{project}-{runtime}.zip", "runtime": runtime, "workloads": entries, "references": refs,
        "entrypoint": ENTRYPOINTS[runtime] if workloads else "README.md",
        "files": [{"path": path, "content": files[path]} for path in sorted(files)],
    }


@router.post("/preview")
def preview(request: GenerationRequest):
    return generate(request)


@router.post("/archive")
def archive(request: GenerationRequest):
    bundle = generate(request)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as output:
        for file in bundle["files"]:
            info = zipfile.ZipInfo(file["path"], (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, file["content"].encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return Response(buffer.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{bundle["archive_name"]}"',
    })
