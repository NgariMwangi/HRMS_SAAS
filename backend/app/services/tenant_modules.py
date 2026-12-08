"""Organisation agreements are enforced separately from user role permissions."""
from fastapi import HTTPException
from app.models import Tenant

CATALOG = [
    dict(key='documents',label='Documents',description='Company and employee document storage.'),
    dict(key='lifecycle',label='Employee lifecycle',description='Employment changes, transfers and lifecycle history.'),
    dict(key='leave',label='Leave',description='Applications, approvals, balances, country policies and holidays.'),
    dict(key='attendance',label='Attendance',description='Clocking and attendance registers.'),
    dict(key='payroll',label='Payroll',description='Salary configuration, payroll runs and employee payslips.'),
    dict(key='consultants',label='Consultants',description='Consultant records, fees and monthly pay.',requires=['payroll']),
    dict(key='overtime',label='Overtime',description='Overtime requests, approvals and payroll earnings.',requires=['payroll']),
    dict(key='payments',label='Payment history',description='Payment records and settlement tracking.',requires=['payroll']),
    dict(key='performance',label='Performance',description='Appraisals, goals, reviews and improvement plans.'),
    dict(key='recruitment',label='Recruitment',description='Jobs, candidates, interviews and offers.'),
    dict(key='reports',label='Reports',description='General reports and exports for enabled modules.'),
]
KEYS = frozenset(row['key'] for row in CATALOG)


def resolved(tenant):
    enabled = set(KEYS if tenant.enabled_modules is None else tenant.enabled_modules) & KEYS
    for row in CATALOG:
        if not set(row.get('requires',[])) <= enabled: enabled.discard(row['key'])
    return frozenset(enabled)


async def enabled_for(session,tenant_id):
    key=('tenant_modules',tenant_id)
    if key not in session.info:
        tenant=await session.get(Tenant,tenant_id)
        if tenant is None: raise HTTPException(403,'Organisation not found')
        session.info[key]=resolved(tenant)
    return session.info[key]


def filter_permissions(permissions,enabled):
    prefixes={'documents':'documents','lifecycle':'lifecycle','leave':'leave','attendance':'attendance',
              'payroll':'payroll','performance':'performance','recruitment':'recruitment','reports':'reports'}
    return frozenset(p for p in permissions if prefixes.get(p.split('.')[0]) is None or prefixes[p.split('.')[0]] in enabled)


def route_modules(path):
    """Return required modules, including specialised routes under shared prefixes."""
    parts=path.strip('/').split('/')
    first=parts[0]
    if first in {'leave-types','leave-balances','leave-requests','public-holidays'}: return {'leave'}
    if first in {'performance','appraisals'}: return {'performance'}
    if first in {'recruitment','attendance','lifecycle','documents','document-categories'}:
        return {'documents' if first=='document-categories' else first}
    if first in {'payroll','benefits','benefit-types','deductions','deduction-types','compensation','legacy-import'}: return {'payroll'}
    if first=='workforce':
        second=parts[1] if len(parts)>1 else ''
        return {'payroll', 'consultants' if second in {'consultants','consultant-pay'} else 'overtime' if second=='overtime' else 'payments' if second in {'payments','payment-targets','payable-targets'} else 'payroll'}
    if first=='reports':
        required={'reports'}
        kind=parts[1] if len(parts)>1 else ''
        if kind in {'payroll','attendance','leave','movement','leave-tracker'}:
            required.add({'movement':'lifecycle','leave-tracker':'leave'}.get(kind,kind))
        return required
    if first=='employees' and len(parts)>2:
        action=parts[2]
        if action in {'compensation','salary','pay-settings','benefits','deductions','benefit-payments'}: return {'payroll'}
        if action in {'documents','document-categories'}: return {'documents'}
        if action in {'lifecycle','events','transfer-company'}: return {'lifecycle'}
        if action in {'clock-device','unlock-clock','clock-reset'}: return {'attendance'}
    if first=='employee-portal' and len(parts)>1:
        second=parts[1]
        if second=='payslips': return {'payroll'}
        if second in {'attendance','documents','performance','recruitment'}: return {second}
        if second in {'appraisals','notifications','development','development-actions','improvement-plans','pips','goals'}: return {'performance'}
        if second in {'history','lifecycle'}: return {'lifecycle'}
        if second=='interviews': return {'recruitment'}
    return set()


async def enforce_route(session,tenant_id,path):
    missing=route_modules(path)-await enabled_for(session,tenant_id)
    if missing:
        raise HTTPException(403,'This module is not included in your organisation\'s agreement')
