import pytest
from pathlib import Path
import tempfile
import yaml
import os

from app.config import settings
from app.graph_manager import GraphManager
from app.models import ComponentYAML, DependencyItem

@pytest.fixture
def temp_dependency_dir():
    """Create a temporary directory with sample YAML files for isolated testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        data_dir = Path(tmpdir)
        
        # 1. api-gateway (depends on auth-service and payment-service)
        gateway_data = {
            "name": "api-gateway",
            "type": "application",
            "description": "Gateway application",
            "owner": "platform-team",
            "dependencies": [
                {"component_name": "auth-service", "type": "grpc", "criticality": "high"},
                {"component_name": "payment-service", "type": "rest", "criticality": "medium"}
            ]
        }
        with open(data_dir / "api-gateway.yaml", "w") as f:
            yaml.dump(gateway_data, f)
            
        # 2. auth-service (depends on user-db [high] and redis-cache [low])
        auth_data = {
            "name": "auth-service",
            "type": "service",
            "description": "Auth service",
            "owner": "security-team",
            "dependencies": [
                {"component_name": "user-db", "type": "sql", "criticality": "high"},
                {"component_name": "redis-cache", "type": "tcp", "criticality": "low"}
            ]
        }
        with open(data_dir / "auth-service.yaml", "w") as f:
            yaml.dump(auth_data, f)
            
        # 3. user-db (no dependencies)
        db_data = {
            "name": "user-db",
            "type": "database",
            "description": "Postgres User database",
            "owner": "db-team",
            "dependencies": []
        }
        with open(data_dir / "user-db.yaml", "w") as f:
            yaml.dump(db_data, f)
            
        yield data_dir

def test_graph_loading_and_placeholders(temp_dependency_dir):
    gm = GraphManager()
    loaded_count, errors = gm.load_from_directory(temp_dependency_dir)
    
    assert loaded_count == 3
    assert len(errors) == 0
    
    # Check that parsed nodes are loaded correctly
    assert gm.graph.has_node("api-gateway")
    assert gm.graph.nodes["api-gateway"]["type"] == "application"
    assert gm.graph.nodes["api-gateway"]["is_placeholder"] is False
    
    # Check that missing dependencies were created as placeholders
    # 'payment-service' and 'redis-cache' should be placeholders
    assert gm.graph.has_node("payment-service")
    assert gm.graph.nodes["payment-service"]["type"] == "service"
    assert gm.graph.nodes["payment-service"]["is_placeholder"] is True
    
    assert gm.graph.has_node("redis-cache")
    assert gm.graph.nodes["redis-cache"]["is_placeholder"] is True
    
    # Check edges
    assert gm.graph.has_edge("api-gateway", "auth-service")
    assert gm.graph.edges["api-gateway", "auth-service"]["criticality"] == "high"
    
    assert gm.graph.has_edge("api-gateway", "payment-service")
    assert gm.graph.edges["api-gateway", "payment-service"]["criticality"] == "medium"

def test_lineage_retrieval(temp_dependency_dir):
    gm = GraphManager()
    gm.load_from_directory(temp_dependency_dir)
    
    # Upstream of api-gateway should include auth-service, user-db, redis-cache, payment-service
    upstream = gm.get_lineage("api-gateway", direction="upstream")
    assert upstream is not None
    names = [item.component_name for item in upstream.lineage]
    assert "auth-service" in names
    assert "user-db" in names
    assert "redis-cache" in names
    assert "payment-service" in names
    
    # Downstream of user-db should include auth-service and api-gateway
    downstream = gm.get_lineage("user-db", direction="downstream")
    assert downstream is not None
    names = [item.component_name for item in downstream.lineage]
    assert "auth-service" in names
    assert "api-gateway" in names
    assert "redis-cache" not in names

def test_change_impact_analysis(temp_dependency_dir):
    gm = GraphManager()
    gm.load_from_directory(temp_dependency_dir)
    
    # If auth-service changes, it should impact api-gateway
    impact = gm.analyze_change_impact("auth-service")
    assert impact is not None
    assert impact.impacted_count == 1
    
    impacted_comp = impact.impacted_components[0]
    assert impacted_comp.component_name == "api-gateway"
    assert impacted_comp.impact_level == "direct_high"  # api-gateway -> auth-service is high, depth is 1
    
    # If user-db changes, it impacts auth-service (direct_high) and api-gateway (indirect_high)
    impact_db = gm.analyze_change_impact("user-db")
    assert impact_db.impacted_count == 2
    
    impacted_names = {x.component_name: x for x in impact_db.impacted_components}
    assert "auth-service" in impacted_names
    assert "api-gateway" in impacted_names
    
    assert impacted_names["auth-service"].impact_level == "direct_high"
    assert impacted_names["api-gateway"].impact_level == "indirect_high"

def test_failure_simulation(temp_dependency_dir):
    gm = GraphManager()
    gm.load_from_directory(temp_dependency_dir)
    
    # 1. Test critical failure propagation
    # If user-db fails, auth-service (high dep) should fail, and api-gateway (high dep) should fail.
    sim1 = gm.simulate_failure(["user-db"])
    assert sim1.failed_count == 3  # user-db, auth-service, api-gateway
    
    statuses = {x.component_name: x.status for x in sim1.simulation_results}
    assert statuses["user-db"] == "failed"
    assert statuses["auth-service"] == "failed"
    assert statuses["api-gateway"] == "failed"
    
    # 2. Test low-criticality failure propagation
    # If redis-cache fails, auth-service has low dependency, so it should stay healthy
    sim2 = gm.simulate_failure(["redis-cache"])
    statuses2 = {x.component_name: x.status for x in sim2.simulation_results}
    assert statuses2["redis-cache"] == "failed"
    assert statuses2["auth-service"] == "healthy"
    assert statuses2["api-gateway"] == "healthy"
    
    # 3. Test mixed/degraded status propagation
    # If payment-service fails, api-gateway (medium dep) should become degraded
    sim3 = gm.simulate_failure(["payment-service"])
    statuses3 = {x.component_name: x.status for x in sim3.simulation_results}
    assert statuses3["payment-service"] == "failed"
    assert statuses3["api-gateway"] == "degraded"
    assert statuses3["auth-service"] == "healthy"

def test_new_format_and_combined_loading():
    gm = GraphManager()
    
    # Setup temp combined dataset file
    with tempfile.TemporaryDirectory() as tmpdir:
        data_dir = Path(tmpdir)
        
        combined_data = [
            {
                "service": "Auth Service",
                "type": "API",
                "dependencies": [],
                "consumers": ["Customer Portal", "Admin Console"]
            },
            {
                "service": "Payment Service",
                "type": "API",
                "dependencies": ["Auth Service", "Payment Gateway"],
                "consumers": ["Order Service"]
            },
            {
                "service": "Customer Service",
                "type": "API",
                "dependencies": ["Auth Service", "Customer DB"],
                "consumers": ["Customer Portal"]
            }
        ]
        
        with open(data_dir / "combined.yaml", "w") as f:
            yaml.dump(combined_data, f)
            
        loaded_count, errors = gm.load_from_directory(data_dir)
        
        assert loaded_count == 3
        assert len(errors) == 0
        
        # Verify node existence
        assert gm.graph.has_node("Auth Service")
        assert gm.graph.nodes["Auth Service"]["type"] == "service"  # 'API' normalizes to 'service'
        assert gm.graph.nodes["Auth Service"]["is_placeholder"] is False
        
        # Verify placeholders and suffix-based type inferences
        assert gm.graph.has_node("Customer Portal")
        assert gm.graph.nodes["Customer Portal"]["is_placeholder"] is True
        assert gm.graph.nodes["Customer Portal"]["type"] == "application"  # inferred from 'Portal'
        
        assert gm.graph.has_node("Customer DB")
        assert gm.graph.nodes["Customer DB"]["is_placeholder"] is True
        assert gm.graph.nodes["Customer DB"]["type"] == "database"  # inferred from 'DB'
        
        assert gm.graph.has_node("Payment Gateway")
        assert gm.graph.nodes["Payment Gateway"]["is_placeholder"] is True
        assert gm.graph.nodes["Payment Gateway"]["type"] == "external_system"  # inferred from 'Gateway'
        
        # Verify forward dependencies (Payment Service -> Auth Service, Payment Service -> Payment Gateway)
        assert gm.graph.has_edge("Payment Service", "Auth Service")
        assert gm.graph.has_edge("Payment Service", "Payment Gateway")
        
        # Verify backward consumers edge generation (Customer Portal -> Auth Service, Admin Console -> Auth Service)
        assert gm.graph.has_edge("Customer Portal", "Auth Service")
        assert gm.graph.has_edge("Admin Console", "Auth Service")
        
        # Verify cascading failure simulation under the new format
        # If Auth Service fails:
        # Customer Service depends on Auth Service, so it should fail (default criticality is high)
        # Payment Service depends on Auth Service, so it should fail
        # Customer Portal depends on Auth Service and Customer Service, so it fails
        sim = gm.simulate_failure(["Auth Service"])
        statuses = {x.component_name: x.status for x in sim.simulation_results}
        assert statuses["Auth Service"] == "failed"
        assert statuses["Payment Service"] == "failed"
        assert statuses["Customer Service"] == "failed"
        assert statuses["Customer Portal"] == "failed"
