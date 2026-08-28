from fastapi import APIRouter, HTTPException, Query, status
from app.models import (
    LineageResponse, ChangeImpactRequest, ChangeImpactResponse,
    FailureSimulationRequest, FailureSimulationResponse
)
from app.graph_manager import graph_manager

router = APIRouter(tags=["Impact Analysis & Traversals"])

@router.get("/components/{name}/lineage", response_model=LineageResponse)
def get_lineage(
    name: str,
    direction: str = Query("both", pattern="^(upstream|downstream|both)$", description="Lineage direction to trace"),
    depth: int = Query(10, ge=1, le=50, description="Max depth of dependency traversal")
):
    """Retrieve the transitive lineage (upstream dependencies or downstream dependents) of a component."""
    lineage = graph_manager.get_lineage(name, direction=direction, max_depth=depth)
    if not lineage:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component '{name}' not found in the dependency graph."
        )
    return lineage

@router.post("/analyze/change-impact", response_model=ChangeImpactResponse)
def analyze_change_impact(request: ChangeImpactRequest):
    """
    Analyze the transitive impact of a proposed change or downtime of a component.
    Calculates direct/indirect impact lists and overall blast radius percentage.
    """
    impact = graph_manager.analyze_change_impact(request.component_name, change_type=request.change_type)
    if not impact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component '{request.component_name}' not found in the dependency graph."
        )
    return impact

@router.post("/analyze/failure-simulation", response_model=FailureSimulationResponse)
def simulate_failure(request: FailureSimulationRequest):
    """
    Simulate cascading failures by propagating outages downstream.
    Computes final health status of all nodes based on link criticalities.
    """
    if not request.failed_components:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one component must be specified for failure simulation."
        )
    return graph_manager.simulate_failure(request.failed_components)
