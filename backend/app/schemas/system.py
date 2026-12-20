"""System maintenance schemas."""

from __future__ import annotations

from pydantic import BaseModel


class MaintenanceRequest(BaseModel):
    vacuum: bool = False


class StorageStats(BaseModel):
    data_dir: str
    database_bytes: int
    cover_cache_count: int
    cover_cache_bytes: int
    sample_cache_count: int
    sample_cache_bytes: int
    cache_total_bytes: int
    task_count: int
    total_bytes: int
