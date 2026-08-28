import httpx
from typing import List, Dict, Any, Optional
from app.config import settings

class SupabaseClient:
    def __init__(self):
        self.url = settings.SUPABASE_URL
        self.key = settings.SUPABASE_KEY
        self._enabled = bool(self.url and self.key)
        
        if self._enabled:
            # Normalize URL (remove trailing slash)
            self.url = self.url.rstrip("/")
            self.headers = {
                "apikey": self.key,
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
                "Prefer": "return=representation"
            }
            
    def is_enabled(self) -> bool:
        return self._enabled

    def save_upload(self, filename: str, content: str, components_count: int) -> Optional[Dict[str, Any]]:
        """Inserts a new YAML history record into Supabase."""
        if not self._enabled:
            return None
            
        endpoint = f"{self.url}/rest/v1/yaml_history"
        payload = {
            "filename": filename,
            "content": content,
            "components_count": components_count
        }
        
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(endpoint, json=payload, headers=self.headers)
                if response.status_code == 201:
                    data = response.json()
                    return data[0] if data else None
                else:
                    print(f"Supabase save failed: {response.status_code} - {response.text}")
                    return None
        except Exception as e:
            print(f"Supabase connection error: {str(e)}")
            return None

    def get_history(self) -> List[Dict[str, Any]]:
        """Fetches the list of saved datasets (metadata only)."""
        if not self._enabled:
            return []
            
        endpoint = f"{self.url}/rest/v1/yaml_history?select=id,filename,components_count,created_at&order=created_at.desc"
        
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(endpoint, headers=self.headers)
                if response.status_code == 200:
                    return response.json()
                else:
                    print(f"Supabase fetch failed: {response.status_code} - {response.text}")
                    return []
        except Exception as e:
            print(f"Supabase connection error: {str(e)}")
            return []

    def get_dataset(self, uuid: str) -> Optional[Dict[str, Any]]:
        """Fetches a specific YAML dataset including its full content."""
        if not self._enabled:
            return None
            
        endpoint = f"{self.url}/rest/v1/yaml_history?id=eq.{uuid}&select=*"
        
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(endpoint, headers=self.headers)
                if response.status_code == 200:
                    data = response.json()
                    return data[0] if data else None
                else:
                    print(f"Supabase fetch failed: {response.status_code} - {response.text}")
                    return None
        except Exception as e:
            print(f"Supabase connection error: {str(e)}")
            return None

    def delete_dataset(self, uuid: str) -> bool:
        """Deletes a dataset from the history log."""
        if not self._enabled:
            return False
            
        endpoint = f"{self.url}/rest/v1/yaml_history?id=eq.{uuid}"
        
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.delete(endpoint, headers=self.headers)
                return response.status_code in (200, 204)
        except Exception as e:
            print(f"Supabase connection error: {str(e)}")
            return False

supabase_client = SupabaseClient()
