"""Read-only family forecasts. No inventory or shopping side effects."""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import require_group_member
from ..services.insights import MOSCOW
from ..services.predictions import predictions
from .family import no_store

router = APIRouter(prefix="/api/groups/{group_id}", tags=["predictions"],
                   dependencies=[Depends(require_group_member), Depends(no_store)])


@router.get("/predictions")
def family_predictions(group_id: int, session: Session = Depends(get_session)):
    """Оценка по зафиксированным событиям семьи, не срок годности и не заказ."""
    return predictions(session, group_id, datetime.now(MOSCOW).date())
