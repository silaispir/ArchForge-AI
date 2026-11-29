"""Compare one workload against a checked-in snapshot of public US list prices."""

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import Field, model_validator

from .schema import Architecture, Identifier, NodeType, Schema


router = APIRouter(prefix="/api/pricing", tags=["pricing"])
CATALOG = json.loads((Path(__file__).with_name("data") / "cloud-us-2026-11-30.json").read_text(encoding="utf-8"))
NO_VM = {NodeType.CLIENT, NodeType.CDN, NodeType.EXTERNAL_API, NodeType.OBJECT_STORAGE}


class CompareRequest(Schema):
    architecture: Architecture
    hours: float = Field(default=730, ge=0, le=744)
    storage_gib: float = Field(default=0, ge=0, le=51_200)
    egress_gib: float = Field(default=0, ge=0, le=1_024)
    profiles: dict[Identifier, Literal["small", "medium"]] = Field(default_factory=dict, max_length=150)

    @model_validator(mode="after")
    def validate_profile_targets(self):
        supported = {n.id for n in self.architecture.nodes if n.type not in NO_VM}
        if self.profiles.keys() - supported:
            raise ValueError("Select a VM profile only for an existing compute node.")
        return self


def subtotal(rate: float, quantity: Decimal) -> Decimal:
    return (Decimal(str(rate)) * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@router.get("/catalog")
def catalog() -> dict:
    return CATALOG


@router.post("/compare")
def compare(request: CompareRequest) -> dict:
    hours = Decimal(str(request.hours))
    capacity = Decimal(str(request.storage_gib))
    outbound = Decimal(str(request.egress_gib))
    providers = []
    for provider in CATALOG["providers"]:
        skus = {sku["profile"]: sku for sku in provider["skus"]}
        compute = Decimal(0)
        items = []
        for node in request.architecture.nodes:
            if node.type in NO_VM:
                continue
            sku = skus[request.profiles.get(node.id, "small")]
            replicas = node.config.replicas
            line = subtotal(sku["rate"], hours * replicas)
            compute += line
            items.append({"node_id": node.id, "label": node.label, "sku": sku["id"], "quantity": replicas,
                          "metered_hours": float(hours * replicas), "rate": sku["rate"], "subtotal": float(line)})

        storage = subtotal(skus["storage"]["rate"], capacity)
        transfer_sku = skus["transfer"]
        units = outbound * Decimal("1.073741824") if transfer_sku["unit"] == "GB" else outbound
        billed_units = max(Decimal(0), units - transfer_sku["free_quantity"])
        transfer = subtotal(transfer_sku["rate"], billed_units)
        providers.append({
            "id": provider["id"], "name": provider["name"], "region": provider["region"], "items": items,
            "compute": float(compute), "storage": float(storage), "transfer": float(transfer),
            "storage_sku": skus["storage"]["id"], "transfer_sku": transfer_sku["id"],
            "transfer_quantity": float(billed_units), "transfer_unit": transfer_sku["unit"],
            "total": float(compute + storage + transfer),
        })
    return {"version": CATALOG["version"], "retrieved_at": CATALOG["retrieved_at"], "currency": CATALOG["currency"],
            "providers": providers, "assumptions": CATALOG["assumptions"]}
