from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_session
from app.services import password_reset as service

router = APIRouter(prefix='/auth/password-reset', tags=['password recovery'])


class ResetRequest(BaseModel):
    email: EmailStr
    account_type: Literal['tenant', 'platform'] = 'tenant'


class ResetConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=72)
    account_type: Literal['tenant', 'platform'] = 'tenant'

    @field_validator('new_password')
    @classmethod
    def password_bytes(cls, value):
        if len(value.encode('utf-8')) > 72:
            raise ValueError('Password must be no more than 72 UTF-8 bytes')
        return value


@router.post('/request')
async def request_reset(payload: ResetRequest, request: Request, response: Response, tasks: BackgroundTasks):
    service.email_settings()
    # Middleware has already verified the hostname and attached its company scope.
    host = request.url.hostname or ''
    origin = str(request.base_url).rstrip('/') if host in {'localhost', '127.0.0.1', '::1', 'test'} else f'https://{host}'
    response.headers['Cache-Control'] = 'no-store'
    tasks.add_task(service.deliver, request, str(payload.email), origin, payload.account_type)
    return dict(message=service.MESSAGE)


@router.post('/confirm')
async def confirm_reset(payload: ResetConfirm, request: Request, response: Response, session: AsyncSession = Depends(get_session)):
    await service.reset(request, session, payload.token, payload.new_password, payload.account_type)
    response.headers['Cache-Control'] = 'no-store'
    return dict(message='Your password has been reset. Sign in with your new password.')
