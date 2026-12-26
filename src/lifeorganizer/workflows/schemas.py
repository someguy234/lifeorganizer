"""Pydantic schemas for ParsingWorkflow CRUD and declarative YAML import/export."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SourceResolutionMode = Literal["code_repo", "explicit_only", "none"]
TranscribeMode = Literal["auto", "always", "never"]
ExtractorBackendChoice = Literal["default", "pydantic_ai", "cli_agent"]
AutoApproveMode = Literal["never", "verified_only", "always"]
SearchProvider = Literal["github", "web"]


class ParsingWorkflowConfig(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    is_default: bool = False
    fetch_comments: bool = True
    max_comments: int = Field(default=40, ge=0, le=200)
    transcribe_audio: TranscribeMode = "auto"
    extractor_backend: ExtractorBackendChoice = "default"
    model_override: str | None = None
    max_agent_turns: int = Field(default=10, ge=1, le=30)
    max_tool_calls: int = Field(default=15, ge=0, le=50)
    allow_multi_item_split: bool = True
    two_pass_extract: bool = False
    system_prompt_addendum: str | None = None
    focus_fields: list[str] = Field(default_factory=list)
    source_resolution_mode: SourceResolutionMode = "explicit_only"
    search_providers: list[SearchProvider] = Field(default_factory=lambda: ["github", "web"])
    auto_approve_threshold: AutoApproveMode = "never"
    auto_sync_notion: bool = False


class ParsingWorkflowRead(ParsingWorkflowConfig):
    id: str
    created_at: datetime
    updated_at: datetime


class FolderYamlEntry(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    icon: str | None = None
    sort_order: int = 0


class CollectionYamlEntry(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_slug: str | None = None
    folder_slug: str | None = None
    source_resolution_mode: SourceResolutionMode | None = None
    default_view: Literal["table", "gallery"] = "table"


class WorkflowsYamlBundle(BaseModel):
    version: int = 1
    workflows: list[ParsingWorkflowConfig] = Field(default_factory=list)
    folders: list[FolderYamlEntry] = Field(default_factory=list)
    collections: list[CollectionYamlEntry] = Field(default_factory=list)
