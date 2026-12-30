import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import PasswordResetToken, PreVerification, User
from app.schemas import EmailIn, Message, ResetPasswordIn, SignupIn, TokenOut, UserOut, VerifyIn
from app.security import create_access_token, digest, hash_password, verify_password
from app.services.email import send_email
from app.services.rate_limit import limit

router = APIRouter(prefix="/auth", tags=["Authentication"])

MAX_CODE_ATTEMPTS = 5
# Checked when the account doesn't exist, so that both cases take as long.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _issue_code(pending: PreVerification, background: BackgroundTasks) -> None:
    minutes = get_settings().verification_code_minutes
    code = f"{secrets.randbelow(1_000_000):06d}"
    pending.code_hash = digest(f"{pending.email}:{code}")
    pending.attempts = 0
    pending.expires_at = _now() + timedelta(minutes=minutes)
    background.add_task(
        send_email,
        pending.email,
        "Verify your Attendify account",
        f"Hello {pending.name},\n\nYour verification code is: {code}\n\nIt expires in {minutes} minutes.\n",
    )


def _create_user(db: Session, name: str, prenom: str, email: str, password_hash: str) -> TokenOut:
    user = User(name=name, prenom=prenom, email=email, password_hash=password_hash, last_login=_now())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _bad_request("An account with this email already exists") from None
    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.post("/signup", response_model=TokenOut | Message)
def signup(data: SignupIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    limit(f"code:{data.email}", 5, 600)
    if db.scalar(select(User.user_id).where(User.email == data.email)):
        raise _bad_request("An account with this email already exists")
    if not get_settings().email_verification:
        return _create_user(db, data.name, data.prenom, data.email, hash_password(data.password))
    db.execute(delete(PreVerification).where(PreVerification.expires_at < _now()))
    pending = PreVerification(
        email=data.email, name=data.name, prenom=data.prenom, password_hash=hash_password(data.password)
    )
    _issue_code(pending, background)
    db.merge(pending)
    db.commit()
    return Message(message="Verification code sent")


@router.post("/resend-verification", response_model=Message)
def resend_verification(data: EmailIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    limit(f"code:{data.email}", 5, 600)
    pending = db.get(PreVerification, data.email)
    if pending:
        _issue_code(pending, background)
        db.commit()
    return Message(message="If a signup is waiting for this email, a new code has been sent")


@router.post("/verify", response_model=TokenOut)
def verify(data: VerifyIn, db: Session = Depends(get_db)):
    pending = db.get(PreVerification, data.email, with_for_update=True)
    if not pending or pending.expires_at < _now() or pending.attempts >= MAX_CODE_ATTEMPTS:
        raise _bad_request("This code has expired. Please request a new one.")
    if not secrets.compare_digest(pending.code_hash, digest(f"{data.email}:{data.verification_code}")):
        pending.attempts += 1
        db.commit()
        raise _bad_request("Incorrect verification code")
    db.delete(pending)
    return _create_user(db, pending.name, pending.prenom, pending.email, pending.password_hash)


@router.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    email = form.username.strip().lower()
    limit(f"login:{request.client.host if request.client else ''}:{email}", 10, 300)
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(form.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    user.last_login = _now()
    db.commit()
    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


def _send_reset_link(db: Session, email: str, background: BackgroundTasks) -> None:
    s = get_settings()
    user = db.scalar(select(User).where(User.email == email, User.is_active))
    if not user:
        return
    token = secrets.token_urlsafe(32)
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.user_id))
    db.add(
        PasswordResetToken(
            token_hash=digest(token),
            user_id=user.user_id,
            expires_at=_now() + timedelta(minutes=s.reset_token_minutes),
        )
    )
    db.commit()
    background.add_task(
        send_email,
        user.email,
        "Reset your Attendify password",
        f"Hello {user.name},\n\nOpen this link to choose a new password:\n"
        f"{s.public_url}/reset-password.html?token={token}\n\n"
        f"It expires in {s.reset_token_minutes} minutes. If you didn't ask for this, ignore this email.\n",
    )


@router.post("/request-password-reset", response_model=Message)
def request_password_reset(data: EmailIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    limit(f"reset:{data.email}", 5, 600)
    _send_reset_link(db, data.email, background)
    # Same answer either way: don't reveal who has an account.
    if not get_settings().smtp_server:
        return Message(message="This site can't send emails yet. Ask whoever runs it for your reset link.")
    return Message(message="If there is an account for this email, the link is on its way. Check your spam folder too.")


@router.post("/reset-password", response_model=Message)
def reset_password(data: ResetPasswordIn, db: Session = Depends(get_db)):
    user_id = db.scalar(
        delete(PasswordResetToken)
        .where(PasswordResetToken.token_hash == digest(data.token), PasswordResetToken.expires_at > _now())
        .returning(PasswordResetToken.user_id)
    )
    if user_id is None:
        raise _bad_request("This reset link is invalid or has expired")
    db.execute(
        update(User)
        .where(User.user_id == user_id)
        .values(password_hash=hash_password(data.new_password), token_version=User.token_version + 1)
    )
    db.commit()
    return Message(message="Password updated")
