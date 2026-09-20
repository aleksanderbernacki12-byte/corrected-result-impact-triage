from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import analysis, cases, incidents, rules
from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import Base, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Corrected Result Impact Triage", lifespan=lifespan)

app.include_router(incidents.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
