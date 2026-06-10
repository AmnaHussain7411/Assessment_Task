"""ViXa CIAM platform — FastAPI application entry point.

Wires the edge (gateway middleware), the CIAM core, the domain services and the
system routes into one ASGI app, and registers the async workers on the event
backbone at startup. This single service is the MVP realisation of the layered
architecture described in the solution document; component boundaries (edge /
core / domain / events / system-of-record / platform) are preserved as packages
so each can later be extracted into its own microservice.

Run:  uvicorn app.main:app --reload
Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import (
    admin,
    auth,
    onboarding,
    organisation,
    payments,
    products,
    system,
    verification,
)
from app.edge.gateway import RateLimitMiddleware
from app.events.workers import register_workers


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Event backbone — subscribe async workers to their topics (doc §5.5).
    register_workers()
    yield


app = FastAPI(
    title="ViXa Platform — CIAM Onboarding",
    version="1.0",
    description="Identity-first, event-driven CIAM onboarding flow (MVP).",
    lifespan=lifespan,
)

# Edge: per-client / per-endpoint rate limiting (doc §5.2, §12).
app.add_middleware(RateLimitMiddleware)

# Routers, grouped by architectural tier.
app.include_router(system.router)
app.include_router(onboarding.router)
app.include_router(verification.router)
app.include_router(payments.router)
app.include_router(auth.router)
app.include_router(products.router)
app.include_router(organisation.router)
app.include_router(admin.router)
