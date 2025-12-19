#!/usr/bin/env python3
"""
HTML Snapshot Store

Stores raw HTML locally with directory structure mirroring d20pfsrd.com.
This allows iteration without re-crawling the public site.

Example:
    URL: https://d20pfsrd.com/magic/all-spells/m/magic-missile/
    Saved to: snapshots/magic/all-spells/m/magic-missile/index.html
    Metadata: snapshots/magic/all-spells/m/magic-missile/metadata.json
"""

import json
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
from typing import Optional


class SnapshotStore:
    """
    Stores and retrieves HTML snapshots with filesystem structure matching URLs.
    """
    
    def __init__(self, base_dir: str = "snapshots"):
        """
        Initialize snapshot store.
        
        Args:
            base_dir: Root directory for storing snapshots (default: ./snapshots)
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
    
    def _url_to_path(self, url: str) -> Path:
        """
        Convert URL to filesystem path.
        
        Example:
            https://d20pfsrd.com/magic/all-spells/m/magic-missile/
            → snapshots/magic/all-spells/m/magic-missile/
        
        Args:
            url: Full URL to convert
            
        Returns:
            Path object for the snapshot directory
        """
        parsed = urlparse(url)
        
        # Remove leading/trailing slashes and split path
        path_parts = parsed.path.strip('/').split('/')
        
        # Create directory path under base_dir
        snapshot_dir = self.base_dir.joinpath(*path_parts)
        
        return snapshot_dir
    
    def save(
        self,
        url: str,
        html: str,
        headers: Optional[dict] = None,
        status_code: int = 200
    ) -> Path:
        """
        Save HTML snapshot to disk.
        
        Args:
            url: Source URL
            html: Raw HTML content
            headers: HTTP response headers (optional)
            status_code: HTTP status code
            
        Returns:
            Path to saved HTML file
        """
        snapshot_dir = self._url_to_path(url)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        
        # Save HTML
        html_path = snapshot_dir / "index.html"
        html_path.write_text(html, encoding='utf-8')
        
        # Save metadata
        metadata = {
            "url": url,
            "timestamp": datetime.utcnow().isoformat(),
            "status_code": status_code,
            "headers": headers or {},
            "html_file": "index.html",
            "size_bytes": len(html.encode('utf-8'))
        }
        
        metadata_path = snapshot_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding='utf-8')
        
        return html_path
    
    def load(self, url: str) -> Optional[tuple[str, dict]]:
        """
        Load HTML snapshot from disk.
        
        Args:
            url: Source URL
            
        Returns:
            Tuple of (html_content, metadata) if exists, None otherwise
        """
        snapshot_dir = self._url_to_path(url)
        html_path = snapshot_dir / "index.html"
        metadata_path = snapshot_dir / "metadata.json"
        
        if not html_path.exists():
            return None
        
        html = html_path.read_text(encoding='utf-8')
        
        # Load metadata if available
        metadata = {}
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
        
        return html, metadata
    
    def exists(self, url: str) -> bool:
        """
        Check if snapshot exists for URL.
        
        Args:
            url: URL to check
            
        Returns:
            True if snapshot exists, False otherwise
        """
        snapshot_dir = self._url_to_path(url)
        html_path = snapshot_dir / "index.html"
        return html_path.exists()
    
    def get_age_days(self, url: str) -> Optional[float]:
        """
        Get age of snapshot in days.
        
        Args:
            url: URL to check
            
        Returns:
            Age in days, or None if snapshot doesn't exist
        """
        snapshot_dir = self._url_to_path(url)
        metadata_path = snapshot_dir / "metadata.json"
        
        if not metadata_path.exists():
            return None
        
        metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
        timestamp_str = metadata.get('timestamp')
        
        if not timestamp_str:
            return None
        
        timestamp = datetime.fromisoformat(timestamp_str)
        age = datetime.utcnow() - timestamp
        return age.total_seconds() / 86400  # Convert to days
    
    def list_snapshots(self, category: Optional[str] = None) -> list[dict]:
        """
        List all snapshots, optionally filtered by category.
        
        Args:
            category: Filter by category (e.g., 'spells', 'classes')
            
        Returns:
            List of metadata dicts for each snapshot
        """
        snapshots = []
        
        search_dir = self.base_dir
        if category:
            search_dir = self.base_dir / category
        
        if not search_dir.exists():
            return []
        
        # Find all metadata.json files
        for metadata_path in search_dir.rglob("metadata.json"):
            try:
                metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
                snapshots.append(metadata)
            except Exception as e:
                print(f"Warning: Failed to load {metadata_path}: {e}")
        
        return snapshots
    
    def get_stats(self) -> dict:
        """
        Get statistics about stored snapshots.
        
        Returns:
            Dict with counts by category, total size, date range, etc.
        """
        snapshots = self.list_snapshots()
        
        if not snapshots:
            return {
                "total_count": 0,
                "categories": {},
                "total_size_mb": 0,
                "oldest": None,
                "newest": None
            }
        
        # Count by category (first path component)
        categories = {}
        total_size = 0
        timestamps = []
        
        for snapshot in snapshots:
            url = snapshot.get('url', '')
            size = snapshot.get('size_bytes', 0)
            timestamp = snapshot.get('timestamp')
            
            # Extract category from URL path
            parsed = urlparse(url)
            path_parts = parsed.path.strip('/').split('/')
            if path_parts:
                category = path_parts[0]
                categories[category] = categories.get(category, 0) + 1
            
            total_size += size
            if timestamp:
                timestamps.append(timestamp)
        
        timestamps.sort()
        
        return {
            "total_count": len(snapshots),
            "categories": categories,
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "oldest": timestamps[0] if timestamps else None,
            "newest": timestamps[-1] if timestamps else None
        }
    
    def delete(self, url: str) -> bool:
        """
        Delete snapshot for URL.
        
        Args:
            url: URL to delete
            
        Returns:
            True if deleted, False if didn't exist
        """
        snapshot_dir = self._url_to_path(url)
        
        if not snapshot_dir.exists():
            return False
        
        # Delete all files in directory
        for file_path in snapshot_dir.iterdir():
            file_path.unlink()
        
        # Remove directory
        snapshot_dir.rmdir()
        
        return True
    
    def clear_category(self, category: str) -> int:
        """
        Delete all snapshots in a category.
        
        Args:
            category: Category to clear (e.g., 'spells')
            
        Returns:
            Number of snapshots deleted
        """
        category_dir = self.base_dir / category
        
        if not category_dir.exists():
            return 0
        
        snapshots = self.list_snapshots(category)
        count = len(snapshots)
        
        # Delete category directory
        import shutil
        shutil.rmtree(category_dir)
        
        return count
