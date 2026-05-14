from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, Field
from enum import Enum
import uuid
from datetime import datetime, timezone


class ChartRenderType(str, Enum):
    highcharts = "highcharts"
    highstock = "highstock"
    anttable = "anttable"
    table = "table"


class ControllerFormType(str, Enum):
    input = "input"
    select = "select"
    multiSelect = "multiSelect"
    datePicker = "datePicker"
    dateRange = "dateRange"
    tree = "tree"
    treeSelect = "treeSelect"


class Controller(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    label: str
    form_type: ControllerFormType = ControllerFormType.select
    options_code: str = ""
    default_value: Any = None


class ChartMeta(BaseModel):
    id: str
    title: str
    author: str
    description: str = ""
    render_type: ChartRenderType = ChartRenderType.highcharts
    tags: list[str] = []
    is_public: bool = True
    created_at: str
    updated_at: str
    is_deleted: bool = False
    deleted_at: Optional[str] = None
    cover_url: Optional[str] = None


class ChartDetail(ChartMeta):
    source_code: str = ""
    visualization: str = ""
    controllers: list[Controller] = []


class ChartCreate(BaseModel):
    title: str
    description: str = ""
    render_type: ChartRenderType = ChartRenderType.highcharts
    source_code: str = ""
    visualization: str = ""
    controllers: list[Controller] = []
    tags: list[str] = []
    is_public: bool = True


class ChartUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    render_type: Optional[ChartRenderType] = None
    source_code: Optional[str] = None
    visualization: Optional[str] = None
    controllers: Optional[list[Controller]] = None
    tags: Optional[list[str]] = None
    is_public: Optional[bool] = None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
