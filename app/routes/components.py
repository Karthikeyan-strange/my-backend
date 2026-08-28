from fastapi import APIRouter, HTTPException, status
from typing import List
from app.models import ComponentDetailResponse, GraphNode
from app.graph_manager import graph_manager

router = APIRouter(prefix="/components", tags=["Components"])

@router.get("", response_model=List[GraphNode])
def list_components():
    """List all registered components in the system."""
    graph_viz = graph_manager.get_graph_viz()
    return graph_viz.nodes

@router.get("/{name}", response_model=ComponentDetailResponse)
def get_component_details(name: str):
    """Retrieve detailed info about a specific component including its direct dependencies and dependents."""
    details = graph_manager.get_component(name)
    if not details:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component '{name}' not found in the dependency graph."
        )
    return details
