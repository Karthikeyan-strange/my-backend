from fastapi import APIRouter
from app.models import GraphData
from app.graph_manager import graph_manager

router = APIRouter(prefix="/graph", tags=["Graph Visualizer"])

@router.get("", response_model=GraphData)
def get_graph():
    """Retrieve the full dependency graph representation (nodes and edges)."""
    return graph_manager.get_graph_viz()
