import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_admin, get_platform_db
from app.models import Tenant
from app.services.tenant_modules import CATALOG, KEYS, resolved

router=APIRouter(prefix='/platform/tenants/{tenant_id}/module-access',tags=['organisation module access'],dependencies=[Depends(get_current_admin)])


class ModuleAccessWrite(BaseModel):
    enabled_modules: list[str] = Field(max_length=50)


async def organisation(session,tenant_id):
    row=await session.get(Tenant,tenant_id)
    if row is None: raise HTTPException(404,'Organisation not found')
    return row


@router.get('')
async def get_module_access(tenant_id: uuid.UUID,session: AsyncSession=Depends(get_platform_db)):
    row=await organisation(session,tenant_id)
    return dict(modules=CATALOG,enabled_modules=sorted(resolved(row)))


@router.put('')
async def save_module_access(tenant_id: uuid.UUID,payload: ModuleAccessWrite,session: AsyncSession=Depends(get_platform_db)):
    row=await organisation(session,tenant_id)
    enabled=set(payload.enabled_modules)
    if enabled-KEYS: raise HTTPException(400,'Unknown module: '+', '.join(sorted(enabled-KEYS)))
    for module in CATALOG:
        if module['key'] in enabled and not set(module.get('requires',[]))<=enabled:
            raise HTTPException(400,module['label']+' requires Payroll')
    row.enabled_modules=sorted(enabled)
    await session.flush()
    session.info.pop(('tenant_modules',tenant_id),None)
    return dict(modules=CATALOG,enabled_modules=sorted(resolved(row)))
