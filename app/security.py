from typing import Optional
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash
from app.config import settings

_serializer = URLSafeTimedSerializer(settings.SECRET_KEY, salt="monalisa-optic-session")


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return check_password_hash(password_hash, password)


def create_session_token(user_id: int, role: str) -> str:
    return _serializer.dumps({"uid": user_id, "role": role})


def decode_session_token(token: str) -> Optional[dict]:
    if not token:
        return None
    try:
        data = _serializer.loads(token, max_age=settings.SESSION_MAX_AGE)
        if isinstance(data, dict) and data.get("role") in ("user", "admin") and "uid" in data:
            return data
        return None
    except (BadSignature, SignatureExpired):
        return None
