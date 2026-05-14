"""
OmniMind — Stripe Billing Integration (Phase 3)

Subscription tiers:
  - Free (Hobby):   100 memories, 10 queries/day, no encryption
  - Pro ($19/mo):   10,000 memories, unlimited queries, AES-256-GCM encryption
  - Team ($99/mo):  100,000 memories, shared spaces, team management
  - Enterprise:     Custom, on-prem, SLA

Activation: Set STRIPE_SECRET_KEY + STRIPE_WEBHOOK_SECRET env vars.
"""

import os
from typing import Optional
from dataclasses import dataclass
from enum import Enum

# ─── Configuration ───

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_ENABLED = bool(STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET)

# ─── Tiers ───


class Tier(str, Enum):
    HOBBY = "hobby"
    PRO = "pro"
    TEAM = "team"
    ENTERPRISE = "enterprise"


@dataclass
class TierConfig:
    name: str
    price_id: str
    monthly_usd: int
    max_memories: int
    max_queries_per_day: int
    encryption_enabled: bool
    team_spaces: bool
    api_rate_limit: int  # requests per minute


TIER_CONFIGS: dict[Tier, TierConfig] = {
    Tier.HOBBY: TierConfig(
        name="Hobby",
        price_id=os.environ.get("STRIPE_PRICE_HOBBY", "price_hobby_dev"),
        monthly_usd=0,
        max_memories=100,
        max_queries_per_day=10,
        encryption_enabled=False,
        team_spaces=False,
        api_rate_limit=10,
    ),
    Tier.PRO: TierConfig(
        name="Pro",
        price_id=os.environ.get("STRIPE_PRICE_PRO", "price_pro_dev"),
        monthly_usd=19,
        max_memories=10_000,
        max_queries_per_day=10_000,
        encryption_enabled=True,
        team_spaces=False,
        api_rate_limit=60,
    ),
    Tier.TEAM: TierConfig(
        name="Team",
        price_id=os.environ.get("STRIPE_PRICE_TEAM", "price_team_dev"),
        monthly_usd=99,
        max_memories=100_000,
        max_queries_per_day=100_000,
        encryption_enabled=True,
        team_spaces=True,
        api_rate_limit=300,
    ),
    Tier.ENTERPRISE: TierConfig(
        name="Enterprise",
        price_id="custom",
        monthly_usd=0,  # custom pricing
        max_memories=1_000_000,
        max_queries_per_day=1_000_000,
        encryption_enabled=True,
        team_spaces=True,
        api_rate_limit=1000,
    ),
}


# ─── Stripe API (lazy import) ───

_stripe = None


def _get_stripe():
    global _stripe
    if _stripe is None and STRIPE_ENABLED:
        import stripe
        stripe.api_key = STRIPE_SECRET_KEY
        _stripe = stripe
    return _stripe


# ─── Functions ───


def get_tier(user_id: str) -> Tier:
    """Get a user's current tier.

    Phase 3: queries a subscriptions DB table.
    Phase 3 MVP: returns HOBBY for everyone (Stripe not connected yet).
    """
    if not STRIPE_ENABLED:
        return Tier.HOBBY

    # TODO: query subscription status from DB
    return Tier.HOBBY


def get_tier_config(user_id: str) -> TierConfig:
    """Get full tier configuration for a user."""
    tier = get_tier(user_id)
    return TIER_CONFIGS[tier]


def check_quota(user_id: str, memory_count: int, query_count: int) -> tuple[bool, str]:
    """Check if user has quota remaining for a request.

    Returns (allowed: bool, reason: str).
    """
    cfg = get_tier_config(user_id)

    if memory_count >= cfg.max_memories:
        return False, f"Memory limit ({cfg.max_memories}) exceeded. Upgrade to {next_tier_name(cfg)}."

    if query_count >= cfg.max_queries_per_day:
        return False, f"Daily query limit ({cfg.max_queries_per_day}) exceeded. Upgrade to {next_tier_name(cfg)}."

    return True, "ok"


def next_tier_name(cfg: TierConfig) -> str:
    """Get the name of the next tier above the current one."""
    tiers = list(Tier)
    for i, t in enumerate(tiers):
        if TIER_CONFIGS[t] == cfg and i < len(tiers) - 1:
            return TIER_CONFIGS[tiers[i + 1]].name
    return "Enterprise"


# ─── Checkout URL (for frontend links) ───


def create_checkout_session(user_id: str, tier: Tier, success_url: str, cancel_url: str) -> Optional[str]:
    """Create a Stripe Checkout Session for the given tier.

    Returns checkout URL, or None if Stripe not configured.
    """
    stripe = _get_stripe()
    if not stripe:
        return None

    cfg = TIER_CONFIGS[tier]
    if cfg.monthly_usd == 0:
        return None  # Free tier

    session = stripe.checkout.Session.create(
        customer_email=None,  # TODO: link to Supabase user email
        metadata={"user_id": user_id, "tier": tier.value},
        line_items=[{"price": cfg.price_id, "quantity": 1}],
        mode="subscription",
        success_url=success_url,
        cancel_url=cancel_url,
    )
    return session.url


def handle_webhook(payload: bytes, sig_header: str) -> Optional[str]:
    """Handle a Stripe webhook event.

    Returns event type if handled, None if unhandled.
    """
    stripe = _get_stripe()
    if not stripe:
        return None

    event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_WEBHOOK_SECRET)

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        user_id = session["metadata"]["user_id"]
        tier = session["metadata"]["tier"]
        # TODO: activate subscription in DB
        return "checkout.session.completed"

    elif event["type"] == "customer.subscription.deleted":
        # TODO: downgrade to hobby
        return "customer.subscription.deleted"

    elif event["type"] == "invoice.payment_failed":
        # TODO: warn user, schedule downgrade
        return "invoice.payment_failed"

    return None


# ─── FastAPI Routes ───


def register_routes(app):
    """Register Stripe-related endpoints on a FastAPI app.

    Usage:
        from billing import register_routes
        register_routes(app)
    """
    from fastapi import APIRouter, HTTPException
    from fastapi.requests import Request

    router = APIRouter(prefix="/billing", tags=["billing"])

    @router.get("/tier")
    async def get_user_tier(user_id: str = "anonymous"):
        cfg = get_tier_config(user_id)
        return {
            "tier": get_tier(user_id).value,
            "name": cfg.name,
            "limits": {
                "max_memories": cfg.max_memories,
                "max_queries_per_day": cfg.max_queries_per_day,
                "encryption": cfg.encryption_enabled,
                "team_spaces": cfg.team_spaces,
            },
            "stripe_connected": STRIPE_ENABLED,
        }

    @router.post("/create-checkout")
    async def create_checkout(
        tier: str = "pro",
        user_id: str = "anonymous",
        success_url: str = "https://omnimind.ai/billing/success",
        cancel_url: str = "https://omnimind.ai/billing/cancel",
    ):
        if tier not in [t.value for t in Tier]:
            raise HTTPException(status_code=400, detail=f"Invalid tier: {tier}")

        url = create_checkout_session(user_id, Tier(tier), success_url, cancel_url)
        if not url:
            raise HTTPException(status_code=503, detail="Stripe not configured")
        return {"checkout_url": url}

    @router.post("/webhook")
    async def stripe_webhook(request: Request):
        payload = await request.body()
        sig_header = request.headers.get("stripe-signature", "")

        result = handle_webhook(payload, sig_header)
        if result is None:
            return {"status": "ignored"}
        return {"status": "handled", "event": result}

    app.include_router(router)
