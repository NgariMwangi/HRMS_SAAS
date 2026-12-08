"""Independent before/after checks for the reviewed 8 December legacy update."""
import argparse
import asyncio
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text
from app.db.session import get_session_maker, dispose_engine
from app.models import Employee, EmployeeDocument, EmployeeLifecycleEvent, EmployeeNextOfKin, EmployeeSupervisor, LeaveBalance, LeaveRequest
from scripts.prepare_legacy_organization import legacy_id


async def main(args):
    source = json.loads(Path(args.current).read_text())['tables']
    diff = json.loads(Path(args.diff).read_text())
    leaves = [int(i) for key in ['added', 'deleted', 'changed'] for i in diff['leave_requests'][key]]
    archives = []
    for table in ['employees', 'leave_requests', 'leave_balances', 'employee_assignment_history', 'audit_logs']:
        for key in ['added', 'deleted', 'changed']:
            archives.extend(str(legacy_id('archive', f'{table}/{i}')) for i in diff[table][key])
    excluded = {
        'employees': [str(legacy_id('employees', i)) for i in [31,33,41,108]],
        'employee_supervisors': [str(legacy_id('supervisors',35))],
        'employee_next_of_kin': [str(legacy_id('contacts',108))],
        'employee_lifecycle_events': [str(legacy_id('employee_assignment_history', i)) for i in [213,214,215,216]],
        'employee_documents': [str(legacy_id('leave_documents',i)) for i in [156,160]],
        'leave_balances': [str(legacy_id('leave_balances',129))],
        'leave_requests': [str(legacy_id('leave_requests',i)) for i in leaves],
        'leave_decisions': [str(legacy_id('leave_decisions',f'{i}/{step}')) for i in leaves for step in ['SUPERVISOR','HR']],
        'legacy_import_records': archives,
    }
    async with get_session_maker()() as s:
        await s.execute(text("SELECT set_config('app.is_platform_admin','true',true)"))
        tables = (await s.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"))).scalars().all()
        guarded = {}
        for table in tables:
            if table not in excluded and not any(k in table for k in ['payroll','payslip','compensation','benefit','deduction','users','companies','branches','currenc','countries','access_']):
                continue
            where = ''
            if table in excluded:
                where = ' WHERE id::text NOT IN (' + ','.join("'"+str(UUID(i))+"'" for i in excluded[table]) + ')'
            query = 'SELECT count(*) n, md5(coalesce(string_agg(r,chr(10) ORDER BY r),\'\')) hash FROM (SELECT row_to_json(t)::text r FROM "'+table+'" t'+where+') x'
            guarded[table] = dict((await s.execute(text(query))).mappings().one())
        if args.capture:
            Path(args.guard).write_text(json.dumps(guarded, indent=2))
            print(json.dumps(dict(status='CAPTURED',guarded_tables=len(guarded))))
        else:
            prior = json.loads(Path(args.guard).read_text())
            assert guarded == prior, 'An unrelated row changed: '+str([t for t in guarded if guarded[t] != prior.get(t)])
            requests = {r['id']:r for r in source['leave_requests']}
            for i in leaves:
                target = await s.get(LeaveRequest,legacy_id('leave_requests',i))
                assert target is not None
                if i not in requests:
                    assert target.status == 'CANCELLED'
                    continue
                r = requests[i]
                status = {'pending':'PENDING_SUPERVISOR','pending_hr':'PENDING_HR','approved':'APPROVED','cancelled':'CANCELLED','rejected':'REJECTED'}[r['status']]
                assert (target.status,str(target.start_on),str(target.end_on),target.days) == (status,r['start_date'],r['end_date'],Decimal(r['days_requested']))
            people = {r['id']:r for r in source['employees']}
            for i in [31,33,41]:
                employee = await s.get(Employee,legacy_id('employees',i))
                assert employee.employment_type == 'CONTRACT'
                assert str(employee.date_joined) == people[i]['hire_date']
            employee = await s.get(Employee,legacy_id('employees',108))
            assert employee.personal_email == people[108]['secondary_email']
            assert employee.other_phone == (people[108].get('secondary_phone') or people[108].get('phone_alt'))
            assert str(employee.date_ended) == '2027-03-14'  # Existing SaaS correction retained.
            contact = await s.get(EmployeeNextOfKin,legacy_id('contacts',108))
            assert contact.name == people[108]['emergency_contact_name'] and contact.phone == people[108]['emergency_contact_phone']
            links = (await s.scalars(select(EmployeeSupervisor).where(EmployeeSupervisor.employee_id==legacy_id('employees',35)))).all()
            assert {r.supervisor_id for r in links} == {legacy_id('employees',41)}
            for i in [213,214,215,216]:
                assert await s.get(EmployeeLifecycleEvent,legacy_id('employee_assignment_history',i)) is not None
            for i in [156,160]:
                doc = (await s.scalars(select(EmployeeDocument).where(EmployeeDocument.id==legacy_id('leave_documents',i)).options(__import__('sqlalchemy').orm.undefer(EmployeeDocument.file_bytes)))).one()
                r = requests[i]
                assert hashlib.sha256(doc.file_bytes).digest() == hashlib.sha256((Path(args.uploads)/r['document_path']).read_bytes()).digest()
            balance = await s.get(LeaveBalance,legacy_id('leave_balances',129))
            assert balance.extra_days == Decimal('-5.25')
            print(json.dumps(dict(status='PASS',guarded_tables=len(guarded),leave_requests_checked=len(leaves),employee_profiles_checked=5,
                history_entries_checked=4,attachments_checked=2,balance_adjustment_checked=True,existing_saas_corrections_preserved=True),indent=2))
    await dispose_engine()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['current','diff','guard','uploads']: parser.add_argument('--'+name,required=True)
    parser.add_argument('--capture',action='store_true')
    asyncio.run(main(parser.parse_args()))
