"""FastAPI router. Mount with: app.include_router(history_router)"""
from __future__ import annotations

from typing import Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .questions import questions_for
from .service import HistoryService, RatingError, get_default_service

router = APIRouter(prefix="/history", tags=["history"])


def current_user_id(user_id: str = Query(..., description="Registered user id")) -> str:
    # NOTE: replace with your real auth dependency (token -> user id). This only checks registration.
    try:
        from src.services.profile_service import ProfileService
        if not ProfileService.default().is_registered(user_id):
            raise HTTPException(403, "history is available to registered users only")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "profile service unavailable")
    return user_id


def get_service() -> HistoryService:
    return get_default_service()


class RatingIn(BaseModel):
    day_number: int
    activity_idx: int
    answers: Dict[str, str]


class StartDateIn(BaseModel):
    start_date: str


_STATUS = {"not_found": 404, "no_start_date": 409, "not_yet": 409, "invalid_answers": 422, "profile_unavailable": 503}


def _raise(e: RatingError):
    raise HTTPException(_STATUS.get(e.code, 400), {"code": e.code, "message": str(e)})


@router.get("")
def list_history(uid: str = Depends(current_user_id), svc: HistoryService = Depends(get_service)):
    return svc.list_history(uid)


@router.get("/questions/{category}")
def get_questions(category: str):
    return questions_for(category)


@router.get("/suggestions")
def list_suggestions(uid: str = Depends(current_user_id), svc: HistoryService = Depends(get_service)):
    return svc.list_suggestions(uid)


@router.post("/suggestions/{sid}/accept")
def accept(sid: str, uid: str = Depends(current_user_id), svc: HistoryService = Depends(get_service)):
    try:
        return svc.accept_suggestion(uid, sid)
    except RatingError as e:
        _raise(e)


@router.post("/suggestions/{sid}/dismiss")
def dismiss(sid: str, uid: str = Depends(current_user_id), svc: HistoryService = Depends(get_service)):
    if not svc.dismiss_suggestion(uid, sid):
        raise HTTPException(404, "suggestion not found")
    return {"dismissed": True}


@router.get("/{history_id}")
def get_history(history_id: str, uid: str = Depends(current_user_id), svc: HistoryService = Depends(get_service)):
    h = svc.get_history(uid, history_id)
    if not h:
        raise HTTPException(404, "history entry not found")
    return h


@router.patch("/{history_id}/start-date")
def set_start_date(history_id: str, body: StartDateIn, uid: str = Depends(current_user_id),
                   svc: HistoryService = Depends(get_service)):
    try:
        ok = svc.set_start_date(uid, history_id, body.start_date)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not ok:
        raise HTTPException(404, "history entry not found")
    return {"updated": True}


@router.post("/{history_id}/ratings")
def rate(history_id: str, body: RatingIn, uid: str = Depends(current_user_id),
         svc: HistoryService = Depends(get_service)):
    try:
        return svc.submit_rating(uid, history_id, body.day_number, body.activity_idx, body.answers)
    except RatingError as e:
        _raise(e)
