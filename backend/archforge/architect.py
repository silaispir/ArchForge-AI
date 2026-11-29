"""Requirements planner with local pattern retrieval and an opt-in model provider."""

import asyncio
import math
import re
from typing import Literal

from pydantic import Field

from .provider import ArchitectProvider, ProviderFailure, configured_provider
from .schema import Architecture, NodeType, Schema
from .templates import list_templates


class Brief(Schema):
    name: str = Field(min_length=1, max_length=100)
    requirements: str = Field(min_length=12, max_length=4000)
    expected_rps: float = Field(default=100, ge=1, le=5000)
    read_share: float = Field(default=0.75, ge=0, le=1)
    availability_target: float = Field(default=0.99, ge=0.5, lt=1)
    monthly_budget: float = Field(default=500, ge=0, le=1_000_000)
    consistency: Literal["standard", "strong", "eventual"] = "standard"
    protected_ingress: bool = True
    use_provider: bool = Field(default=False, strict=True)
    language: Literal["en", "tr"] = "en"


PATTERNS = {
    "commerce": ({"commerce", "checkout", "retail", "inventory", "orders", "sepet", "sipariş", "mağaza", "eticaret"},
                 "Separate catalog reads from checkout writes. Cache catalog reads and put fulfillment on a queue.",
                 "A modular monolith can reduce operations overhead at lower request rates."),
    "banking": ({"bank", "banking", "transaction", "ledger", "payment", "payments", "banka", "ödeme", "işlem"},
                "Write the transaction to a relational ledger after identity verification and risk evaluation.",
                "A single transactional service can simplify consistency if risk checks stay lightweight."),
    "messaging": ({"chat", "realtime", "messaging", "message", "messages", "sohbet", "mesaj", "mesajlaşma"},
                  "Move fan-out to a message stream and keep presence in a fast shared cache.",
                  "Direct writes and polling suit small audiences with relaxed delivery latency."),
    "video-streaming": ({"video", "media", "cdn", "vod", "live", "streaming", "yayın", "görüntü"},
                        "Cache media segments at the edge and serve origin misses from object storage.",
                        "A single origin may be enough for a geographically concentrated audience."),
    "news-api": ({"news", "article", "articles", "headlines", "publisher", "haber", "makale", "içerik"},
                 "Split cacheable headlines from article reads, with a shared content store.",
                 "A single content API can reduce code duplication if both read paths use similar scaling."),
    "ml-inference": ({"ml", "inference", "prediction", "model", "embedding", "tahmin", "çıkarım", "öğrenme"},
                     "Separate request ingress from inference capacity and cache reusable feature data.",
                     "Batch inference can reduce serving overhead when users can tolerate delayed results."),
    "trading": ({"trading", "crypto", "exchange", "market", "marketdata", "orderbook", "borsa", "kripto", "arbitraj"},
                "Decouple market data and order processing through bounded message streams.",
                "A single exchange adapter reduces integration overhead while validating order semantics."),
}


PATTERNS_TR = {
    "commerce": ("Katalog okumalarını sipariş yazımlarından ayırın. Kataloğu önbelleğe alın ve sipariş işleme için kuyruk kullanın.",
                 "Düşük trafikte modüler bir monolit işletim yükünü azaltabilir."),
    "banking": ("Kimlik doğrulama ve risk kontrolünden sonra işlemi ilişkisel kayıt defterine yazın.",
                "Risk kontrolleri hafifse tek bir işlem servisi tutarlılığı sağlamayı kolaylaştırabilir."),
    "messaging": ("Mesaj dağıtımını olay akışına taşıyın ve çevrimiçi durumunu paylaşılan önbellekte tutun.",
                  "Küçük gruplar ve esnek gecikme hedefleri için doğrudan yazma ve periyodik sorgulama yeterli olabilir."),
    "video-streaming": ("Medya parçalarını uçta önbelleğe alın ve eksik parçaları nesne deposundan getirin.",
                        "İzleyiciler tek bölgede yoğunlaşıyorsa tek bir kaynak yeterli olabilir."),
    "news-api": ("Önbelleğe alınan manşetlerle makale okumalarını ayırın ve ortak içerik deposu kullanın.",
                 "Her iki okuma yolu benzer ölçekleniyorsa ortak bir içerik API'si kod tekrarını azaltabilir."),
    "ml-inference": ("İstek girişini çıkarım kapasitesinden ayırın ve yeniden kullanılabilir özellikleri önbelleğe alın.",
                     "Gecikme kabul edilebiliyorsa toplu çıkarım servis maliyetini azaltabilir."),
    "trading": ("Piyasa verilerini ve emir işlemeyi sınırlı kapasiteli mesaj akışlarıyla birbirinden ayırın.",
                "Emir davranışını doğrularken tek bir borsa bağdaştırıcısı işletim yükünü azaltabilir."),
}


def plan_architecture(brief: Brief, provider: ArchitectProvider | None = None) -> dict:
    words = set(re.findall(r"[^\W_]+", (brief.name + " " + brief.requirements).casefold()))
    ranked = sorted(PATTERNS, key=lambda key: len(words & PATTERNS[key][0]), reverse=True)
    template_id = ranked[0]
    template = next(item for item in list_templates() if item["id"] == template_id)
    graph = template["architecture"].model_copy(deep=True, update={"name": brief.name.strip() or template["name"]})
    matched = sorted(words & PATTERNS[template_id][0])
    retrieved = [key for key in ranked if words & PATTERNS[key][0]][:3] or [template_id]
    turkish = brief.language == "tr"
    decisions = {key: PATTERNS_TR[key] if turkish else PATTERNS[key][1:] for key in retrieved}
    workload = {"duration_s": 20, "arrival_rps": brief.expected_rps, "arrival_pattern": "poisson", "seed": 42}
    common = {"matched_terms": matched, "retrieved_patterns": retrieved, "workload": workload}
    fallback_reason = None
    if brief.use_provider:
        try:
            provider = provider or configured_provider()
            patterns = [{"id": key, "decision": decisions[key][0], "alternative": decisions[key][1]} for key in retrieved]
            proposal = asyncio.run(provider.propose(brief.model_dump(exclude={"use_provider"}), patterns))
            proposal.architecture.name = graph.name
            return {
                **common, "method": "llm", "model": provider.model, "fallback_reason": None,
                "template": template["name"], "architecture": proposal.architecture,
                "decisions": proposal.decisions, "risks": proposal.risks, "assumptions": proposal.assumptions,
                "alternative": proposal.alternative,
            }
        except ProviderFailure as exc:
            fallback_reason = str(exc)
    data_nodes = []
    for node in graph.nodes:
        config = node.config
        if node.type == NodeType.CLIENT:
            config.capacity_rps = max(config.capacity_rps, brief.expected_rps * 1.4)
            continue
        if config.public and brief.protected_ingress:
            config.authenticated = True
            config.rate_limit_rps = max(config.rate_limit_rps, brief.expected_rps * 1.8)
        if node.type in {NodeType.API_GATEWAY, NodeType.LOAD_BALANCER, NodeType.REST_API, NodeType.MICROSERVICE, NodeType.AUTH}:
            replicas = min(12, math.ceil(brief.expected_rps / (0.7 * config.capacity_rps)))
            config.replicas = max(config.replicas, replicas, 2 if brief.availability_target >= 0.999 else 1)
            config.autoscale_max_replicas = max(config.replicas, config.autoscale_max_replicas)
        if node.type in {NodeType.POSTGRESQL, NodeType.MYSQL, NodeType.MONGODB}:
            data_nodes.append(node.label)

    if template_id == "commerce":
        for edge in graph.edges:
            if edge.source == "gateway" and edge.config.mode == "route":
                edge.config.weight = max(0.01, brief.read_share if edge.target == "catalog" else 1 - brief.read_share)
        if brief.consistency == "strong":
            for node in graph.nodes:
                if node.type == NodeType.REDIS:
                    node.config.cache_hit_rate = 0

    graph = Architecture.model_validate(graph.model_dump())
    monthly = round(sum(node.config.cost_per_hour * node.config.replicas for node in graph.nodes if node.type != NodeType.CLIENT) * 730, 2)
    assumptions = [
        f"Peak input is {brief.expected_rps:g} req/s. Replica sizing uses 70% of configured throughput per replica as a starting target.",
        f"Target availability is {brief.availability_target:.3%}. Validate it with seeded runs and failure experiments.",
        f"Monthly cost uses configured replica rates × 730 hours ({monthly:,.2f} USD).",
    ]
    risks = ["Service capacity and latency start from template assumptions. Replace them with benchmarks before relying on the results."]
    if not matched:
        risks.append("The brief matched no pattern terms. Review the default commerce topology before creating a project.")
    if data_nodes:
        risks.append("Verify saturation and failover behavior for " + ", ".join(data_nodes) + ".")
    if brief.monthly_budget and monthly > brief.monthly_budget:
        risks.append(f"Configured replica estimate exceeds the {brief.monthly_budget:,.2f} USD monthly budget.")
    if brief.consistency == "strong":
        risks.append("Scope strong consistency to the transaction path. Check stale reads, asynchronous consumers, and retries explicitly.")
    dependency_decision = (
        "Represent asynchronous work with explicit queue and worker links."
        if any(edge.config.mode == "async" for edge in graph.edges)
        else "Use explicit synchronous dependencies between request-path services."
    )
    if turkish:
        assumptions = [
            f"Tepe trafik {brief.expected_rps:g} istek/sn. İlk boyutlandırma her kopyanın kapasitesinin %70'ini hedefler.",
            f"Erişilebilirlik hedefi %{brief.availability_target * 100:.3f}. Sabit tohumlu yük ve arıza deneyleriyle doğrulayın.",
            f"Aylık maliyet, yapılandırılmış kopya ücretleri üzerinden 730 saat için {monthly:,.2f} USD.",
        ]
        risks = ["Servis kapasitesi ve gecikme şablon varsayımlarına dayanır. Bunları yük testi ölçümleriyle güncelleyin."]
        if not matched:
            risks.append("Gereksinimler bilinen bir kalıpla eşleşmedi. Varsayılan ticaret topolojisini gözden geçirin.")
        if data_nodes:
            risks.append("Doygunluk ve yük devri davranışını doğrulayın: " + ", ".join(data_nodes) + ".")
        if brief.monthly_budget and monthly > brief.monthly_budget:
            risks.append(f"Tahmini aylık maliyet {brief.monthly_budget:,.2f} USD bütçeyi aşıyor.")
        if brief.consistency == "strong":
            risks.append("İşlem yolunda güçlü tutarlılığı, eski veri okumalarını, asenkron tüketicileri ve yeniden denemeleri kontrol edin.")
        dependency_decision = ("Asenkron işleri kuyruk ve işçi bağlantılarıyla gösterin."
                               if any(edge.config.mode == "async" for edge in graph.edges)
                               else "İstek yolundaki servisler arasında açık senkron bağımlılıklar kullanın.")
    return {
        **common,
        "method": "rules-based",
        "model": None,
        "fallback_reason": fallback_reason,
        "template": template["name"],
        "architecture": graph,
        "decisions": [decisions[template_id][0], dependency_decision],
        "alternative": decisions[template_id][1],
        "assumptions": assumptions,
        "risks": risks,
    }
