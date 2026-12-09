from fastapi import FastAPI

from api.v1.agreements import router as agreements_router
from api.v1.ask import ask_router, worker_router
from api.v1.customers import router as customers_router
from api.v1.devices import router as devices_router
from api.v1.guides import router as guides_router
from api.v1.health import router as health_router
from api.v1.operational_evidence import router as operational_evidence_router
from api.v1.tickets import router as tickets_router

app = FastAPI(title="Company Brain API")
app.include_router(agreements_router)
app.include_router(ask_router)
app.include_router(customers_router)
app.include_router(devices_router)
app.include_router(guides_router)
app.include_router(health_router)
app.include_router(operational_evidence_router)
app.include_router(tickets_router)
app.include_router(worker_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "Company Brain API"}
