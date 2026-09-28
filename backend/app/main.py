from fastapi import FastAPI

from app.api import analysis, cases, incidents, rules

app = FastAPI(title="Corrected Result Impact Triage")

app.include_router(incidents.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
