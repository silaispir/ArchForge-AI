from enum import StrEnum
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class NodeType(StrEnum):
    CLIENT = "client"
    LOAD_BALANCER = "load_balancer"
    API_GATEWAY = "api_gateway"
    REST_API = "rest_api"
    GRAPHQL = "graphql"
    MICROSERVICE = "microservice"
    AUTH = "auth"
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    MONGODB = "mongodb"
    REDIS = "redis"
    KAFKA = "kafka"
    RABBITMQ = "rabbitmq"
    WORKER = "worker"
    OBJECT_STORAGE = "object_storage"
    CDN = "cdn"
    FIREWALL = "firewall"
    KUBERNETES_POD = "kubernetes_pod"
    CONTAINER = "container"
    EXTERNAL_API = "external_api"
    MONITORING = "monitoring"


class NodeConfig(Schema):
    cpu_cores: float = Field(2, gt=0, le=128)
    memory_mb: int = Field(1024, ge=1, le=1_048_576)
    capacity_rps: float = Field(500, gt=0, le=100_000)
    latency_ms: float = Field(8, ge=0, le=60_000)
    replicas: int = Field(1, ge=1, le=32)
    failure_probability: float = Field(0, ge=0, le=1)
    availability: float = Field(1, ge=0, le=1)
    queue_capacity: int = Field(128, ge=0, le=2_000)
    timeout_ms: float = Field(700, gt=0, le=120_000)
    retries: int = Field(0, ge=0, le=5)
    cost_per_hour: float = Field(0.08, ge=0, le=10_000)
    latency_cv: float = Field(0.2, ge=0, le=3)
    request_memory_mb: float = Field(8, gt=0, le=1_048_576)
    connection_pool: int = Field(16, ge=1, le=256)
    cache_hit_rate: float = Field(0, ge=0, le=1)
    balancing: Literal["round_robin", "weighted_round_robin", "least_connections", "random", "consistent_hashing"] = "round_robin"
    autoscale_max_replicas: int = Field(1, ge=1, le=32)
    breaker_threshold: int = Field(0, ge=0, le=1000)
    breaker_recovery_ms: float = Field(500, gt=0, le=120_000)
    authenticated: bool = False
    public: bool = False
    rate_limit_rps: float = Field(0, ge=0, le=100_000)
    region: str = Field("local", min_length=1, max_length=48)


Identifier = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]


class Position(Schema):
    x: float = Field(0, ge=-1_000_000, le=1_000_000)
    y: float = Field(0, ge=-1_000_000, le=1_000_000)


class Node(Schema):
    id: Identifier
    type: NodeType
    label: str = Field(min_length=1, max_length=90)
    position: Position = Field(default_factory=Position)
    config: NodeConfig = Field(default_factory=NodeConfig)


class EdgeConfig(Schema):
    latency_ms: float = Field(2, ge=0, le=60_000)
    weight: float = Field(1, gt=0, le=10_000)
    mode: Literal["dependency", "route", "async", "feedback"] = "dependency"
    tls: bool = True
    label: str = Field("", max_length=40)


class Edge(Schema):
    id: Identifier
    source: Identifier
    target: Identifier
    config: EdgeConfig = Field(default_factory=EdgeConfig)


class Architecture(Schema):
    schema_version: Literal[1] = 1
    name: str = Field("Untitled architecture", min_length=1, max_length=100)
    nodes: list[Node] = Field(default_factory=list, max_length=150)
    edges: list[Edge] = Field(default_factory=list, max_length=600)

    @model_validator(mode="after")
    def validate_references(self):
        node_ids = {node.id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("Node IDs must be unique.")
        if len({edge.id for edge in self.edges}) != len(self.edges):
            raise ValueError("Connection IDs must be unique.")
        for edge in self.edges:
            if edge.source not in node_ids or edge.target not in node_ids:
                raise ValueError(f"Connection {edge.id} refers to a missing node.")
            if edge.source == edge.target and edge.config.mode != "feedback":
                raise ValueError("A self-connection must be marked as feedback.")
            if not isfinite(edge.config.weight):
                raise ValueError("Connection weight must be finite.")
        return self
