"""StackMedic FastAPI entrypoint with auto table creation and sample incident seeding."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes import router
from backend.app.db.session import Base, SessionLocal, engine
from backend.app.service import seed_sample_incidents


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_sample_incidents(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="StackMedic API",
    description="Explainable AI and Uncertainty-Aware Root Cause Analysis for Small Self-Hosted Applications",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
