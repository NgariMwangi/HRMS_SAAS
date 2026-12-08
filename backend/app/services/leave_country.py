"""Resolve company leave policies by the country of an employee's branch."""
from decimal import Decimal
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Branch, LeaveType


def effective(row, country_id=None):
    if not hasattr(row,"country_rules"): return row
    rule = (row.country_rules or {}).get(str(country_id), {}) if country_id else {}
    values = {k:getattr(row,k) for k in ['id','company_id','name','days','accrued','accrual_per_month','day_basis','sort_order','created_at','updated_at']}
    values.update({k:v for k,v in rule.items() if k in values})
    for key in ['days','accrual_per_month']: values[key] = Decimal(str(values[key]))
    values.update(country_id=country_id, country_configured=bool(rule), enabled=rule.get('enabled',not row.country_specific))
    if country_id is None: values['enabled'] = True
    return SimpleNamespace(**values)


async def employee_country(session, employee):
    branch = await session.get(Branch,employee.branch_id)
    return branch.country_id if branch else None


async def for_employee(session, row, employee, require_enabled=False):
    resolved = effective(row, await employee_country(session,employee))
    if require_enabled and not resolved.enabled:
        raise HTTPException(400,'This leave type is not available in the employee\'s country')
    return resolved


async def validate_country(session, company_id, country_id):
    exists = await session.scalar(select(Branch.id).where(Branch.company_id==company_id,Branch.country_id==country_id).limit(1))
    if exists is None:
        raise HTTPException(400,'Choose a country with a branch in this company')


async def save_rule(session, row, country_id, payload):
    from app.api.routes.leave_types import shape_leave_amounts, require_day_basis
    await validate_country(session,row.company_id,country_id)
    await session.flush()
    row = await session.scalar(select(LeaveType).where(LeaveType.id==row.id).with_for_update().execution_options(populate_existing=True))
    current = effective(row,country_id)
    updates = payload.model_dump(exclude_unset=True)
    accrued = updates.get('accrued') if updates.get('accrued') is not None else current.accrued
    days,rate = shape_leave_amounts(accrued,updates.get('days',current.days),updates.get('accrual_per_month',current.accrual_per_month),rate_set='accrual_per_month' in updates)
    name = (updates.get('name') or current.name).strip()
    enabled = updates.get('enabled') if updates.get('enabled') is not None else current.enabled
    if row.country_specific and not current.country_configured and 'enabled' not in updates: enabled=True
    # Preserve the shared catalog identity; the displayed name is country-specific.
    for other in (await session.scalars(select(LeaveType).where(LeaveType.company_id==row.company_id,LeaveType.id!=row.id))).all():
        view=effective(other,country_id)
        if enabled and view.enabled and view.name.casefold()==name.casefold():
            raise HTTPException(409,'A leave type with this name is already available in this country')
    row.country_rules = {**(row.country_rules or {}),str(country_id):dict(name=name,days=str(days),accrued=accrued,
        accrual_per_month=str(rate),day_basis=require_day_basis(updates.get('day_basis') or current.day_basis),
        sort_order=updates.get('sort_order') if updates.get('sort_order') is not None else current.sort_order,enabled=enabled)}
    await session.flush()
    await session.refresh(row)
    return effective(row,country_id)
