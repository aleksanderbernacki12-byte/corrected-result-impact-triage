from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import analysis, audit, auth, cases, incidents, rules
from app.auth.totp import get_fernet


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_fernet()  # raises without TOTP_ENCRYPTION_KEY, so a misconfigured API never starts
    yield


app = FastAPI(title="Corrected Result Impact Triage", lifespan=lifespan)

app.include_router(auth.router, prefix="/api")
app.include_router(incidents.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")
app.include_router(audit.router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
