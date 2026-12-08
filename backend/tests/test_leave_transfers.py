from datetime import date
from decimal import Decimal
from uuid import UUID
import pytest
from sqlalchemy import select
from app.db.session import get_session_maker
from app.models import Employee, LeaveBalance, LeaveType
from app.services.leave_balances import balance_for
from tests.test_access import workspace, staff_login
from tests.test_employee_transfers import destination
from tests.test_leave_requests import _leave_type


async def balances(client, owner, employee):
    response = await client.get('/leave-balances', headers=owner, params=dict(employee_id=employee['id'], year=2026))
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_annual_allowance_granted_upfront_is_not_granted_again_as_monthly_accrual(client):
    w, owner = await workspace(client)
    person, _, _ = await staff_login(client, owner, w, 'CarryUpfront')
    annual = await _leave_type(client, owner, w['company']['id'], basis='CALENDAR')
    await client.patch('/leave-types/'+annual['id'], headers=owner, json=dict(accrued=False, days=21))
    request = await client.post('/leave-requests/hr', headers=owner, json=dict(employee_id=person['id'], leave_type_id=annual['id'], start_on='2026-05-01', end_on='2026-05-03', hr_action='APPROVE_NOW'))
    assert request.status_code == 201, request.text
    company, branch = await destination(client, owner, w)
    target = (await client.get('/leave-types', headers=owner, params=dict(company_id=company['id']))).json()[0]
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=dict(company_id=company['id'], branch_id=branch['id'], effective_on='2026-06-15'))
    assert response.status_code == 200, response.text
    moved = response.json()
    async with get_session_maker()() as session:
        employee = await session.get(Employee, UUID(moved['id']))
        policy = await session.get(LeaveType, UUID(target['id']))
        for as_of in [date(2026,6,15), date(2026,12,31)]:
            balance = await balance_for(session, employee, policy, 2026, as_of)
            assert balance.remaining == Decimal('18.00')
    third = (await client.post('/companies', headers=owner, json=dict(name='Third upfront company'))).json()
    third_branch = (await client.post('/branches', headers=owner, json=dict(company_id=third['id'], country_id=branch['country_id'], name='Third', code='THIRD'))).json()
    third_type = await _leave_type(client, owner, third['id'])
    again = await client.post(f"/employees/{moved['id']}/transfer-company", headers=owner, json=dict(company_id=third['id'], branch_id=third_branch['id'], effective_on='2026-06-15'))
    assert again.status_code == 200, again.text
    async with get_session_maker()() as session:
        employee = await session.get(Employee, UUID(again.json()['id']))
        policy = await session.get(LeaveType, UUID(third_type['id']))
        balance = await balance_for(session, employee, policy, 2026, date(2026,12,31))
        assert balance.remaining == Decimal('18.00')


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_remaining_fractional_leave_carries_without_duplicate_entitlement_and_can_be_used(client):
    w, owner = await workspace(client)
    person, _, staff = await staff_login(client, owner, w, 'CarryFraction')
    annual = await _leave_type(client, owner, w['company']['id'], basis='CALENDAR')
    await client.patch('/leave-types/'+annual['id'], headers=owner, json=dict(accrued=False, days=21))
    used = await client.post('/leave-requests/hr', headers=owner, json=dict(employee_id=person['id'], leave_type_id=annual['id'], start_on='2026-05-01', end_on='2026-05-03', hr_action='APPROVE_NOW'))
    assert used.status_code == 201, used.text
    quarter = await client.post('/leave-requests/hr', headers=owner, json=dict(employee_id=person['id'], leave_type_id=annual['id'], start_on='2026-05-04', end_on='2026-05-04', duration='QUARTER_DAY', hr_action='APPROVE_NOW'))
    assert quarter.status_code == 201, quarter.text
    await client.patch('/leave-balances', headers=owner, json=dict(employee_id=person['id'], leave_type_id=annual['id'], year=2026, extra_days='1.50'))
    company, branch = await destination(client, owner, w)
    target = (await client.get('/leave-types', headers=owner, params=dict(company_id=company['id']))).json()[0]
    changed = await client.patch('/leave-types/'+target['id'], headers=owner, json=dict(country_id=branch['country_id'], accrued=False, days=28, day_basis='CALENDAR'))
    assert changed.status_code == 200, changed.text
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=dict(company_id=company['id'], branch_id=branch['id'], effective_on='2026-06-15'))
    assert response.status_code == 200, response.text
    moved = response.json()
    row = (await balances(client, owner, moved))[0]
    assert Decimal(row['transferred']) == Decimal('19.25')
    assert Decimal(row['entitled']) == 0 and Decimal(row['remaining']) == Decimal('19.25')
    assert Decimal(row['extra']) == 0 and Decimal(row['used']) == 0
    assert (await client.get('/employee-portal/me', headers=staff)).json()['employee']['id'] == moved['id']
    staff_balance = await client.get('/leave-balances', headers=staff, params=dict(employee_id=moved['id'], year=2026))
    assert Decimal(staff_balance.json()[0]['remaining']) == Decimal('19.25')
    blocked = await client.post('/leave-requests/hr', headers=owner, json=dict(employee_id=moved['id'], leave_type_id=target['id'], start_on='2026-06-16', end_on='2026-07-05', hr_action='APPROVE_NOW'))
    assert blocked.status_code == 400, blocked.text
    request = await client.post('/leave-requests/hr', headers=owner, json=dict(employee_id=moved['id'], leave_type_id=target['id'], start_on='2026-06-16', end_on='2026-06-16', hr_action='APPROVE_NOW'))
    assert request.status_code == 201, request.text
    adjusted = await client.patch('/leave-balances', headers=owner, json=dict(employee_id=moved['id'], leave_type_id=target['id'], year=2026, extra_days='2.50'))
    assert adjusted.status_code == 200, adjusted.text
    assert Decimal(adjusted.json()['transferred']) == Decimal('19.25')
    assert Decimal(adjusted.json()['remaining']) == Decimal('20.75')
    report = await client.get('/reports/leave-tracker', headers=owner, params=dict(company_id=company['id'], start_on='2026-01-01', end_on='2026-12-31'))
    assert report.status_code == 200, report.text
    assert Decimal(report.json()['rows'][0][target['id']+'_remaining']) == Decimal('20.75')
    old = (await balances(client, owner, person))[0]
    assert Decimal(old['used']) == Decimal('3.25')
    assert Decimal(old['remaining']) == Decimal('19.25')


@pytest.mark.usefixtures('clean_tenant_tables')
@pytest.mark.parametrize('joined, initial', [('2026-01-15', '7.00'), ('2026-05-15', '0.00')])
async def test_accrual_continues_on_original_schedule_and_repeated_same_day_transfer_does_not_lose_balance(client, joined, initial):
    w, owner = await workspace(client)
    person, _, _ = await staff_login(client, owner, w, 'CarryAccrual')
    await client.patch(f"/employees/{person['id']}", headers=owner, json=dict(date_joined=joined))
    annual = await _leave_type(client, owner, w['company']['id'])
    company, branch = await destination(client, owner, w)
    target = (await client.get('/leave-types', headers=owner, params=dict(company_id=company['id']))).json()[0]
    await client.patch('/leave-types/'+target['id'], headers=owner, json=dict(accrued=True, days=24, accrual_per_month=2))
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=dict(company_id=company['id'], branch_id=branch['id'], effective_on='2026-05-16'))
    assert response.status_code == 200, response.text
    moved = response.json()
    async with get_session_maker()() as session:
        original = await session.get(Employee, UUID(person['id']))
        current = await session.get(Employee, UUID(moved['id']))
        source_type = await session.get(LeaveType, UUID(annual['id']))
        target_type = await session.get(LeaveType, UUID(target['id']))
        before = await balance_for(session, original, source_type, 2026, date(2026,5,15))
        opening = await balance_for(session, current, target_type, 2026, date(2026,5,16))
        later = await balance_for(session, current, target_type, 2026, date(2026,6,14))
        assert opening.remaining == before.remaining == Decimal(initial)
        assert later.remaining == Decimal(initial) + Decimal('2.00')
        frozen = await balance_for(session, original, source_type, 2026, date(2026,12,31))
        assert frozen.remaining == before.remaining
    third = (await client.post('/companies', headers=owner, json=dict(name='Third leave company'))).json()
    third_branch = (await client.post('/branches', headers=owner, json=dict(company_id=third['id'], country_id=branch['country_id'], name='Third', code='THIRD'))).json()
    third_type = await _leave_type(client, owner, third['id'])
    again = await client.post(f"/employees/{moved['id']}/transfer-company", headers=owner, json=dict(company_id=third['id'], branch_id=third_branch['id'], effective_on='2026-05-16'))
    assert again.status_code == 200, again.text
    async with get_session_maker()() as session:
        current = await session.get(Employee, UUID(again.json()['id']))
        policy = await session.get(LeaveType, UUID(third_type['id']))
        opening = await balance_for(session, current, policy, 2026, date(2026,5,16))
        later = await balance_for(session, current, policy, 2026, date(2026,6,14))
        next_year = await balance_for(session, current, policy, 2027, date(2027,12,31))
        assert opening.remaining == Decimal(initial)
        assert later.remaining == Decimal(initial) + Decimal('1.75')
        assert next_year.remaining == Decimal('21.00')


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_missing_destination_policy_rolls_back_transfer_and_negative_balance_is_not_forgiven(client):
    w, owner = await workspace(client)
    person, _, _ = await staff_login(client, owner, w, 'CarryMissing')
    leave = await _leave_type(client, owner, w['company']['id'], name='Special leave')
    await client.patch('/leave-types/'+leave['id'], headers=owner, json=dict(accrued=False, days=5))
    await client.patch('/leave-balances', headers=owner, json=dict(employee_id=person['id'], leave_type_id=leave['id'], year=2026, extra_days=-6))
    company, branch = await destination(client, owner, w)
    body = dict(company_id=company['id'], branch_id=branch['id'], effective_on='2026-06-15')
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=body)
    assert response.status_code == 400 and 'matching leave type' in response.json()['detail'], response.text
    assert (await client.get(f"/employees/{person['id']}", headers=owner)).json()['status'] == 'ACTIVE'
    assert (await client.get('/employees', headers=owner, params=dict(company_id=company['id']))).json() == []
    target = await _leave_type(client, owner, company['id'], name='Special leave')
    await client.patch('/leave-types/'+target['id'], headers=owner, json=dict(country_id=branch['country_id'], enabled=False))
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=body)
    assert response.status_code == 400 and 'matching leave type' in response.json()['detail'], response.text
    await client.patch('/leave-types/'+target['id'], headers=owner, json=dict(country_id=branch['country_id'], enabled=True, accrued=False, days=0))
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=body)
    assert response.status_code == 400 and 'unlimited' in response.json()['detail'], response.text
    await client.patch('/leave-types/'+target['id'], headers=owner, json=dict(country_id=branch['country_id'], accrued=False, days=5))
    response = await client.post(f"/employees/{person['id']}/transfer-company", headers=owner, json=body)
    assert response.status_code == 200, response.text
    rows = await balances(client, owner, response.json())
    held = next(row for row in rows if row['leave_type_id'] == target['id'])
    assert Decimal(held['transferred']) == -1
    assert Decimal(held['remaining']) == -1
    async with get_session_maker()() as session:
        accounts = (await session.scalars(select(LeaveBalance).where(LeaveBalance.employee_id == UUID(response.json()['id'])))).all()
        assert len(accounts) == 1
