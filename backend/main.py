import logging
import os
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logger = logging.getLogger(__name__)

app = FastAPI(title="Localization App API")

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with specific frontend origin
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup event to initialize data
@app.on_event("startup")
async def startup_event():
    from backend.services.user_service import UserService
    from backend.storage.turso_store import TursoStore

    store = TursoStore()
    user_service = UserService(store=store)
    user_service.initialize_users()
    logger.info("Backend initialized successfully")

@app.get("/")
async def root():
    return {"message": "Localization API is running"}

# Include routers
from backend.routers import process, projects, sync, users

app.include_router(users.router, prefix="/api", tags=["users"])
app.include_router(projects.router, prefix="/api", tags=["projects"])
app.include_router(process.router, prefix="/api", tags=["process"])
app.include_router(sync.router, prefix="/api", tags=["sync"])
