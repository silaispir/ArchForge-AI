from collections import deque

import networkx as nx

from .schema import Architecture, NodeType


def analyze(architecture: Architecture) -> dict:
    nodes = {node.id: node for node in architecture.nodes}
    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    for edge in architecture.edges:
        if edge.config.mode != "feedback":
            prior = graph.get_edge_data(edge.source, edge.target, {}).get("latency_ms", 0)
            graph.add_edge(edge.source, edge.target, latency_ms=max(prior, edge.config.latency_ms))

    entries = [node.id for node in nodes.values() if node.type == NodeType.CLIENT]
    if not entries:
        entries = [node_id for node_id in graph if graph.in_degree(node_id) == 0]
    reachable = set()
    frontier = deque(entries)
    while frontier:
        node_id = frontier.popleft()
        if node_id not in reachable:
            reachable.add(node_id)
            frontier.extend(graph.successors(node_id))

    components = sorted(sorted(component) for component in nx.strongly_connected_components(graph) if len(component) > 1)
    order = list(nx.topological_sort(graph)) if not components else []
    request_path = nx.DiGraph()
    request_path.add_nodes_from(graph)
    for edge in architecture.edges:
        if edge.config.mode in {"dependency", "route"}:
            prior = request_path.get_edge_data(edge.source, edge.target, {}).get("latency_ms", 0)
            request_path.add_edge(edge.source, edge.target, latency_ms=max(prior, edge.config.latency_ms))
    path: list[str] = []
    path_latency = None
    if order and entries:
        distances = {entry: nodes[entry].config.latency_ms for entry in entries}
        previous = {}
        for source in order:
            if source not in distances:
                continue
            for target, edge in request_path[source].items():
                candidate = distances[source] + edge["latency_ms"] + nodes[target].config.latency_ms
                if candidate > distances.get(target, -1):
                    distances[target] = candidate
                    previous[target] = source
        cursor = max(distances, key=distances.__getitem__)
        path_latency = round(distances[cursor], 3)
        path = [cursor]
        while cursor in previous:
            cursor = previous[cursor]
            path.append(cursor)
        path.reverse()

    root = object()
    rooted = graph.copy()
    rooted.add_node(root)
    rooted.add_edges_from((root, entry) for entry in entries)
    dominators = nx.immediate_dominators(rooted, root)
    dependent_count = {node_id: 0 for node_id in reachable}
    for candidate in reachable:
        parent = dominators[candidate]
        while parent is not root:
            dependent_count[parent] += 1
            parent = dominators[parent]

    findings = []
    configuration_findings = []
    def add(collection, code, severity, node_ids, detail):
        collection.append(dict(code=code, severity=severity, nodes=node_ids, detail=detail))

    for component in components:
        add(findings, "dependency_cycle", "critical", component, "Dependencies form a cycle. Mark intentional feedback separately.")
    data_types = {NodeType.POSTGRESQL, NodeType.MYSQL, NodeType.MONGODB, NodeType.REDIS, NodeType.OBJECT_STORAGE}
    for node in nodes.values():
        config = node.config
        if node.id not in reachable:
            add(findings, "unreachable", "warning", [node.id], f"{node.label} is unreachable from an entry point.")
        downstream = dependent_count.get(node.id, 0)
        if node.type != NodeType.CLIENT and config.replicas == 1 and downstream:
            add(findings, "single_point_of_failure", "warning", [node.id], f"{node.label} is the only path from ingress to {downstream} downstream component(s).")
        if graph.out_degree(node.id) >= 5:
            add(findings, "high_fanout", "info", [node.id], f"{node.label} has {graph.out_degree(node.id)} direct dependencies.")
        if config.public and node.type in data_types:
            add(configuration_findings, "public_storage", "critical", [node.id], f"Move {node.label} behind a private network boundary.")
        if config.public and node.type != NodeType.CLIENT:
            if not config.authenticated:
                add(configuration_findings, "missing_auth", "warning", [node.id], f"Define an authentication boundary for {node.label}.")
            if not config.rate_limit_rps:
                add(configuration_findings, "missing_rate_limit", "warning", [node.id], f"Configure a rate limit for {node.label}.")
        if node.type == NodeType.AUTH and config.replicas == 1:
            add(configuration_findings, "auth_redundancy", "warning", [node.id], f"Give {node.label} more than one replica.")
    for edge in architecture.edges:
        if nodes[edge.target].type == NodeType.CLIENT and edge.config.mode != "feedback":
            add(findings, "client_dependency", "warning", [edge.source, edge.target],
                f"{nodes[edge.target].label} is a client. Check the direction of the connection from {nodes[edge.source].label}.")
        if not edge.config.tls:
            add(configuration_findings, "unencrypted_link", "warning", [edge.source, edge.target],
                f"Enable transport encryption between {nodes[edge.source].label} and {nodes[edge.target].label}.")

    services = [node for node in nodes.values() if node.type != NodeType.CLIENT]
    return {
        "entries": entries,
        "topological_order": order,
        "cycles": components,
        "unreachable": sorted(set(nodes) - reachable),
        "critical_path": path,
        "critical_path_latency_ms": path_latency,
        "dependency_impact": [
            {"node_id": node_id, "unreachable_if_removed": count, "downstream": len(nx.descendants(graph, node_id))}
            for node_id, count in sorted(dependent_count.items())
        ],
        "findings": findings,
        "security": configuration_findings,
        "estimated_hourly_cost": round(sum(node.config.cost_per_hour * node.config.replicas for node in services), 6),
        "configured_capacity_rps": {
            node.id: node.config.capacity_rps * node.config.replicas for node in services
        },
    }
