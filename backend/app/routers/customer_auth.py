from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, Field

from ..errors import ApiError
from ..toc_auth import EmailAction
from ..toc_readiness import evaluate_toc_readiness


router = APIRouter(prefix="/api/customer/auth", tags=["ToC 账户认证"])


class Credentials(BaseModel):
    email: str
    password: str


class EmailRequest(BaseModel):
    email: str


class EmailVerificationCode(BaseModel):
    email: str
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TokenRequest(BaseModel):
    token: str


class PasswordReset(TokenRequest):
    newPassword: str


def _require_ready(request: Request) -> None:
    readiness = evaluate_toc_readiness(request.app.state.settings, request.app.state.database)
    if not readiness.ready:
        raise ApiError("ToC 工作台暂不可用", 503, "toc_workbench_unavailable")


def _queue_action(request: Request, background_tasks: BackgroundTasks, action: EmailAction | None) -> None:
    if action is not None:
        background_tasks.add_task(request.app.state.toc_email_sender.send_action_link, action)


def _authenticated_customer_response(request: Request, response: Response, session: dict[str, object]) -> dict[str, object]:
    settings = request.app.state.settings
    response.set_cookie(
        key="toc_session",
        value=str(session["sessionToken"]),
        max_age=settings.toc_session_absolute_seconds,
        path="/",
        secure=settings.toc_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        key="toc_csrf",
        value=str(session["csrfToken"]),
        max_age=settings.toc_session_absolute_seconds,
        path="/",
        secure=settings.toc_cookie_secure,
        httponly=False,
        samesite="lax",
    )
    return {
        "authenticated": True,
        "account": session["account"],
        "csrfToken": session["csrfToken"],
        "absoluteExpiresAt": session["absoluteExpiresAt"],
    }


@router.post("/register", status_code=202)
def register(
    payload: Credentials,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, object]:
    _require_ready(request)
    action = request.app.state.toc_auth.register(payload.email, payload.password)
    _queue_action(request, background_tasks, action)
    return {
        "message": "如果该邮箱可以注册，验证码将发送至该邮箱。请检查收件箱和垃圾邮件。",
        "resendAfterSeconds": 60,
    }


@router.post("/verify-email")
def verify_email(payload: TokenRequest, request: Request, response: Response) -> dict[str, object]:
    _require_ready(request)
    session = request.app.state.toc_auth.verify_email(payload.token)
    return _authenticated_customer_response(request, response, session)


@router.post("/verify-email-code")
def verify_email_code(
    payload: EmailVerificationCode,
    request: Request,
    response: Response,
) -> dict[str, object]:
    _require_ready(request)
    session = request.app.state.toc_auth.verify_email_code(payload.email, payload.code)
    return _authenticated_customer_response(request, response, session)


@router.post("/resend-verification", status_code=202)
def resend_verification(
    payload: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, object]:
    _require_ready(request)
    action = request.app.state.toc_auth.resend_verification(payload.email)
    _queue_action(request, background_tasks, action)
    return {
        "message": "如果该邮箱需要验证且未超过发送频率限制，新验证码将发送至该邮箱。请检查收件箱和垃圾邮件。",
        "resendAfterSeconds": 60,
    }


@router.post("/login")
def login(payload: Credentials, request: Request, response: Response) -> dict[str, object]:
    _require_ready(request)
    session = request.app.state.toc_auth.login(payload.email, payload.password)
    return _authenticated_customer_response(request, response, session)


@router.get("/session")
def current_session(request: Request) -> dict[str, object]:
    principal = request.state.toc_principal
    csrf_token = request.cookies.get("toc_csrf")
    if not request.app.state.toc_auth.csrf_token_matches(principal, csrf_token, csrf_token):
        raise ApiError("客户会话无效或已过期", 401, "customer_session_required")
    return {
        "authenticated": True,
        "account": {"id": principal.account_id, "email": principal.email},
        "csrfToken": csrf_token,
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    principal = request.state.toc_principal
    request.app.state.toc_auth.revoke_session(principal.session_id)
    secure = request.app.state.settings.toc_cookie_secure
    response.delete_cookie("toc_session", path="/", secure=secure, httponly=True, samesite="lax")
    response.delete_cookie("toc_csrf", path="/", secure=secure, httponly=False, samesite="lax")
    return {"message": "已退出工作台"}


@router.post("/password-reset/request", status_code=202)
def request_password_reset(
    payload: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    _require_ready(request)
    action = request.app.state.toc_auth.request_password_reset(payload.email)
    _queue_action(request, background_tasks, action)
    return {"message": "如果该邮箱对应有效账户，密码重置邮件将发送至该邮箱"}


@router.post("/password-reset/complete")
def complete_password_reset(payload: PasswordReset, request: Request) -> dict[str, str]:
    _require_ready(request)
    request.app.state.toc_auth.reset_password(payload.token, payload.newPassword)
    return {"message": "密码已重置，请使用新密码登录"}
