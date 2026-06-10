"""Products & services home + entitlement-gated product access (doc §6, §11.2,
workflow 13).

The home renders only the tiles the user is entitled to: ViXa Platform is always
active, subscribed products are active, the rest appear as upsell tiles. Opening
a product is enforced by the gateway's entitlement gate.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import settings
from app.edge.gateway import Principal, entitlement_gate, require_principal

router = APIRouter(prefix="/products", tags=["products"])


@router.get("/home")
def products_home(principal: Annotated[Principal, Depends(require_principal)]) -> dict:
    """Welcome to Ost Infinity — catalogue gated by entitlement (workflow 13)."""
    tiles = []
    for product in settings.PRODUCTS:
        entitled = product in principal.entitlements
        tiles.append({
            "product": product,
            "state": "active" if entitled else "upsell",
        })
    return {"welcome": "Welcome to Ost Infinity", "org_id": principal.org_id, "tiles": tiles}


@router.get("/{product}/open")
def open_product(product: str,
                 principal: Annotated[Principal, Depends(require_principal)]) -> dict:
    """Entitlement gate is applied dynamically for the requested product (doc §6)."""
    # Reuse the gate dependency logic explicitly so the product is path-driven.
    entitlement_gate(product)(principal)
    return {"product": product, "opened": True, "org_id": principal.org_id}
