import pytest
from tests.test_access import workspace, staff_login
from tests.test_platform import _admin_login
from tests.test_leave_requests import _leave_type


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_platform_agreement_overrides_owner_and_employee_access_and_restores_data(client):
    w,owner=await workspace(client)
    employee,_,staff=await staff_login(client,owner,w,'ModuleEmployee')
    leave=await _leave_type(client,owner,w['company']['id'])
    admin=await _admin_login(client)
    path=f"/platform/tenants/{w['tenant']['id']}/module-access"
    before=await client.get(path,headers=admin)
    assert before.status_code==200 and len(before.json()['enabled_modules'])==11
    assert (await client.put(path,headers=owner,json={'enabled_modules':[]})).status_code==403
    save=await client.put(path,headers=admin,json={'enabled_modules':['leave']})
    assert save.status_code==200,save.text
    access=(await client.get('/access/me',headers=owner)).json()
    assert access['role']=='OWNER' and access['enabled_modules']==['leave']
    assert 'leave.manage' in access['permissions'] and 'payroll.manage' not in access['permissions']
    for headers in [owner,staff]:
        for url in ['/attendance','/payroll/runs','/reports/leave-tracker/export','/reports/leave-tracker/pdf','/documents','/performance/notifications','/performance/simple/reviews','/recruitment/workspace']:
            r=await client.get(url,headers=headers,params={'company_id':w['company']['id']})
            assert r.status_code==403,(url,r.text)
    assert (await client.get('/employee-portal/me',headers=staff)).status_code==200
    assert (await client.get('/employee-portal/payslips',headers=staff)).status_code==403
    assert (await client.get('/leave-types',headers=owner,params={'company_id':w['company']['id']})).status_code==200
    assert (await client.post('/payroll/runs',headers=owner,json=dict(company_id=w['company']['id'],branch_id=w['branch']['id'],period_start='2026-03-01',period_end='2026-03-31'))).status_code==403
    dashboard=await client.get('/employees/dashboard',headers=owner,params={'company_id':w['company']['id']})
    assert dashboard.status_code==200,dashboard.text
    assert dashboard.json()['payroll'] is None and dashboard.json()['pending']['overtime'] is None
    all_modules=before.json()['enabled_modules']
    restored=await client.put(path,headers=admin,json={'enabled_modules':all_modules})
    assert restored.status_code==200
    types=await client.get('/leave-types',headers=owner,params={'company_id':w['company']['id']})
    assert any(t['id']==leave['id'] for t in types.json())
    assert (await client.get('/access/me',headers=staff)).json()['employee_id']==employee['id']


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_modules_validate_dependencies_isolate_organisations_and_gate_report_sources(client):
    w,owner=await workspace(client)
    other,other_owner=await workspace(client,'other-module-owner@example.com')
    admin=await _admin_login(client)
    path=f"/platform/tenants/{w['tenant']['id']}/module-access"
    assert (await client.put(path,headers=admin,json={'enabled_modules':['unknown']})).status_code==400
    assert (await client.put(path,headers=admin,json={'enabled_modules':['overtime']})).status_code==400
    assert (await client.put(path,headers=admin,json={'enabled_modules':['reports','payroll']})).status_code==200
    params={'company_id':w['company']['id'],'month':'2026-03-01'}
    for part in ['consultants','consultant-pay','overtime','payments','payment-targets']:
        assert (await client.get('/workforce/'+part,headers=owner,params=params)).status_code==403
    assert (await client.get('/workforce/currencies',headers=owner)).status_code==200
    assert (await client.get('/reports/headcount',headers=owner,params=params)).status_code==200
    assert (await client.get('/reports/leave-tracker/xlsx',headers=owner,params=params)).status_code==403
    catalog=(await client.get('/reports/catalog',headers=owner,params=params)).json()
    assert {r['key'] for r in catalog['reports']}=={'headcount','payroll'}
    other_access=(await client.get('/access/me',headers=other_owner)).json()
    assert len(other_access['enabled_modules'])==11 and 'leave.manage' in other_access['permissions']
    assert (await client.get(f"/platform/tenants/{other['tenant']['id']}/module-access",headers=owner)).status_code==403
    # Platform oversight remains available to the administrator when a module is disabled.
    result=await client.get(f"/platform/tenants/{w['tenant']['id']}/reports/leave",headers=admin,params=params)
    assert result.status_code==200,result.text


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_core_only_agreement_preserves_workspace_and_authentication(client):
    w,owner=await workspace(client)
    admin=await _admin_login(client)
    path=f"/platform/tenants/{w['tenant']['id']}/module-access"
    assert (await client.put(path,headers=admin,json={'enabled_modules':[]})).status_code==200
    me=await client.get('/access/me',headers=owner)
    assert me.status_code==200 and me.json()['enabled_modules']==[]
    for url in ['/auth/me','/companies','/branches','/employees']:
        assert (await client.get(url,headers=owner)).status_code==200
    assert (await client.get('/leave-types',headers=owner)).status_code==403

