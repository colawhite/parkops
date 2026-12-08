"""Demo auth with two roles, enforced on the server.

Demo accounts are fine for a portfolio project. In production this module would be
replaced by SSO (OIDC): the IdP issues the token, and roles come from group claims.
"""

from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, Header, HTTPException, status

Role = Literal["staff", "supervisor"]


@dataclass(frozen=True)
class User:
    username: str
    role: Role


# Invented demo accounts. No passwords: the token is simply 'demo:<username>'.
DEMO_USERS: dict[str, User] = {
    "ava.staff": User("ava.staff", "staff"),
    "noah.staff": User("noah.staff", "staff"),
    "mira.super": User("mira.super", "supervisor"),
    "leo.super": User("leo.super", "supervisor"),
}


def current_user(authorization: str | None = Header(default=None)) -> User:
    """Accept 'Bearer demo:<username>'. Fine for a local portfolio demo; replace with SSO
    (verify an OIDC JWT, read the role from a group claim) before exposing this anywhere."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.removeprefix("Bearer ")
    if token.startswith("demo:") and (user := DEMO_USERS.get(token[5:])):
        return user
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")


def require_role(role: Role):
    """Dependency factory: Depends(require_role('supervisor'))."""

    def _check(user: User = Depends(current_user)) -> User:
        if user.role != role:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"{role} role required")
        return user

    return _check
