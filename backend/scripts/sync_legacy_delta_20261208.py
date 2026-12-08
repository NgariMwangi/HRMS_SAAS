"""Reconcile the reviewed December 8, 2026 legacy business delta; rollback by default.

Run only against the authorized destination with protected source snapshots.
No credentials, emails, payroll calculations or account changes are performed.
"""
import argparse
import asyncio
import hashlib
import json
import mimetypes
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text
from app.db.session import get_session_maker, dispose_engine
from app.models import Employee, LeaveType, LeaveRequest, LeaveDecision, LeaveBalance, EmployeeDocument, DocumentCategory, EmployeeNextOfKin, EmployeeSupervisor, EmployeeLifecycleEvent
from app.models.legacy_import import LegacyImportRecord
from app.services.leave_balances import entitled_days
from scripts.prepare_legacy_organization import legacy_id
from scripts.import_legacy_hrms import scrub

STATUS = dict(pending='PENDING_SUPERVISOR', pending_hr='PENDING_HR', approved='APPROVED', rejected='REJECTED', cancelled='CANCELLED')

def dt(v):
    return datetime.fromisoformat(v) if v else None

def values(r):
    return dict(employee_id=legacy_id('employees', r['employee_id']), leave_type_id=legacy_id('leave_types', r['leave_type_id']),
                start_on=date.fromisoformat(r['start_date']), end_on=date.fromisoformat(r['end_date']),
                days=Decimal(r['days_requested']), reason=r.get('reason'), status=STATUS[r['status']])

async def main(args):
    old = json.loads(Path(args.baseline).read_text())
    raw = Path(args.current).read_bytes()
    current = json.loads(raw)
    mapping = json.loads(Path(args.mapping).read_text())
    tenant = UUID(mapping['tenant_id'])
    before = {r['id']: r for r in old['tables']['leave_requests']}
    after = {r['id']: r for r in current['tables']['leave_requests']}
    # Explicit reviewed scope: any additional business changes require a new review.
    assert set(after)-set(before) == set(range(152,166))
    assert set(before)-set(after) == {138}
    changed = {i for i in before.keys() & after.keys() if any(before[i].get(k) != after[i].get(k) for k in
               ['status','supervisor_reviewed_by_id','supervisor_notes','review_notes','reviewed_by_id','start_date','end_date','days_requested','reason','document_path'])}
    assert changed == {81,87,131,139,144,145,146,148}
    report = dict(mode='APPLY' if args.apply else 'ROLLBACK', added=[], updated=[], cancelled=[], balances=[], documents=[], employees=[], supervisors=[], contacts=[], history=[], missing_documents=[], conflicts=[], already_current=[])
    async with get_session_maker()() as s:
        await s.execute(text("SELECT set_config('app.is_platform_admin','true',true)"))
        await s.execute(text("SET LOCAL lock_timeout = '5s'"))
        await s.execute(text("SET LOCAL statement_timeout = '60s'"))
        await s.execute(text('LOCK TABLE leave_requests, leave_decisions, leave_balances, legacy_import_records IN SHARE ROW EXCLUSIVE MODE'))
        await s.execute(text('LOCK TABLE employees, employee_supervisors, employee_next_of_kin, employee_lifecycle_events, employee_documents IN SHARE ROW EXCLUSIVE MODE'))
        archives = {(a.source_table,a.source_id): a for a in (await s.scalars(select(LegacyImportRecord).where(LegacyImportRecord.tenant_id == tenant))).all()}

        def archive(table, r, company, destination_table=None, destinations=None):
            key = (table,str(r['id']))
            a = archives.get(key)
            if a is None:
                a = LegacyImportRecord(id=legacy_id('archive', f"{table}/{r['id']}"), tenant_id=tenant,
                    company_id=company, source=next(iter(archives.values())).source, source_table=table, source_id=str(r['id']),
                    destination_table=destination_table, destination_ids=destinations or [])
                s.add(a); archives[key] = a
            a.payload = scrub(r)
            a.snapshot_sha256 = hashlib.sha256(raw).hexdigest()

        async def actor(source_id):
            if source_id is None: return None
            a = archives.get(('users',str(source_id)))
            assert a and a.destination_ids, f'Missing actor mapping {source_id}'
            return UUID(a.destination_ids[0])

        source_people = {r['id']:r for r in current['tables']['employees']}
        old_people = {r['id']:r for r in old['tables']['employees']}
        for i in [31,33,35,41,108]:
            source, prior = source_people[i], old_people[i]
            employee = await s.get(Employee, legacy_id('employees',i))
            assert employee and employee.company_id == UUID(mapping['companies'][str(source['company_id'])])
            fields = {}
            if i in [31,33,41]:
                fields['employment_type'] = ('PROBATION','CONTRACT')
            if i == 108:
                fields['personal_email'] = ((prior.get('secondary_email') or '').strip() or None,(source.get('secondary_email') or '').strip() or None)
                fields['other_phone'] = (prior.get('secondary_phone') or prior.get('phone_alt'),source.get('secondary_phone') or source.get('phone_alt'))
            updates=[]
            for field, (previous,wanted) in fields.items():
                actual=getattr(employee,field)
                if actual == wanted: continue
                if actual != previous:
                    report['conflicts'].append(f'employee {i} field {field}: edited in SaaS');continue
                setattr(employee,field,wanted);updates.append(field)
            if updates: report['employees'].append(dict(source_id=i,fields=updates))
            if i == 108:
                contact=await s.get(EmployeeNextOfKin,legacy_id('contacts',i))
                if contact:
                    for field, key in [('name','emergency_contact_name'),('phone','emergency_contact_phone')]:
                        actual=getattr(contact,field)
                        if actual not in [prior.get(key),source.get(key)]:
                            report['conflicts'].append(f'employee {i} emergency {field}: edited in SaaS')
                        else: setattr(contact,field,source[key])
                else:
                    existing=await s.scalar(select(EmployeeNextOfKin.id).where(EmployeeNextOfKin.employee_id==employee.id))
                    assert existing is None, 'SaaS emergency contacts already exist for source employee 108'
                    s.add(EmployeeNextOfKin(id=legacy_id('contacts',i), company_id=employee.company_id,employee_id=employee.id,
                        name=source['emergency_contact_name'],phone=source['emergency_contact_phone'],relationship='Not specified',sort_order=0))
                report['contacts'].append(i)
            if i == 35:
                links=list((await s.scalars(select(EmployeeSupervisor).where(EmployeeSupervisor.employee_id==employee.id))).all())
                wanted=legacy_id('employees',source['manager_id'])
                previous=legacy_id('employees',prior['manager_id'])
                supervisor=await s.get(Employee,wanted)
                assert supervisor and supervisor.company_id==employee.company_id and supervisor.id!=employee.id
                if len(links)==1 and links[0].supervisor_id==previous:
                    links[0].supervisor_id=wanted;report['supervisors'].append(i)
                elif {l.supervisor_id for l in links}!={wanted}:
                    report['conflicts'].append(f'employee {i}: supervisor changed in SaaS')
            archive('employees',source,employee.company_id,'employees',[str(employee.id)])
        await s.flush()
        for i in sorted(changed | (set(after)-set(before)) | (set(before)-set(after))):
            target = await s.get(LeaveRequest, legacy_id('leave_requests',i))
            source = after.get(i)
            if source is None:
                if target is None or target.status == 'CANCELLED':
                    report['already_current'].append(i); continue
                if any(getattr(target,k) != v for k,v in values(before[i]).items()):
                    report['conflicts'].append(f'leave {i}: SaaS edited; source deletion not applied'); continue
                target.status = 'CANCELLED'
                a=archives[('leave_requests',str(i))]
                a.payload = dict(a.payload, incremental_source_deleted=True)
                report['cancelled'].append(i)
                continue
            wanted = values(source)
            employee = await s.get(Employee,wanted['employee_id'])
            assert employee is not None
            company = UUID(mapping['companies'][str(next(r['company_id'] for r in current['tables']['employees'] if r['id']==source['employee_id']))])
            assert employee.company_id == company, f'Employee transferred for leave {i}; review required'
            if target is not None:
                if target.company_id != company: raise ValueError('Company mismatch')
                if any(getattr(target,k) != v for k,v in wanted.items()):
                    if i not in before or any(getattr(target,k) != v for k,v in values(before[i]).items()):
                        report['conflicts'].append(f'leave {i}: SaaS and legacy differ'); continue
                    for k,v in wanted.items(): setattr(target,k,v)
                    report['updated'].append(i)
                else: report['already_current'].append(i)
            else:
                assert i not in before, f'Previously imported leave {i} missing in SaaS'
                duplicate = await s.scalar(select(LeaveRequest.id).where(LeaveRequest.employee_id==employee.id,
                    LeaveRequest.leave_type_id==wanted['leave_type_id'], LeaveRequest.start_on==wanted['start_on'],
                    LeaveRequest.end_on==wanted['end_on'], LeaveRequest.status!='CANCELLED'))
                assert duplicate is None, f'Possible duplicate SaaS application for source {i}'
                target=LeaveRequest(id=legacy_id('leave_requests',i), company_id=company, **wanted,
                    requested_as='EMPLOYEE', approval_mode='SUPERVISOR_THEN_HR', requested_by_employee_id=employee.id,
                    created_at=dt(source['created_at']))
                s.add(target); await s.flush(); report['added'].append(i)
            for step,actor_key,time_key,note_key in [('SUPERVISOR','supervisor_reviewed_by_id','supervisor_reviewed_at','supervisor_notes'),('HR','reviewed_by_id','reviewed_at','review_notes')]:
                if not source.get(time_key): continue
                identity=legacy_id('leave_decisions',f'{i}/{step}')
                decision=await s.get(LeaveDecision,identity)
                decision_values=dict(step=step, decision='REJECTED' if source['status']=='rejected' and (step=='HR' or not source.get('reviewed_at')) else 'APPROVED',
                    actor_user_id=await actor(source.get(actor_key)), note=source.get(note_key), created_at=dt(source[time_key]))
                if decision is None:
                    s.add(LeaveDecision(id=identity, company_id=company, leave_request_id=target.id, **decision_values))
                else:
                    assert all(getattr(decision,k)==v for k,v in decision_values.items()), f'Decision conflict {i}/{step}'
            archive('leave_requests',source,company,'leave_requests',[str(target.id)])
            file=source.get('document_path')
            doc_id=legacy_id('leave_documents',i)
            if file and await s.get(EmployeeDocument,doc_id) is None:
                root=Path(args.uploads).resolve(); path=(root/file).resolve()
                assert path.is_relative_to(root), 'Unsafe attachment path'
                if not path.is_file():
                    report['missing_documents'].append(i); continue
                category=await s.scalar(select(DocumentCategory).where(DocumentCategory.company_id==company,DocumentCategory.system_key=='PERSONAL'))
                assert category is not None
                s.add(EmployeeDocument(id=doc_id, company_id=company, employee_id=employee.id,category_id=category.id,
                    filename=path.name, content_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream',
                    file_bytes=path.read_bytes(), note=f'Imported attachment for legacy leave request #{i}', created_at=dt(source['created_at'])))
                report['documents'].append(i)
        await s.flush()
        # Only these source balances changed. Preserve every unrelated SaaS adjustment,
        # including the corrected Alex annual balance and SaaS-only leave requests.
        # Only one new source balance exists. Existing SaaS balances continue
        # using their own accrual policy and adjustments; requests update usage.
        row=next(r for r in current['tables']['leave_balances'] if r['id']==129)
        employee=await s.get(Employee,legacy_id('employees',row['employee_id']))
        category=await s.get(LeaveType,legacy_id('leave_types',row['leave_type_id']))
        assert employee and category and employee.company_id==category.company_id
        balance=await s.scalar(select(LeaveBalance).where(LeaveBalance.employee_id==employee.id,LeaveBalance.leave_type_id==category.id,LeaveBalance.year==row['year']))
        source_usage=sum((Decimal(r['days_requested']) for r in after.values() if r['employee_id']==row['employee_id'] and r['leave_type_id']==row['leave_type_id'] and r['status']=='approved' and int(r['start_date'][:4])==row['year']),Decimal(0))
        assert source_usage==Decimal(row['used'])
        wanted=Decimal(row['closing_balance'])+source_usage-entitled_days(category,employee.date_joined,row['year'],datetime.fromisoformat(current['captured_at']).date())
        if balance is not None and balance.extra_days != wanted:
            report['conflicts'].append('balance 129: existing SaaS adjustment differs')
        else:
            if balance is None:
                balance=LeaveBalance(id=legacy_id('leave_balances',129),company_id=employee.company_id,employee_id=employee.id,leave_type_id=category.id,year=row['year'],extra_days=wanted);s.add(balance)
            archive('leave_balances',row,employee.company_id,'leave_balances',[str(balance.id)])
            report['balances'].append(dict(source_id=129,extra_days=str(wanted)))
        # Keep assignment history and its effective-to dates in the source archive.
        for row in current['tables']['employee_assignment_history']:
            i=row['id']
            if i not in [100,102,119,148,213,214,215,216]: continue
            employee=await s.get(Employee,legacy_id('employees',row['employee_id']))
            assert employee and employee.company_id==UUID(mapping['companies'][str(source_people[row['employee_id']]['company_id'])])
            identity=legacy_id('employee_assignment_history',i)
            if i in [213,214,215,216]:
                event=await s.get(EmployeeLifecycleEvent,identity)
                wanted=dict(company_id=employee.company_id,employee_id=employee.id,event_type='ROLE_CHANGED',reason='Legacy assignment history',
                    effective_on=date.fromisoformat(row['effective_from']),note=row.get('change_reason'),
                    to_department_id=legacy_id('departments',row['department_id']) if row.get('department_id') else None,
                    to_job_title_id=legacy_id('job_titles',row['job_title_id']) if row.get('job_title_id') else None,
                    to_branch_id=UUID(mapping['branches'][str(row['branch_id'])]) if row.get('branch_id') else None,
                    created_by=await actor(row.get('created_by_id')),created_at=dt(row['created_at']))
                if event is None: s.add(EmployeeLifecycleEvent(id=identity,**wanted));report['history'].append(i)
                else: assert all(getattr(event,k)==v for k,v in wanted.items()),f'History conflict {i}'
            archive('employee_assignment_history',row,employee.company_id,'employee_lifecycle_events',[str(identity)])
        # New source audit history is archived, never replayed as a live action.
        n=0
        for row in current['tables']['audit_logs']:
            if ('audit_logs',str(row['id'])) not in archives:
                cid=row.get('company_id')
                archive('audit_logs',row,UUID(mapping['companies'][str(cid)]) if cid else None);n+=1
        report['archived_audit_records']=n
        await s.flush()
        if report['conflicts']: raise ValueError(json.dumps(report,default=str))
        if args.apply: await s.commit()
        else: await s.rollback()
    print(json.dumps(report,indent=2))
    await dispose_engine()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['baseline','current','mapping','uploads']:p.add_argument('--'+name,required=True)
    p.add_argument('--apply',action='store_true')
    asyncio.run(main(p.parse_args()))
