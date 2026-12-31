import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select, func
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import current_user_id
from ..models import User
from ..schemas import GroupOut, LoginRequest, RegisterRequest, UserOut, IssueRecovery, RedeemRecovery
from ..services import access, passwords, tokens, users
from ..services.push import Subscription

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_out(user, groups) -> UserOut:
    return UserOut(
        id=user.id,
        login=user.login,
        token=tokens.create_access_token(user),
        is_admin=bool(user.is_admin),
        admin_role=user.admin_role,
        groups=[GroupOut.model_validate(group) for group in groups],
    )


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    if request.client:
        return request.client.host
    return ""


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> UserOut:
    if users.find_by_login(session, payload.login) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Такой логин уже занят")

    try:
        user, group = users.create_with_group(
            session,
            payload.login,
            payload.password,
            user_agent=payload.user_agent or request.headers.get("user-agent", ""),
            ip=_client_ip(request),
        )
    except users.LoginTaken as error:
        raise HTTPException(status.HTTP_409_CONFLICT, "Такой логин уже занят") from error
    return _to_out(user, [group])


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> UserOut:
    user = users.find_by_login(session, payload.login)
    user_agent = payload.user_agent or request.headers.get("user-agent", "")
    ip = _client_ip(request)

    if user is None or not passwords.matches(payload.password, user.password):
        users.record_login_attempt(
            session,
            payload.login,
            is_success=False,
            user_agent=user_agent,
            ip=ip,
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль")

    users.record_login_attempt(
        session,
        payload.login,
        is_success=True,
        user_agent=user_agent,
        ip=ip,
    )
    groups = users.list_groups(session, user.id)
    access.start(session, groups)
    session.commit()
    return _to_out(user, groups)


@router.post("/recovery-code")
def recovery_code(payload: IssueRecovery, response: Response, user_id: int = Depends(current_user_id),
                  session: Session = Depends(get_session)):
    user = session.get(User, user_id, with_for_update=True)
    if not user or not passwords.matches(payload.password, user.password):
        raise HTTPException(403, "Проверьте текущий пароль")
    code = secrets.token_urlsafe(24)
    user.recovery_digest = passwords.recovery_digest(code)
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"code": code}


@router.post("/recover", status_code=204)
def recover(payload: RedeemRecovery, session: Session = Depends(get_session)) -> None:
    digest = passwords.recovery_digest(payload.code.strip())
    user = session.scalar(select(User).where(
        func.lower(func.trim(User.login)) == payload.login.strip().lower(),
        User.recovery_digest == digest).with_for_update())
    if user is None:
        raise HTTPException(400, "Проверьте логин и резервный код. Код можно использовать только один раз.")
    if not payload.new_password.strip():
        raise HTTPException(422, "Укажите новый пароль")
    user.password = passwords.encode(payload.new_password)
    user.recovery_digest = None
    user.session_version += 1
    session.execute(delete(Subscription).where(Subscription.user_id == user.id))
    session.commit()
