from decimal import Decimal
import pytest
from tests.test_access import workspace, staff_login
from tests.test_reports import create, person
from tests.test_tenancy import _uganda, _kenya
from tests.test_platform import _admin_login


async def setup(client):
    w,owner=await workspace(client)
    ug=await _uganda();ke=await _kenya()
    branch=await create(client,owner,'/branches',dict(company_id=w['company']['id'],country_id=str(ug.id),name='Uganda',code='UG'))
    kenya=await person(client,owner,w,'KenyaCountry')
    uganda=await person(client,owner,w,'UgandaCountry',branch=branch['id'])
    leave=await create(client,owner,'/leave-types',dict(company_id=w['company']['id'],name='Annual',days=21,accrued=False))
    return w,owner,str(ke.id),str(ug.id),kenya,uganda,leave


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_country_rules_drive_balances_day_count_and_tracker(client):
    w,owner,ke,ug,kp,up,leave=await setup(client)
    updated=await client.patch('/leave-types/'+leave['id'],headers=owner,json=dict(country_id=ug,days=28,accrued=False,day_basis='CALENDAR'))
    assert updated.status_code==200,updated.text
    assert updated.json()['country_configured'] and updated.json()['days']=='28.00'
    for country,expected in [(ke,21),(ug,28)]:
        rows=await client.get('/leave-types',headers=owner,params=dict(company_id=w['company']['id'],country_id=country))
        assert Decimal(rows.json()[0]['days'])==expected
    for p,expected in [(kp,21),(up,28)]:
        b=await client.get('/leave-balances',headers=owner,params=dict(company_id=w['company']['id'],employee_id=p['id'],year=2026))
        assert b.status_code==200,b.text
        assert Decimal(b.json()[0]['entitled'])==expected
    for p,expected in [(kp,1),(up,3)]:
        r=await client.post('/leave-requests/hr',headers=owner,json=dict(employee_id=p['id'],leave_type_id=leave['id'],start_on='2026-03-06',end_on='2026-03-08',hr_action='APPROVE_NOW'))
        assert r.status_code==201,r.text
        assert Decimal(r.json()['days'])==expected
    tracker=await client.get('/reports/leave-tracker',headers=owner,params=dict(company_id=w['company']['id'],start_on='2026-01-01',end_on='2026-12-31'))
    assert tracker.status_code==200,tracker.text
    rows={r['id']:r for r in tracker.json()['rows']}
    assert rows[kp['id']][leave['id']+'_remaining']=='20.00'
    assert rows[up['id']][leave['id']+'_remaining']=='25.00'


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_country_only_types_availability_accrual_and_permissions(client):
    w,owner,ke,ug,kp,up,leave=await setup(client)
    cid=w['company']['id']
    local=await create(client,owner,'/leave-types',dict(company_id=cid,country_id=ug,name='Uganda special',days=5,accrued=False))
    for p,available in [(kp,False),(up,True)]:
        r=await client.get('/leave-types',headers=owner,params=dict(company_id=cid,employee_id=p['id']))
        assert r.status_code==200,r.text
        assert (local['id'] in {t['id'] for t in r.json()})==available
    wrong=await client.post('/leave-requests/hr',headers=owner,json=dict(employee_id=kp['id'],leave_type_id=local['id'],start_on='2026-03-02',end_on='2026-03-02',hr_action='APPROVE_NOW'))
    assert wrong.status_code==400
    disabled=await client.patch('/leave-types/'+local['id'],headers=owner,json=dict(country_id=ug,enabled=False))
    assert disabled.status_code==200 and disabled.json()['enabled'] is False
    r=await client.get('/leave-types',headers=owner,params=dict(company_id=cid,employee_id=up['id']))
    assert local['id'] not in {t['id'] for t in r.json()}
    annual=await client.patch('/leave-types/'+leave['id'],headers=owner,json=dict(country_id=ug,accrued=True,accrual_per_month=2))
    assert annual.status_code==200 and annual.json()['days']=='24.00'
    _,_,staff=await staff_login(client,owner,w,'CountryStaff')
    assert (await client.patch('/leave-types/'+leave['id'],headers=staff,json=dict(country_id=ug,days=90))).status_code==403
    foreign,foreign_owner=await workspace(client,'foreign-country@example.com')
    assert (await client.patch('/leave-types/'+leave['id'],headers=foreign_owner,json=dict(country_id=ug,days=90))).status_code==403
    other=await create(client,owner,'/companies',dict(name='Other country company'))
    assert (await client.post('/leave-types',headers=owner,json=dict(company_id=other['id'],country_id=ug,name='Invalid country',days=3))).status_code==400


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_platform_country_configuration_uses_same_rules(client):
    w,owner,ke,ug,kp,up,leave=await setup(client)
    admin=await _admin_login(client)
    base='/platform/tenants/'+w['tenant']['id']
    update=await client.patch(base+'/leave-types/'+leave['id'],headers=admin,json=dict(country_id=ug,days=30,accrued=False))
    assert update.status_code==200,update.text
    result=await client.get(base+'/leave-types',headers=admin,params=dict(company_id=w['company']['id'],country_id=ug))
    assert result.status_code==200 and result.json()[0]['days']=='30.00'
    balance=await client.get(base+'/leave-balances',headers=admin,params=dict(company_id=w['company']['id'],employee_id=up['id'],year=2026))
    assert balance.status_code==200 and Decimal(balance.json()[0]['entitled'])==30
