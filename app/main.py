from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import logging

from app.config import settings
from app.graph_manager import graph_manager
from app.routes import graph, components, analysis, metrics, upload, history

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("api-dependency-visualizer")

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Backend API for Dependency Visualization, Blast Radius Analysis, and Failure Simulation.",
    version="1.0.0"
)

# Enable CORS for front-end integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust in production environments
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(graph.router, prefix=settings.API_V1_STR)
app.include_router(components.router, prefix=settings.API_V1_STR)
app.include_router(analysis.router, prefix=settings.API_V1_STR)
app.include_router(metrics.router, prefix=settings.API_V1_STR)
app.include_router(upload.router, prefix=settings.API_V1_STR)
app.include_router(history.router, prefix=settings.API_V1_STR)

@app.on_event("startup")
def startup_event():
    """Initial graph loading on application boot."""
    logger.info("Initializing GraphManager settings and creating data directories...")
    settings.create_directories()
    
    logger.info(f"Loading dependency configurations from {settings.DATA_DIR}...")
    loaded, errors = graph_manager.load_from_directory(settings.DATA_DIR)
    
    logger.info(f"Startup complete: Loaded {loaded} components.")
    if errors:
        logger.warning(f"Validation warnings/errors encountered during startup: {errors}")

@app.get("/")
def read_root():
    """Welcome and health-check endpoint."""
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "docs_url": "/docs",
        "redoc_url": "/redoc"
    }
