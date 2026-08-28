from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

# ==========================================
# YAML Structure & Parsing Models
# ==========================================

class DependencyItem(BaseModel):
    component_name: str = Field(..., description="The name of the target component")
    type: str = Field(default="rest", description="The type of dependency connection (e.g., rest, grpc, mq, sql, dns)")
    criticality: str = Field(default="medium", description="The dependency criticality (high, medium, low)")
    description: Optional[str] = Field(default=None, description="Optional description of the dependency relationship")

class ComponentYAML(BaseModel):
    name: str = Field(..., description="Unique name of the component")
    type: str = Field(..., description="Type of component (service, application, database, external_system)")
    description: Optional[str] = Field(default=None, description="Detailed description of the component")
    owner: Optional[str] = Field(default=None, description="Team or person responsible for this component")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional custom metadata")
    dependencies: Optional[List[DependencyItem]] = Field(default_factory=list, description="List of components this component depends on")

class NewComponentYAML(BaseModel):
    service: str = Field(..., description="Unique name of the service/API")
    type: str = Field(default="API", description="Type of component")
    dependencies: Optional[List[str]] = Field(default_factory=list, description="List of component names it depends on")
    consumers: Optional[List[str]] = Field(default_factory=list, description="List of component names that consume this")
    owner: Optional[str] = Field(default=None, description="Responsible team")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional custom metadata")


# ==========================================
# Graph Visualizer API Models
# ==========================================

class GraphNode(BaseModel):
    id: str = Field(..., description="Unique ID / Name of the component")
    name: str = Field(..., description="Display name of the component")
    type: str = Field(..., description="Component type (service, application, database, external_system, unknown)")
    description: Optional[str] = None
    owner: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    is_placeholder: bool = Field(default=False, description="True if this component was implicitly created from a dependency link")

class GraphEdge(BaseModel):
    source: str = Field(..., description="Component that depends on the target (dependent)")
    target: str = Field(..., description="Component being depended on (dependency)")
    type: str = Field(..., description="Connection protocol or type")
    criticality: str = Field(..., description="Criticality of the connection (high, medium, low)")
    description: Optional[str] = None

class GraphData(BaseModel):
    nodes: List[GraphNode]
    edges: List[GraphEdge]

# ==========================================
# Component Details Response Models
# ==========================================

class ComponentDetailResponse(BaseModel):
    name: str
    type: str
    description: Optional[str] = None
    owner: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    is_placeholder: bool
    dependencies: List[GraphEdge] = Field(..., description="Outgoing dependencies (things this component calls)")
    dependents: List[GraphEdge] = Field(..., description="Incoming dependencies (things that call this component)")

# ==========================================
# Upstream/Downstream Lineage Models
# ==========================================

class LineageItem(BaseModel):
    component_name: str
    type: str
    depth: int
    propagation_path: List[str] = Field(..., description="Path taken to reach this component")
    criticality_path: List[str] = Field(..., description="Criticality of links along the path")

class LineageResponse(BaseModel):
    component_name: str
    direction: str = Field(..., description="Lineage direction: upstream, downstream, or both")
    lineage: List[LineageItem]

# ==========================================
# Change Impact API Models
# ==========================================

class ChangeImpactRequest(BaseModel):
    component_name: str = Field(..., description="Name of the component undergoing change")
    change_type: str = Field(default="downtime", description="Type of change (e.g., downtime, contract_change, deployment)")

class ImpactedComponent(BaseModel):
    component_name: str
    type: str
    impact_level: str = Field(..., description="direct_high, direct_medium, direct_low, indirect_high, indirect_medium, indirect_low")
    depth: int
    propagation_path: List[str]

class ChangeImpactResponse(BaseModel):
    component_name: str
    change_type: str
    total_components: int
    impacted_count: int
    blast_radius_percentage: float = Field(..., description="Percentage of components in the system affected by this change")
    impacted_components: List[ImpactedComponent]

# ==========================================
# Failure Simulation API Models
# ==========================================

class FailureSimulationRequest(BaseModel):
    failed_components: List[str] = Field(..., description="List of components initially experiencing failure")

class SimulationResultNode(BaseModel):
    component_name: str
    type: str
    status: str = Field(..., description="healthy, degraded, or failed")
    reason: Optional[str] = None
    root_causes: List[str] = Field(default_factory=list, description="Failed source components that caused this status")

class FailureSimulationResponse(BaseModel):
    initial_failures: List[str]
    simulation_results: List[SimulationResultNode]
    failed_count: int
    degraded_count: int
    healthy_count: int

# ==========================================
# Dashboard Metrics API Models
# ==========================================

class TopComponentMetric(BaseModel):
    name: str
    type: str
    in_degree: int
    out_degree: int
    total_connections: int

class DashboardMetrics(BaseModel):
    total_components: int
    component_types: Dict[str, int]
    total_dependencies: int
    graph_density: float
    detected_cycles: List[List[str]] = Field(..., description="List of dependency cycle paths")
    isolated_components: List[str] = Field(..., description="Components with no incoming or outgoing connections")
    top_connected_components: List[TopComponentMetric]
