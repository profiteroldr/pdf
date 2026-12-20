"""Klasörler, etiketler, arama ve uygulama ayarları."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import selectinload

from app.deps import DB, AdminUser, CurrentUser
from app.models import AppSetting, Document, Folder, Page, Tag
from app.ocr import available_languages
from app.routers.documents import _like, _with_covers, text_match_clause
from app.schemas import (
    FolderIn,
    FolderOut,
    FolderUpdate,
    SearchHit,
    SearchOut,
    SearchResult,
    SettingsOut,
    SettingsUpdate,
    TagIn,
    TagOut,
    TagUpdate,
)
from app.textsearch import highlight

router = APIRouter(tags=["Arşiv"])

DEFAULT_SETTINGS = {"app_name": "Kitap Tarama", "primary_color": "#2563EB"}


# ---------------------------------------------------------------- klasörler


@router.get("/folders", response_model=list[FolderOut])
def list_folders(_: CurrentUser, db: DB) -> list[FolderOut]:
    counts = dict(
        db.execute(
            select(Document.folder_id, func.count()).where(Document.folder_id.is_not(None)).group_by(Document.folder_id)
        ).all()
    )
    folders = db.scalars(select(Folder).order_by(func.lower(Folder.name)))
    return [
        FolderOut(id=f.id, name=f.name, parent_id=f.parent_id, document_count=counts.get(f.id, 0))
        for f in folders
    ]


def _check_parent(db: DB, folder_id: uuid.UUID | None, parent_id: uuid.UUID | None) -> None:
    if parent_id is None:
        return
    parent = db.get(Folder, parent_id)
    if parent is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Üst klasör bulunamadı.")
    # Bir klasör kendi alt klasörünün içine taşınamaz.
    node = parent
    while node is not None:
        if node.id == folder_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Klasör kendi içine taşınamaz.")
        node = node.parent


@router.post("/folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
def create_folder(data: FolderIn, user: CurrentUser, db: DB) -> FolderOut:
    _check_parent(db, None, data.parent_id)
    folder = Folder(name=data.name.strip(), parent_id=data.parent_id, created_by_id=user.id)
    db.add(folder)
    db.commit()
    return FolderOut(id=folder.id, name=folder.name, parent_id=folder.parent_id)


@router.patch("/folders/{folder_id}", response_model=FolderOut)
def update_folder(folder_id: uuid.UUID, data: FolderUpdate, _: CurrentUser, db: DB) -> FolderOut:
    folder = db.get(Folder, folder_id)
    if folder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Klasör bulunamadı.")
    if data.name is not None:
        folder.name = data.name.strip()
    if "parent_id" in data.model_fields_set:
        _check_parent(db, folder.id, data.parent_id)
        folder.parent_id = data.parent_id
    db.commit()
    return FolderOut(id=folder.id, name=folder.name, parent_id=folder.parent_id)


@router.delete("/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_folder(folder_id: uuid.UUID, _: CurrentUser, db: DB) -> Response:
    """Klasör ve alt klasörleri silinir; içlerindeki belgeler silinmez, klasörsüz kalır."""
    folder = db.get(Folder, folder_id)
    if folder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Klasör bulunamadı.")
    db.delete(folder)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- etiketler


@router.get("/tags", response_model=list[TagOut])
def list_tags(_: CurrentUser, db: DB) -> list[Tag]:
    return list(db.scalars(select(Tag).order_by(func.lower(Tag.name))))


@router.post("/tags", response_model=TagOut, status_code=status.HTTP_201_CREATED)
def create_tag(data: TagIn, _: CurrentUser, db: DB) -> Tag:
    name = data.name.strip()
    if db.scalar(select(Tag.id).where(func.lower(Tag.name) == name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu adla bir etiket var.")
    tag = Tag(name=name, color=data.color)
    db.add(tag)
    db.commit()
    return tag


@router.patch("/tags/{tag_id}", response_model=TagOut)
def update_tag(tag_id: uuid.UUID, data: TagUpdate, _: CurrentUser, db: DB) -> Tag:
    tag = db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Etiket bulunamadı.")
    if data.name is not None:
        name = data.name.strip()
        clash = db.scalar(select(Tag.id).where(func.lower(Tag.name) == name.lower(), Tag.id != tag.id))
        if clash:
            raise HTTPException(status.HTTP_409_CONFLICT, "Bu adla bir etiket var.")
        tag.name = name
    if data.color is not None:
        tag.color = data.color
    db.commit()
    return tag


@router.delete("/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(tag_id: uuid.UUID, _: CurrentUser, db: DB) -> Response:
    tag = db.get(Tag, tag_id)
    if tag is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Etiket bulunamadı.")
    db.delete(tag)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- arama


@router.get("/search", response_model=SearchOut)
def search(
    _: CurrentUser,
    db: DB,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchOut:
    """Sayfa metinlerinde ve başlıklarda arar; eşleşen sayfaları vurgulanmış parçalarla döner.

    Türkçe kök bulma vardır ("kitapları" araması "kitap"ı da bulur). Tırnak içinde
    kelime öbeği, başında eksi ile hariç tutma desteklenir: "eski şehir" -istanbul
    """
    q = q.strip()
    match, tsquery = text_match_clause(q)
    rank = func.ts_rank(func.to_tsvector("turkish", func.coalesce(Page.search_text, "")), tsquery)
    page_hits = (
        select(Page.document_id, Page.id, Page.position, Page.ocr_text, rank.label("rank"))
        .where(match)
        .subquery()
    )
    title_docs = select(Document.id).where(Document.title.ilike(_like(q), escape="\\"))
    doc_ids_stmt = (
        select(Document.id, func.coalesce(func.max(page_hits.c.rank), 0).label("score"))
        .outerjoin(page_hits, page_hits.c.document_id == Document.id)
        .where(or_(page_hits.c.id.is_not(None), Document.id.in_(title_docs)))
        .group_by(Document.id)
    )
    total = db.scalar(select(func.count()).select_from(doc_ids_stmt.subquery())) or 0
    ranked = db.execute(
        doc_ids_stmt.order_by(literal_column("score").desc(), Document.id).limit(limit).offset(offset)
    ).all()
    ids = [r[0] for r in ranked]
    if not ids:
        return SearchOut(items=[], total=total)

    docs = {d.id: d for d in db.scalars(select(Document).where(Document.id.in_(ids)).options(selectinload(Document.tags)))}
    outs = {d.id: d for d in _with_covers(db, list(docs.values()))}
    headline = func.ts_headline(
        "turkish",
        # Şapkalı harfler aramada şapkasız kabul edildiği için vurgulama da öyle yapılır.
        func.translate(func.coalesce(Page.ocr_text, ""), "âîûÂÎÛ", "aiuAIU"),
        tsquery,
        "MaxFragments=2, MaxWords=18, MinWords=6, StartSel=«, StopSel=», FragmentDelimiter= … ",
    )
    hits_rows = db.execute(
        select(Page.document_id, Page.id, Page.position, headline, Page.ocr_text)
        .where(Page.document_id.in_(ids), match)
        .order_by(Page.document_id, Page.position)
    ).all()
    hits: dict[uuid.UUID, list[SearchHit]] = {}
    for doc_id, page_id, position, snippet, full_text in hits_rows:
        bucket = hits.setdefault(doc_id, [])
        if len(bucket) < 5:
            if "«" not in snippet:
                snippet = highlight(full_text or "", q) or snippet
            bucket.append(SearchHit(page_id=page_id, position=position, snippet=" ".join(snippet.split())))
    low = q.lower()
    items = [
        SearchResult(document=outs[i], hits=hits.get(i, []), title_match=low in docs[i].title.lower())
        for i in ids
    ]
    return SearchOut(items=items, total=total)


# ---------------------------------------------------------------- ayarlar


def _settings(db: DB) -> dict:
    values = dict(DEFAULT_SETTINGS)
    for row in db.scalars(select(AppSetting).where(AppSetting.key.in_(DEFAULT_SETTINGS))):
        values[row.key] = row.value
    return values


@router.get("/settings", response_model=SettingsOut)
def get_settings_public(db: DB) -> SettingsOut:
    """Giriş ekranı da kullandığı için oturum gerektirmez (gizli bilgi içermez)."""
    return SettingsOut(**_settings(db), ocr_languages=available_languages())


@router.put("/settings", response_model=SettingsOut)
def update_settings(data: SettingsUpdate, _: AdminUser, db: DB) -> SettingsOut:
    for key, value in data.model_dump(exclude_none=True).items():
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return SettingsOut(**_settings(db), ocr_languages=available_languages())
