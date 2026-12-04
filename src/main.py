# app/main.py
from contextlib import asynccontextmanager
from fastapi import FastAPI
from src.config import settings
from src.api.supervisor import router as supervisor_router
from src.api.tourist_help import router as tourist_help_router
from src.api.planner import router as planner_router
from src.api.feedback import router as feedback_router
from src.api.auth import router as auth_router
from src.history.api import router as history_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"Starting up {settings.project_name}...")
    # TODO (Dev 1/3): Initialize synchronous DB connection pools or LangGraph state models here
    
    yield  # Application is now running and accepting requests
    
    # --- Shutdown Logic ---
    print("Shutting down cleanly...")
    # TODO: Close connections and clean up resources

app = FastAPI(
    title=settings.project_name,
    version=settings.version,
    lifespan=lifespan
)

@app.get("/health", tags=["System"])
def health_check():
    """
    TODO: expanded later to ping the database or verify vector store connectivity.
    """
    return {
        "status": "healthy",
        "service": settings.project_name,
        "version": settings.version
    }
app.include_router(history_router)
app.include_router(supervisor_router, prefix="/api/v1")
app.include_router(tourist_help_router, prefix="/api/v1")
app.include_router(planner_router, prefix="/api/v1")
app.include_router(feedback_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")