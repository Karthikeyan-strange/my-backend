from fastapi import APIRouter, HTTPException, status
import yaml
from app.config import settings
from app.graph_manager import graph_manager
from app.supabase_client import supabase_client

router = APIRouter(prefix="/history", tags=["Upload History"])

@router.get("")
def get_upload_history():
    """Retrieve metadata of all past uploaded configurations from Supabase."""
    if not supabase_client.is_enabled():
        return []
    return supabase_client.get_history()

@router.post("/load/{uuid}")
def load_historical_dataset(uuid: str):
    """Fetch a specific YAML from Supabase history, clean current workspace, and load it."""
    if not supabase_client.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase integration is not configured."
        )

    # 1. Fetch from Supabase
    dataset = supabase_client.get_dataset(uuid)
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset with ID '{uuid}' not found in history."
        )

    filename = dataset.get("filename", "loaded_dataset.yaml")
    content_str = dataset.get("content")

    if not content_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The historical dataset content is empty."
        )

    # 2. Parse it to validate YAML structure
    try:
        parsed_content = yaml.safe_load(content_str)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse historical YAML dataset: {str(e)}"
        )

    # Ensure settings directory exists
    settings.create_directories()

    # 3. Clear existing local files in directory (as requested by user to avoid overlaps)
    for existing_file in settings.DATA_DIR.glob("*"):
        if existing_file.is_file() and existing_file.suffix in (".yaml", ".yml"):
            try:
                existing_file.unlink()
            except Exception:
                pass

    # 4. Save the historical file to local directory
    target_path = settings.DATA_DIR / filename
    try:
        with open(target_path, "w", encoding="utf-8") as f:
            yaml.dump(parsed_content, f, default_flow_style=False, sort_keys=False)
    except Exception as fe:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to write configuration file to disk: {str(fe)}"
        )

    # 5. Reload the active graph
    loaded_count, errors = graph_manager.load_from_directory(settings.DATA_DIR)

    return {
        "message": f"Historical dataset '{filename}' loaded successfully.",
        "loaded_components_count": loaded_count,
        "errors": errors
    }

@router.delete("/{uuid}")
def delete_historical_dataset(uuid: str):
    """Delete a dataset record from Supabase history."""
    if not supabase_client.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase integration is not configured."
        )

    success = supabase_client.delete_dataset(uuid)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete dataset from database."
        )

    return {"message": "Dataset deleted from history successfully."}
