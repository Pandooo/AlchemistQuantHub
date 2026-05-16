from pathlib import Path
from typing import Optional, Literal

from web.backend.models.tree import ContentMeta, ContentDetail, ContentCreate, ContentUpdate, TreeNode, NodeType
from web.backend.models.chart import now_iso
from web.backend.storage.base import cache, read_json, write_json, new_id


def _content_dir(kind: str, content_id: str) -> Path:
    return cache(f"{kind}s/{content_id}")


def create_content(data: ContentCreate, author: str) -> ContentDetail:
    content_id = new_id()
    now = now_iso()
    meta = ContentMeta(
        id=content_id, content_kind=data.content_kind, title=data.title,
        author=author, description=data.description, tags=data.tags,
        is_public=data.is_public, created_at=now, updated_at=now,
    )
    tree = data.tree or TreeNode(type=NodeType.root, title=data.title)
    d = _content_dir(data.content_kind, content_id)
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / "meta.json", meta.model_dump())
    write_json(d / "tree.json", tree.model_dump())
    return ContentDetail(**meta.model_dump(), tree=tree)


def get_content(kind: str, content_id: str) -> Optional[ContentDetail]:
    d = _content_dir(kind, content_id)
    if not d.exists():
        return None
    meta = ContentMeta(**read_json(d / "meta.json"))
    tree = TreeNode(**read_json(d / "tree.json"))
    return ContentDetail(**meta.model_dump(), tree=tree)


def update_content(kind: str, content_id: str, data: ContentUpdate) -> Optional[ContentDetail]:
    d = _content_dir(kind, content_id)
    if not d.exists():
        return None
    meta = ContentMeta(**read_json(d / "meta.json"))
    updates = data.model_dump(exclude_none=True)
    for field in ["title", "description", "tags", "is_public"]:
        if field in updates:
            setattr(meta, field, updates[field])
    meta.updated_at = now_iso()
    write_json(d / "meta.json", meta.model_dump())
    if data.tree is not None:
        write_json(d / "tree.json", data.tree.model_dump())
    return get_content(kind, content_id)


def soft_delete_content(kind: str, content_id: str) -> bool:
    d = _content_dir(kind, content_id)
    if not d.exists():
        return False
    meta = ContentMeta(**read_json(d / "meta.json"))
    meta.is_deleted = True
    meta.deleted_at = now_iso()
    write_json(d / "meta.json", meta.model_dump())
    return True


def list_contents(kind: str, author: Optional[str] = None, deleted_only: bool = False) -> list[ContentMeta]:
    from web.backend.storage.base import list_ids
    results = []
    for cid in list_ids(f"{kind}s"):
        p = _content_dir(kind, cid) / "meta.json"
        if not p.exists():
            continue
        meta = ContentMeta(**read_json(p))
        if deleted_only and not meta.is_deleted:
            continue
        if not deleted_only and meta.is_deleted:
            continue
        if author and meta.author != author:
            continue
        results.append(meta)
    results.sort(key=lambda m: m.updated_at, reverse=True)
    return results
