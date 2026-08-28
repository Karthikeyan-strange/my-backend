import yaml
import networkx as nx
from pathlib import Path
from typing import List, Dict, Any, Tuple, Set, Optional
from collections import deque

from app.models import (
    ComponentYAML, DependencyItem, NewComponentYAML, GraphNode, GraphEdge, GraphData,
    ComponentDetailResponse, LineageItem, LineageResponse,
    ChangeImpactResponse, ImpactedComponent,
    FailureSimulationResponse, SimulationResultNode,
    DashboardMetrics, TopComponentMetric
)
from app.config import settings

class GraphManager:
    def __init__(self):
        self.graph = nx.DiGraph()
        self.raw_components: Dict[str, ComponentYAML] = {}
        self.validation_errors: Dict[str, List[str]] = {}

    def clear(self):
        """Reset the graph state."""
        self.graph.clear()
        self.raw_components.clear()
        self.validation_errors.clear()

    def _infer_type_from_name(self, name: str) -> str:
        """Infer component type based on naming suffixes for placeholders."""
        name_lower = name.lower()
        if any(suffix in name_lower for suffix in ["db", "database", "postgres", "mysql", "redis", "mongodb"]):
            return "database"
        elif any(suffix in name_lower for suffix in ["portal", "console", "dashboard", "frontend", "ui"]):
            return "application"
        elif any(suffix in name_lower for suffix in ["gateway", "api", "external", "stripe", "twilio"]):
            return "external_system"
        elif any(suffix in name_lower for suffix in ["service", "app"]):
            return "service"
        return "unknown"

    def _normalize_type(self, raw_type: str) -> str:
        """Normalize component types to standard lowercase categories."""
        if not raw_type:
            return "unknown"
        t = raw_type.lower().strip()
        if t in ("api", "service"):
            return "service"
        elif t in ("database", "db", "sql", "postgres", "mysql"):
            return "database"
        elif t in ("application", "app", "ui", "console", "portal", "dashboard"):
            return "application"
        elif t in ("external", "external_system", "third_party"):
            return "external_system"
        return t

    def _parse_and_normalize(self, content: Any, source_name: str) -> List[ComponentYAML]:
        """
        Parses content that can be:
        1. A single dict in Old Format.
        2. A list of dicts in Old Format.
        3. A single dict in New Format (contains 'service').
        4. A list of dicts in New Format.
        Returns a list of ComponentYAML objects normalized to the old representation.
        """
        if isinstance(content, list):
            results = []
            for idx, item in enumerate(content):
                results.extend(self._parse_and_normalize(item, f"{source_name}[{idx}]"))
            return results

        if not isinstance(content, dict):
            raise ValueError("Content must be a dictionary or a list of dictionaries.")

        # New Format detection (service identifier)
        if "service" in content:
            new_comp = NewComponentYAML.model_validate(content)
            
            # Normalize type to standard categories
            comp_type = self._normalize_type(new_comp.type)

            # Convert string dependencies to DependencyItem
            deps = []
            for dep_name in new_comp.dependencies:
                # Suffix-based dependency type guess (optional but keeps visualizer nice)
                dep_type = "rest"
                dep_name_lower = dep_name.lower()
                if "db" in dep_name_lower or "database" in dep_name_lower:
                    dep_type = "sql"
                elif "mq" in dep_name_lower or "queue" in dep_name_lower or "kafka" in dep_name_lower:
                    dep_type = "mq"
                elif "grpc" in dep_name_lower:
                    dep_type = "grpc"

                deps.append(DependencyItem(
                    component_name=dep_name,
                    type=dep_type,
                    criticality="high",  # Default to high since new format lacks criticality
                    description=f"Dependency on {dep_name}"
                ))

            # Store consumers in metadata to process edges later
            metadata = dict(new_comp.metadata or {})
            if new_comp.consumers:
                metadata["_consumers"] = new_comp.consumers

            return [ComponentYAML(
                name=new_comp.service,
                type=comp_type,
                description=content.get("description"),
                owner=new_comp.owner,
                metadata=metadata,
                dependencies=deps
            )]

        # Old Format detection (name identifier)
        elif "name" in content:
            comp = ComponentYAML.model_validate(content)
            comp.type = self._normalize_type(comp.type)
            return [comp]

        else:
            raise ValueError("YAML definition must contain either 'service' or 'name' as its identifier.")

    def load_from_directory(self, data_dir: Path) -> Tuple[int, Dict[str, List[str]]]:
        """
        Scan and parse all YAML/YML files in the target directory.
        Constructs the directed dependency graph.
        Returns the number of successfully loaded components and validation errors.
        """
        self.clear()
        if not data_dir.exists():
            return 0, {}

        # 1. Parse all YAML files in the directory
        yaml_files = list(data_dir.glob("*.yaml")) + list(data_dir.glob("*.yml"))
        
        parsed_components: Dict[str, ComponentYAML] = {}
        
        for file_path in yaml_files:
            file_name = file_path.name
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    content = yaml.safe_load(f)
                
                if not content:
                    self.validation_errors[file_name] = ["Empty YAML file"]
                    continue
                
                # Parse and normalize content
                normalized_items = self._parse_and_normalize(content, file_name)
                
                for comp in normalized_items:
                    if comp.name in parsed_components:
                        # Append duplicate name warning
                        self.validation_errors[file_name] = self.validation_errors.get(file_name, []) + [
                            f"Duplicate component name '{comp.name}' found."
                        ]
                        continue
                    parsed_components[comp.name] = comp
                    self.raw_components[comp.name] = comp

            except Exception as e:
                self.validation_errors[file_name] = [str(e)]

        # 2. Populate nodes
        for name, comp in parsed_components.items():
            if self.graph.has_node(name):
                # Update attributes if placeholder exists
                self.graph.nodes[name].update({
                    "name": name,
                    "type": comp.type,
                    "description": comp.description,
                    "owner": comp.owner,
                    "metadata": comp.metadata,
                    "is_placeholder": False
                })
            else:
                self.graph.add_node(
                    name,
                    name=name,
                    type=comp.type,
                    description=comp.description,
                    owner=comp.owner,
                    metadata=comp.metadata,
                    is_placeholder=False
                )

        # 3. Populate edges (dependencies) and missing placeholders
        for name, comp in parsed_components.items():
            # Process dependencies (caller -> dependency)
            for dep in comp.dependencies:
                dep_name = dep.component_name
                
                if not self.graph.has_node(dep_name):
                    inferred_type = self._infer_type_from_name(dep_name)
                    self.graph.add_node(
                        dep_name,
                        name=dep_name,
                        type=inferred_type,
                        description=f"Placeholder for undefined dependency referenced by '{name}'",
                        owner="unknown",
                        metadata={},
                        is_placeholder=True
                    )
                
                self.graph.add_edge(
                    name,
                    dep_name,
                    type=dep.type,
                    criticality=dep.criticality.lower(),
                    description=dep.description
                )

            # Process consumers (consumer -> caller)
            consumers = comp.metadata.get("_consumers", []) if comp.metadata else []
            for consumer in consumers:
                if not self.graph.has_node(consumer):
                    inferred_type = self._infer_type_from_name(consumer)
                    self.graph.add_node(
                        consumer,
                        name=consumer,
                        type=inferred_type,
                        description=f"Placeholder for undefined consumer referenced by '{name}'",
                        owner="unknown",
                        metadata={},
                        is_placeholder=True
                    )
                
                # Consumer depends on Provider => Consumer -> name
                self.graph.add_edge(
                    consumer,
                    name,
                    type="rest",
                    criticality="high",
                    description=f"Consumer link to {name}"
                )

        return len(parsed_components), self.validation_errors

    def get_graph_viz(self) -> GraphData:
        """Serialize the current graph into GraphData (lists of nodes & edges)."""
        nodes = []
        for n, attr in self.graph.nodes(data=True):
            nodes.append(GraphNode(
                id=n,
                name=attr.get("name", n),
                type=attr.get("type", "unknown"),
                description=attr.get("description"),
                owner=attr.get("owner"),
                metadata=attr.get("metadata", {}),
                is_placeholder=attr.get("is_placeholder", False)
            ))
            
        edges = []
        for u, v, attr in self.graph.edges(data=True):
            edges.append(GraphEdge(
                source=u,
                target=v,
                type=attr.get("type", "rest"),
                criticality=attr.get("criticality", "medium"),
                description=attr.get("description")
            ))
            
        return GraphData(nodes=nodes, edges=edges)

    def get_component(self, name: str) -> Optional[ComponentDetailResponse]:
        """Get details of a single component including direct dependencies/dependents."""
        if not self.graph.has_node(name):
            return None
            
        attr = self.graph.nodes[name]
        
        # Outgoing dependencies: things this component calls (outgoing edges)
        dependencies = []
        for u, v, dat in self.graph.out_edges(name, data=True):
            dependencies.append(GraphEdge(
                source=u,
                target=v,
                type=dat.get("type", "rest"),
                criticality=dat.get("criticality", "medium"),
                description=dat.get("description")
            ))
            
        # Incoming dependencies: things that call this component (incoming edges)
        dependents = []
        for u, v, dat in self.graph.in_edges(name, data=True):
            dependents.append(GraphEdge(
                source=u,
                target=v,
                type=dat.get("type", "rest"),
                criticality=dat.get("criticality", "medium"),
                description=dat.get("description")
            ))
            
        return ComponentDetailResponse(
            name=name,
            type=attr.get("type", "unknown"),
            description=attr.get("description"),
            owner=attr.get("owner"),
            metadata=attr.get("metadata", {}),
            is_placeholder=attr.get("is_placeholder", False),
            dependencies=dependencies,
            dependents=dependents
        )

    def get_lineage(self, name: str, direction: str = "both", max_depth: int = 10) -> Optional[LineageResponse]:
        """
        Compute upstream dependencies (follow outgoing edges) and/or downstream dependents 
        (follow incoming edges) using BFS traversal to capture accurate paths.
        """
        if not self.graph.has_node(name):
            return None
            
        lineage_items: List[LineageItem] = []
        
        # Helper to perform BFS
        def run_bfs(start_node: str, follow_incoming: bool) -> List[LineageItem]:
            results = []
            visited = {start_node}
            # queue element: (current_node, depth, path_of_nodes, path_of_criticalities)
            queue = deque([(start_node, 0, [start_node], [])])
            
            while queue:
                curr, depth, path, crit_path = queue.popleft()
                
                if depth > 0:
                    node_attr = self.graph.nodes[curr]
                    results.append(LineageItem(
                        component_name=curr,
                        type=node_attr.get("type", "unknown"),
                        depth=depth,
                        propagation_path=path,
                        criticality_path=crit_path
                    ))
                    
                if depth >= max_depth:
                    continue
                    
                # Determine neighbors based on direction
                # if follow_incoming: we want callers (incoming edges: u -> curr)
                # else: we want dependencies (outgoing edges: curr -> v)
                edges = self.graph.in_edges(curr, data=True) if follow_incoming else self.graph.out_edges(curr, data=True)
                
                for u, v, data in edges:
                    neighbor = u if follow_incoming else v
                    if neighbor not in visited:
                        visited.add(neighbor)
                        crit = data.get("criticality", "medium")
                        queue.append((
                            neighbor, 
                            depth + 1, 
                            path + [neighbor], 
                            crit_path + [crit]
                        ))
            return results

        if direction.lower() in ("upstream", "both"):
            # Upstream: things we depend on (following outgoing edges)
            lineage_items.extend(run_bfs(name, follow_incoming=False))
            
        if direction.lower() in ("downstream", "both"):
            # Downstream: things that depend on us (following incoming edges)
            lineage_items.extend(run_bfs(name, follow_incoming=True))
            
        return LineageResponse(
            component_name=name,
            direction=direction,
            lineage=lineage_items
        )

    def analyze_change_impact(self, name: str, change_type: str = "downtime") -> Optional[ChangeImpactResponse]:
        """
        Analyze downstream impact (blast radius) when a component changes or goes down.
        Computes directly and indirectly impacted services.
        """
        if not self.graph.has_node(name):
            return None
            
        total_comps = self.graph.number_of_nodes()
        if total_comps == 0:
            return ChangeImpactResponse(
                component_name=name,
                change_type=change_type,
                total_components=0,
                impacted_count=0,
                blast_radius_percentage=0.0,
                impacted_components=[]
            )

        # Tracing downstream (things that depend on this component)
        # Using BFS to track propagation path and compute impact level
        impacted_list: List[ImpactedComponent] = []
        visited = {name}
        # queue element: (current_node, depth, path_of_nodes, path_of_criticalities)
        queue = deque([(name, 0, [name], [])])
        
        criticality_scores = {"high": 3, "medium": 2, "low": 1}
        
        while queue:
            curr, depth, path, crit_path = queue.popleft()
            
            if depth > 0:
                node_attr = self.graph.nodes[curr]
                
                # Determine impact level:
                # Direct if depth == 1, Indirect if depth > 1
                # The strength of the impact path is determined by the minimum criticality along the path
                min_crit_score = min(criticality_scores.get(c, 2) for c in crit_path)
                crit_label = "medium"
                for label, val in criticality_scores.items():
                    if val == min_crit_score:
                        crit_label = label
                        break
                        
                prefix = "direct" if depth == 1 else "indirect"
                impact_level = f"{prefix}_{crit_label}"
                
                impacted_list.append(ImpactedComponent(
                    component_name=curr,
                    type=node_attr.get("type", "unknown"),
                    impact_level=impact_level,
                    depth=depth,
                    propagation_path=path
                ))
                
            # Follow incoming edges (who depends on curr)
            for u, v, data in self.graph.in_edges(curr, data=True):
                neighbor = u
                if neighbor not in visited:
                    visited.add(neighbor)
                    crit = data.get("criticality", "medium")
                    queue.append((
                        neighbor,
                        depth + 1,
                        path + [neighbor],
                        crit_path + [crit]
                    ))
                    
        impacted_count = len(impacted_list)
        # Blast radius is relative to other components (excluding the source itself)
        denominator = total_comps - 1 if total_comps > 1 else 1
        blast_radius_pct = round((impacted_count / denominator) * 100, 2)
        
        return ChangeImpactResponse(
            component_name=name,
            change_type=change_type,
            total_components=total_comps,
            impacted_count=impacted_count,
            blast_radius_percentage=blast_radius_pct,
            impacted_components=impacted_list
        )

    def simulate_failure(self, failed_components: List[str]) -> FailureSimulationResponse:
        """
        Simulates cascading failures across the graph.
        Propagation rules:
          - A component failed / degraded propagates downstream.
          - If A is failed:
              - A depends on B high -> dependency of caller on A is high -> Caller fails
              - Dependency is medium -> Caller degraded
              - Dependency is low -> Caller remains healthy
          - If A is degraded:
              - Dependency is high or medium -> Caller degraded
              - Dependency is low -> Caller remains healthy
        Uses a queue-based state propagation. Resolves multiple paths to the worst status.
        """
        # Node states: name -> {status: 'healthy'|'degraded'|'failed', reason: str, root_causes: set}
        node_states: Dict[str, Dict[str, Any]] = {}
        for n in self.graph.nodes:
            node_states[n] = {
                "status": "healthy",
                "reason": "System operating normally",
                "root_causes": set()
            }
            
        queue = deque()
        
        # Initialize seed failures
        for name in failed_components:
            if self.graph.has_node(name):
                node_states[name] = {
                    "status": "failed",
                    "reason": f"Directly simulated failure of '{name}'",
                    "root_causes": {name}
                }
                queue.append(name)
            else:
                # Add mock/unknown failed components to results if they are not in graph
                # but they won't propagate since they aren't connected
                pass
                
        # Status order to resolve worst-case state: healthy < degraded < failed
        status_rank = {"healthy": 0, "degraded": 1, "failed": 2}
        
        while queue:
            curr = queue.popleft()
            curr_state = node_states[curr]
            curr_status = curr_state["status"]
            curr_roots = curr_state["root_causes"]
            
            if curr_status == "healthy":
                continue
                
            # Propagate downstream: find components that depend on curr (incoming edges to curr: u -> curr)
            # Edge u -> curr means u depends on curr.
            for u, v, data in self.graph.in_edges(curr, data=True):
                dependent = u
                criticality = data.get("criticality", "medium").lower()
                dep_state = node_states[dependent]
                
                new_status = "healthy"
                reason_detail = ""
                
                # Determine new status based on link criticality and dependency status
                if curr_status == "failed":
                    if criticality == "high":
                        new_status = "failed"
                        reason_detail = f"Critical dependency '{curr}' failed"
                    elif criticality == "medium":
                        new_status = "degraded"
                        reason_detail = f"Medium-criticality dependency '{curr}' failed"
                    else:
                        new_status = "healthy"
                elif curr_status == "degraded":
                    if criticality in ("high", "medium"):
                        new_status = "degraded"
                        reason_detail = f"Dependency '{curr}' is degraded"
                    else:
                        new_status = "healthy"
                        
                # Only update if the new status is worse than the dependent's current status
                if status_rank[new_status] > status_rank[dep_state["status"]]:
                    dep_state["status"] = new_status
                    dep_state["reason"] = reason_detail
                    dep_state["root_causes"] = dep_state["root_causes"].union(curr_roots)
                    
                    # Since state changed for dependent, we need to propagate its status downstream
                    if dependent not in queue:
                        queue.append(dependent)
                elif status_rank[new_status] == status_rank[dep_state["status"]] and status_rank[new_status] > 0:
                    # Same status, but we may have new root causes to merge
                    old_roots_len = len(dep_state["root_causes"])
                    dep_state["root_causes"] = dep_state["root_causes"].union(curr_roots)
                    if len(dep_state["root_causes"]) > old_roots_len:
                        if dependent not in queue:
                            queue.append(dependent)

        # Format output
        results: List[SimulationResultNode] = []
        failed_count = 0
        degraded_count = 0
        healthy_count = 0
        
        for n, state in node_states.items():
            status = state["status"]
            if status == "failed":
                failed_count += 1
            elif status == "degraded":
                degraded_count += 1
            else:
                healthy_count += 1
                
            node_attr = self.graph.nodes[n]
            results.append(SimulationResultNode(
                component_name=n,
                type=node_attr.get("type", "unknown"),
                status=status,
                reason=state["reason"],
                root_causes=sorted(list(state["root_causes"]))
            ))
            
        return FailureSimulationResponse(
            initial_failures=failed_components,
            simulation_results=results,
            failed_count=failed_count,
            degraded_count=degraded_count,
            healthy_count=healthy_count
        )

    def get_dashboard_metrics(self) -> DashboardMetrics:
        """Compute dashboard metrics from the graph."""
        total_nodes = self.graph.number_of_nodes()
        total_edges = self.graph.number_of_edges()
        
        # Component types count
        types_count = {}
        for n, attr in self.graph.nodes(data=True):
            t = attr.get("type", "unknown")
            types_count[t] = types_count.get(t, 0) + 1
            
        # Graph density
        density = nx.density(self.graph) if total_nodes > 0 else 0.0
        
        # Cycles detection (convert generator to list of lists)
        cycles = []
        try:
            # nx.simple_cycles yields generator. Limit list size to avoid infinite loops or memory bloat
            cycle_gen = nx.simple_cycles(self.graph)
            for _ in range(50): # Limit to first 50 cycles
                cycle = next(cycle_gen)
                cycles.append(cycle)
        except StopIteration:
            pass
        except Exception:
            pass
            
        # Isolated components
        isolated = []
        for n in self.graph.nodes:
            if self.graph.in_degree(n) == 0 and self.graph.out_degree(n) == 0:
                isolated.append(n)
                
        # Top connected components by total connections (in-degree + out-degree)
        top_connected = []
        for n in self.graph.nodes:
            in_deg = self.graph.in_degree(n)
            out_deg = self.graph.out_degree(n)
            node_attr = self.graph.nodes[n]
            top_connected.append(TopComponentMetric(
                name=n,
                type=node_attr.get("type", "unknown"),
                in_degree=in_deg,
                out_degree=out_deg,
                total_connections=in_deg + out_deg
            ))
            
        # Sort desc by total connections
        top_connected.sort(key=lambda x: x.total_connections, reverse=True)
        
        return DashboardMetrics(
            total_components=total_nodes,
            component_types=types_count,
            total_dependencies=total_edges,
            graph_density=round(density, 4),
            detected_cycles=cycles,
            isolated_components=isolated,
            top_connected_components=top_connected[:10]  # Top 10
        )

# Global GraphManager instance
graph_manager = GraphManager()
