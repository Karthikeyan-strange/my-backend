import os
from pathlib import Path
from typing import Optional

# Using pydantic-settings or basic settings. Since we may not have pydantic-settings installed by default,
# we can use a simple Settings class with default values that can be overridden by env variables.
class Settings:
    PROJECT_NAME: str = "API Dependency Visualizer & Change Impact Analyzer"
    API_V1_STR: str = "/api/v1"
    
    # Base directory of the project
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    
    # Path to YAML dependency files
    DATA_DIR: Path = Path(os.getenv("DEPENDENCY_DATA_DIR", str(BASE_DIR / "data" / "dependencies")))
    
    # Supabase credentials (optional, falls back gracefully if not set)
    SUPABASE_URL: Optional[str] = os.getenv("SUPABASE_URL")
    SUPABASE_KEY: Optional[str] = os.getenv("SUPABASE_KEY")
    
    # Ensure data directory exists
    def create_directories(self):
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)

settings = Settings()
settings.create_directories()
