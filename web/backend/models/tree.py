from __future__ import annotations
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field
from enum import Enum
import uuid


class NodeType(str, Enum):
    root = "root"
    page = "page"
    tab = "tab"
    area = "area"
    comp = "comp"


class ContentType(str, Enum):
    chart = "chart"
    text = "text"
    image = "image"


class CompContent(BaseModel):
    content_type: ContentType
    chart_id: Optional[str] = None
    text: Optional[str] = None
    image_url: Optional[str] = None


class AreaLayout(BaseModel):
    columns: int = 1
    rows: int = 1


class TreeNode(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: NodeType
    title: str = ""
    meta: dict[str, Any] = {}
    content: Optional[CompContent] = None
    layout: Optional[AreaLayout] = None
    children: list[TreeNode] = []


class ContentMeta(BaseModel):
    id: str
    content_kind: Literal["ppt", "framework"]
    title: str
    author: str
    description: str = ""
    tags: list[str] = []
    is_public: bool = True
    created_at: str
    updated_at: str
    is_deleted: bool = False
    deleted_at: Optional[str] = None


class ContentDetail(ContentMeta):
    tree: TreeNode


class ContentCreate(BaseModel):
    content_kind: Literal["ppt", "framework"]
    title: str
    description: str = ""
    tags: list[str] = []
    is_public: bool = True
    tree: Optional[TreeNode] = None


class ContentUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[list[str]] = None
    is_public: Optional[bool] = None
    tree: Optional[TreeNode] = None
