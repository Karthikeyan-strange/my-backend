from fastapi import APIRouter
from app.models import DashboardMetrics
from app.graph_manager import graph_manager

router = APIRouter(prefix="/dashboard", tags=["Dashboard Metrics"])

@router.get("/metrics", response_model=DashboardMetrics)
def get_metrics():
    """Retrieve high-level dashboard metrics, structural metrics, and topology details."""
    return graph_manager.get_dashboard_metrics()
