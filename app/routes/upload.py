from fastapi import APIRouter, UploadFile, File, HTTPException, status
import yaml
from typing import Dict, List
from app.models import ComponentYAML
from app.graph_manager import graph_manager
from app.config import settings

router = APIRouter(prefix="/dependencies", tags=["Data Import & Sync"])

@router.post("/reload")
def reload_dependencies():
    """Reload all dependency configuration files from the configured directory."""
    loaded_count, errors = graph_manager.load_from_directory(settings.DATA_DIR)
    return {
        "message": "Graph reload completed",
        "loaded_components_count": loaded_count,
        "validation_errors": errors
    }

@router.post("/upload")
async def upload_dependency_file(file: UploadFile = File(...)):
    """
    Upload a new YAML dependency definition file.
    Validates formatting and schema before writing to data directory and reloading the graph.
    """
    if not (file.filename.endswith(".yaml") or file.filename.endswith(".yml")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format. Only .yaml or .yml files are supported."
        )
        
    try:
        content_bytes = await file.read()
        content_str = content_bytes.decode("utf-8")
        parsed_content = yaml.safe_load(content_str)
        
        if not parsed_content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The uploaded file is empty."
            )
            
        # Validate against both formats (lists or single components) using graph_manager
        normalized_items = graph_manager._parse_and_normalize(parsed_content, file.filename)
        
    except yaml.YAMLError as ye:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid YAML syntax: {str(ye)}"
        )
    except Exception as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Validation failed: {str(ve)}"
        )
        
    # Ensure settings directory exists
    settings.create_directories()
    
    # Clear existing YAML files in the directory to prevent graph overlaps
    for existing_file in settings.DATA_DIR.glob("*"):
        if existing_file.is_file() and existing_file.suffix in (".yaml", ".yml"):
            try:
                existing_file.unlink()
            except Exception:
                pass
    
    # Save the file. If it is a list of components, save with uploaded filename.
    # Otherwise, save named after the component itself for normalization.
    if isinstance(parsed_content, list):
        sanitized_filename = "".join([c for c in file.filename if c.isalnum() or c in (".", "_", "-")])
        target_path = settings.DATA_DIR / sanitized_filename
        display_name = f"Combined dataset '{file.filename}' ({len(normalized_items)} components)"
        saved_name = sanitized_filename
    else:
        comp_name = normalized_items[0].name
        target_path = settings.DATA_DIR / f"{comp_name}.yaml"
        display_name = f"Component '{comp_name}'"
        saved_name = f"{comp_name}.yaml"
        
    try:
        with open(target_path, "w", encoding="utf-8") as f:
            yaml.dump(parsed_content, f, default_flow_style=False, sort_keys=False)
    except Exception as fe:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to persist dependency configuration file: {str(fe)}"
        )
        
    # Reload the graph with the new file in place
    loaded_count, errors = graph_manager.load_from_directory(settings.DATA_DIR)
    
    # Save to Supabase History if configured
    from app.supabase_client import supabase_client
    if supabase_client.is_enabled():
        supabase_client.save_upload(
            filename=file.filename,
            content=content_str,
            components_count=len(normalized_items)
        )
    
    return {
        "message": f"{display_name} has been successfully uploaded and registered.",
        "filename": saved_name,
        "total_components": loaded_count,
        "errors": errors
    }

@router.post("/reset")
def reset_dependencies():
    """Clear all saved configuration files and reset the graph state to empty."""
    # Wipe the existing directory contents
    for file_path in settings.DATA_DIR.glob("*"):
        if file_path.is_file() and file_path.suffix in (".yaml", ".yml"):
            try:
                file_path.unlink()
            except Exception:
                pass
                
    # Clear the in-memory graph
    graph_manager.clear()
    return {
        "message": "Workspace cleared successfully. The graph is now empty.",
        "loaded_components_count": 0,
        "validation_errors": {}
    }
