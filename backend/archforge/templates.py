from .schema import Architecture, NodeType


def _node(id: str, kind: NodeType, label: str, column: int, row: float, **config) -> dict:
    return {
        "id": id,
        "type": kind,
        "label": label,
        "position": {"x": column * 245, "y": row * 140},
        "config": config,
    }


def _edge(source: str, target: str, mode: str = "dependency", **config) -> dict:
    return {
        "id": f"{source}-{target}",
        "source": source,
        "target": target,
        "config": {"mode": mode, **config},
    }


def _template(id: str, name: str, description: str, arrival_rps: float, nodes: list, edges: list) -> dict:
    return {
        "id": id,
        "name": name,
        "description": description,
        "workload": {"duration_s": 20, "arrival_rps": arrival_rps, "arrival_pattern": "poisson", "seed": 42},
        "architecture": Architecture.model_validate({"name": name, "nodes": nodes, "edges": edges}),
    }


def list_templates() -> list[dict]:
    n = NodeType
    return [
        _template(
            "commerce", "Commerce Platform",
            "Route storefront traffic between a cached catalog and a checkout service with an order database and a fulfillment queue.",
            175,
            [
                _node("clients", n.CLIENT, "Storefront Clients", 0, 1, capacity_rps=1500, latency_ms=0),
                _node("gateway", n.API_GATEWAY, "API Gateway", 1, 1, capacity_rps=900, latency_ms=3, public=True, authenticated=True, rate_limit_rps=700, balancing="weighted_round_robin"),
                _node("catalog", n.MICROSERVICE, "Catalog Service", 2, 0.5, capacity_rps=400, latency_ms=8, replicas=2, autoscale_max_replicas=4),
                _node("orders", n.MICROSERVICE, "Order Service", 2, 1.5, capacity_rps=250, latency_ms=13, authenticated=True),
                _node("redis", n.REDIS, "Redis Cache", 3, 0, capacity_rps=1500, latency_ms=2, cache_hit_rate=0.88, cost_per_hour=0.05),
                _node("postgres", n.POSTGRESQL, "PostgreSQL", 3, 1, capacity_rps=52, latency_ms=28, timeout_ms=500, queue_capacity=36, connection_pool=8, cost_per_hour=0.24),
                _node("queue", n.RABBITMQ, "Order Queue", 3, 2, capacity_rps=450, latency_ms=3, queue_capacity=160),
                _node("worker", n.WORKER, "Fulfillment Worker", 4, 2, capacity_rps=100, latency_ms=16, replicas=2, autoscale_max_replicas=4),
            ],
            [
                _edge("clients", "gateway"),
                _edge("gateway", "catalog", "route", weight=3), _edge("gateway", "orders", "route", weight=2),
                _edge("catalog", "redis"), _edge("redis", "postgres", label="Cache misses"),
                _edge("orders", "postgres"), _edge("orders", "queue", "async"), _edge("queue", "worker", "async"),
            ],
        ),
        _template(
            "banking", "Banking Transactions",
            "Model transaction authorization, a risk check, and a durable ledger with asynchronous audit processing.",
            75,
            [
                _node("clients", n.CLIENT, "Banking Clients", 0, 1, latency_ms=0),
                _node("gateway", n.API_GATEWAY, "Payments Gateway", 1, 1, public=True, authenticated=True, rate_limit_rps=200),
                _node("auth", n.AUTH, "Identity Service", 2, 0, latency_ms=6, authenticated=True),
                _node("transactions", n.MICROSERVICE, "Transaction Service", 2, 1, latency_ms=12, authenticated=True, timeout_ms=350),
                _node("risk", n.MICROSERVICE, "Risk Scoring", 3, 0, capacity_rps=150, latency_ms=24),
                _node("ledger", n.POSTGRESQL, "Ledger", 3, 1, capacity_rps=110, latency_ms=18, connection_pool=12, cost_per_hour=0.35),
                _node("audit", n.KAFKA, "Audit Stream", 3, 2, latency_ms=3),
                _node("worker", n.WORKER, "Audit Worker", 4, 2, latency_ms=10),
            ],
            [
                _edge("clients", "gateway"), _edge("gateway", "auth"), _edge("gateway", "transactions"),
                _edge("transactions", "risk"), _edge("transactions", "ledger"),
                _edge("transactions", "audit", "async"), _edge("audit", "worker", "async"),
            ],
        ),
        _template(
            "messaging", "Realtime Messaging",
            "Send chat events through a realtime API, with Redis for presence and a stream for background fan-out.",
            260,
            [
                _node("clients", n.CLIENT, "Chat Clients", 0, 1, capacity_rps=1200, latency_ms=0),
                _node("edge", n.LOAD_BALANCER, "Edge Balancer", 1, 1, public=True, capacity_rps=1500, latency_ms=2, balancing="least_connections"),
                _node("realtime", n.MICROSERVICE, "Realtime API", 2, 1, replicas=3, autoscale_max_replicas=6, capacity_rps=180, authenticated=True),
                _node("presence", n.REDIS, "Presence Cache", 3, 0, latency_ms=2, capacity_rps=2000),
                _node("stream", n.KAFKA, "Message Stream", 3, 1, capacity_rps=550, latency_ms=4),
                _node("fanout", n.WORKER, "Fan-out Worker", 4, 1, replicas=2, autoscale_max_replicas=6, capacity_rps=145, latency_ms=18),
                _node("history", n.MONGODB, "Message History", 5, 1, capacity_rps=350, latency_ms=9),
            ],
            [
                _edge("clients", "edge"), _edge("edge", "realtime"), _edge("realtime", "presence"),
                _edge("realtime", "stream", "async"), _edge("stream", "fanout", "async"), _edge("fanout", "history"),
            ],
        ),
        _template(
            "video-streaming", "Video Streaming",
            "Compare CDN cache hits with requests that reach the media origin and object storage.",
            550,
            [
                _node("viewers", n.CLIENT, "Video Players", 0, 1, capacity_rps=1600, latency_ms=0),
                _node("cdn", n.CDN, "CDN Edge", 1, 1, public=True, cpu_cores=8, capacity_rps=3000, latency_ms=6, cache_hit_rate=0.92, cost_per_hour=0.32),
                _node("origin", n.MICROSERVICE, "Media Origin", 2, 1, capacity_rps=130, latency_ms=16, authenticated=True),
                _node("storage", n.OBJECT_STORAGE, "Segment Storage", 3, 1, capacity_rps=180, latency_ms=35, cost_per_hour=0.18),
            ],
            [_edge("viewers", "cdn"), _edge("cdn", "origin", label="Cache misses"), _edge("origin", "storage")],
        ),
        _template(
            "news-api", "News API",
            "Serve headline requests from a cache and route full article reads through a content database.",
            320,
            [
                _node("readers", n.CLIENT, "News Readers", 0, 1, capacity_rps=1200, latency_ms=0),
                _node("edge", n.API_GATEWAY, "Public API Gateway", 1, 1, public=True, capacity_rps=1200, latency_ms=3, rate_limit_rps=900, balancing="weighted_round_robin"),
                _node("headlines", n.REST_API, "Headlines API", 2, 0.5, capacity_rps=420, latency_ms=6),
                _node("articles", n.REST_API, "Articles API", 2, 1.5, capacity_rps=280, latency_ms=12),
                _node("cache", n.REDIS, "Headline Cache", 3, 0.5, capacity_rps=2000, latency_ms=2, cache_hit_rate=0.94),
                _node("content", n.POSTGRESQL, "Content Database", 4, 1, capacity_rps=170, latency_ms=15),
            ],
            [
                _edge("readers", "edge"), _edge("edge", "headlines", "route", weight=4), _edge("edge", "articles", "route"),
                _edge("headlines", "cache"), _edge("cache", "content", label="Cache misses"), _edge("articles", "content"),
            ],
        ),
        _template(
            "ml-inference", "ML Inference",
            "Exercise a model-serving endpoint with a feature cache, finite inference capacity, and model-specific operating costs.",
            90,
            [
                _node("clients", n.CLIENT, "Inference Clients", 0, 1, latency_ms=0),
                _node("gateway", n.API_GATEWAY, "Inference Gateway", 1, 1, public=True, authenticated=True, rate_limit_rps=250),
                _node("features", n.REDIS, "Feature Cache", 2, 0, capacity_rps=800, latency_ms=3),
                _node("model", n.KUBERNETES_POD, "Model Server", 2, 1, cpu_cores=8, memory_mb=8192, capacity_rps=42, latency_ms=65, replicas=2, autoscale_max_replicas=6, cost_per_hour=1.2),
                _node("logs", n.KAFKA, "Prediction Events", 3, 1, capacity_rps=500, latency_ms=3),
                _node("worker", n.WORKER, "Metrics Worker", 4, 1, capacity_rps=300, latency_ms=8),
            ],
            [
                _edge("clients", "gateway"), _edge("gateway", "features"), _edge("gateway", "model"),
                _edge("model", "logs", "async"), _edge("logs", "worker", "async"),
            ],
        ),
        _template(
            "trading", "Trading Platform",
            "Model the latency budget for submitting orders through risk checks and matching, with a separate event stream.",
            420,
            [
                _node("clients", n.CLIENT, "Trading Clients", 0, 1, capacity_rps=1600, latency_ms=0),
                _node("gateway", n.API_GATEWAY, "Order Gateway", 1, 1, authenticated=True, public=True, capacity_rps=900, latency_ms=1, timeout_ms=100),
                _node("risk", n.MICROSERVICE, "Pretrade Risk", 2, 0, authenticated=True, capacity_rps=750, latency_ms=2, timeout_ms=50),
                _node("matching", n.MICROSERVICE, "Matching Engine", 2, 1, capacity_rps=480, latency_ms=3, timeout_ms=50, queue_capacity=30),
                _node("ledger", n.POSTGRESQL, "Trade Ledger", 3, 0.5, capacity_rps=600, latency_ms=5),
                _node("market", n.KAFKA, "Market Data", 3, 1.5, capacity_rps=850, latency_ms=2),
                _node("publisher", n.WORKER, "Feed Publisher", 4, 1.5, capacity_rps=750, latency_ms=2),
            ],
            [
                _edge("clients", "gateway", latency_ms=1), _edge("gateway", "risk", latency_ms=1),
                _edge("gateway", "matching", latency_ms=1), _edge("matching", "ledger", latency_ms=1),
                _edge("matching", "market", "async", latency_ms=1), _edge("market", "publisher", "async", latency_ms=1),
            ],
        ),
    ]
