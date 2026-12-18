"""Plan entitlements, per-feature credit costs and purchasable products.

All figures are TWD. The rationale (estimated AI cost per feature, margins) is in
docs/PRICING.md; keep the two in sync. ``ENTITLEMENTS_FILE`` may override any of
it with a JSON document of the same shape as :func:`default_config` returns.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Feature = Literal[
    "floorplan_extract",
    "autolayout",
    "photo3d",
    "photo_to_3d",
    "video_to_3d",
    "astra_model",
    "hq_render",
    "export_elevation_dxf",
]
FEATURES: tuple[Feature, ...] = (
    "floorplan_extract",
    "autolayout",
    "photo3d",
    "photo_to_3d",
    "video_to_3d",
    "astra_model",
    "hq_render",
    "export_elevation_dxf",
)


class _M(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", serialize_by_alias=True
    )


class PlanEntitlements(_M):
    id: str
    name_zh: str
    price_twd_monthly: Annotated[int, Field(ge=0)]
    monthly_credits: Annotated[int, Field(ge=0)]
    """Granted once per calendar month (UTC), idempotently, on first use in that month."""
    features: list[Feature]
    """Features this plan may use at all (credits are still charged)."""
    cost_overrides: dict[Feature, Annotated[int, Field(ge=0)]] = Field(default_factory=dict)
    """Per-plan credit price overrides, e.g. DXF export included (0) for designers."""
    max_concurrent_jobs: Annotated[int, Field(ge=1)] = 1
    commercial_use: bool = False
    watermark_exports: bool = True
    estate_leads: bool = False
    """Developer plan: listings and lead capture on the separate homebody-estate site."""


class Product(_M):
    id: str
    kind: Literal["credits", "subscription"]
    name_zh: str
    amount_twd: Annotated[int, Field(gt=0)]
    credits: Annotated[int, Field(ge=0)]
    plan: str | None = None
    """Subscription products: plan granted for ``period_days`` (one-off, renewed manually)."""
    period_days: Annotated[int, Field(ge=0)] = 0


class BillingConfig(_M):
    feature_costs: dict[Feature, Annotated[int, Field(ge=0)]]
    plans: dict[str, PlanEntitlements]
    products: dict[str, Product]

    def plan(self, plan_id: str) -> PlanEntitlements:
        return self.plans.get(plan_id) or self.plans["free"]

    def cost(self, plan_id: str, feature: Feature) -> int:
        plan = self.plan(plan_id)
        return plan.cost_overrides.get(feature, self.feature_costs[feature])


ALL: list[Feature] = list(FEATURES)


def default_config() -> BillingConfig:
    return BillingConfig(
        feature_costs={
            "floorplan_extract": 20,
            "autolayout": 15,
            "photo3d": 15,
            "photo_to_3d": 150,
            "video_to_3d": 180,
            "astra_model": 150,
            "hq_render": 25,
            "export_elevation_dxf": 5,
        },
        plans={
            "free": PlanEntitlements(
                id="free",
                name_zh="免費",
                price_twd_monthly=0,
                monthly_credits=20,
                features=ALL,
                max_concurrent_jobs=1,
            ),
            "plus": PlanEntitlements(
                id="plus",
                name_zh="住家 Plus",
                price_twd_monthly=190,
                monthly_credits=300,
                features=ALL,
                max_concurrent_jobs=2,
                watermark_exports=False,
            ),
            "pro": PlanEntitlements(
                id="pro",
                name_zh="設計師 Pro",
                price_twd_monthly=990,
                monthly_credits=1500,
                features=ALL,
                cost_overrides={"export_elevation_dxf": 0},
                max_concurrent_jobs=3,
                commercial_use=True,
                watermark_exports=False,
            ),
            "developer": PlanEntitlements(
                id="developer",
                name_zh="建商／代銷",
                price_twd_monthly=9900,
                monthly_credits=12000,
                features=ALL,
                cost_overrides={"export_elevation_dxf": 0, "floorplan_extract": 10},
                max_concurrent_jobs=5,
                commercial_use=True,
                watermark_exports=False,
                estate_leads=True,
            ),
        },
        products={
            "credits_150": Product(
                id="credits_150", kind="credits", name_zh="150 點", amount_twd=150, credits=150
            ),
            "credits_500": Product(
                id="credits_500", kind="credits", name_zh="500 點", amount_twd=450, credits=500
            ),
            "credits_1500": Product(
                id="credits_1500", kind="credits", name_zh="1,500 點", amount_twd=1200, credits=1500
            ),
            "plus_30d": Product(
                id="plus_30d",
                kind="subscription",
                name_zh="住家 Plus（30 天）",
                amount_twd=190,
                credits=0,
                plan="plus",
                period_days=30,
            ),
            "pro_30d": Product(
                id="pro_30d",
                kind="subscription",
                name_zh="設計師 Pro（30 天）",
                amount_twd=990,
                credits=0,
                plan="pro",
                period_days=30,
            ),
            "developer_30d": Product(
                id="developer_30d",
                kind="subscription",
                name_zh="建商／代銷（30 天）",
                amount_twd=9900,
                credits=0,
                plan="developer",
                period_days=30,
            ),
        },
    )


def load_config(path: Path | None) -> BillingConfig:
    if path is None:
        return default_config()
    cfg = BillingConfig.model_validate(json.loads(path.read_text()))
    if "free" not in cfg.plans:
        raise ValueError("entitlements file must define a 'free' plan")
    for product in cfg.products.values():
        if product.plan is not None and product.plan not in cfg.plans:
            raise ValueError(f"product {product.id} references unknown plan {product.plan}")
    return cfg
