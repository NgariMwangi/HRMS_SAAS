"""Open a destination balance without granting the annual allowance twice."""
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from app.models import LeaveBalance, LeaveType
from app.services.leave_balances import balance_for, entitled_days
from app.services.leave_country import for_employee


def names(row, resolved):
    return {' '.join(value.split()).casefold() for value in [row.name, resolved.name]}


async def carry_leave(session, source, destination, effective):
    cutoff = effective - timedelta(days=1)
    year = effective.year
    source_types = (await session.scalars(select(LeaveType).where(LeaveType.company_id == source.company_id).order_by(LeaveType.id))).all()
    destination_types = (await session.scalars(select(LeaveType).where(LeaveType.company_id == destination.company_id).order_by(LeaveType.id))).all()
    candidates = [(row, await for_employee(session, row, destination)) for row in destination_types]
    changes = []
    used_targets = set()
    for row in source_types:
        rule = await for_employee(session, row, source)
        account = await session.scalar(select(LeaveBalance).where(LeaveBalance.employee_id == source.id,
            LeaveBalance.leave_type_id == row.id, LeaveBalance.year == year).with_for_update())
        checkpoint = max(cutoff, account.transfer_on) if account is not None and account.transfer_on is not None else cutoff
        balance = await balance_for(session, source, row, year, checkpoint)
        if balance.unlimited or (not rule.enabled and account is None and not balance.used):
            continue
        # Freeze even a zero balance so the closed profile cannot keep accruing.
        accrual_start = account.accrual_start_on if account is not None and account.transfer_on is not None else source.date_joined
        if account is None:
            account = LeaveBalance(company_id=source.company_id, employee_id=source.id,
                leave_type_id=row.id, year=year, extra_days=Decimal('0'))
            session.add(account)
        account.closed_on = checkpoint
        matches = [(target, policy) for target, policy in candidates if policy.enabled and names(row, rule) & names(target, policy)]
        if len(matches) != 1:
            raise HTTPException(400, f'Configure one matching leave type for "{rule.name}" in the destination branch country before transferring. Remaining: {balance.remaining} days.')
        target, policy = matches[0]
        if target.id in used_targets:
            raise HTTPException(400, 'Multiple source leave types match the same destination leave type. Use distinct leave type names before transferring.')
        used_targets.add(target.id)
        if not policy.accrued and Decimal(policy.days) <= 0:
            if balance.remaining != 0:
                raise HTTPException(400, f'The destination "{policy.name}" is unlimited and cannot hold the transferred balance. Configure a finite matching leave type.')
            continue
        # Keep the original monthly accrual anniversary, independently of payroll joining dates.
        baseline = entitled_days(policy, accrual_start, year, checkpoint)
        # An annual allowance already granted upfront must not be granted again
        # as monthly accrual after a transfer (including subsequent transfers).
        prepaid = Decimal(rule.days) if not rule.accrued else Decimal('0')
        if account.transfer_on is not None and Decimal(account.entitlement_at_transfer or 0) > entitled_days(rule, accrual_start, year, checkpoint):
            prepaid = max(prepaid, Decimal(account.entitlement_at_transfer))
        if policy.accrued:
            baseline = max(baseline, prepaid)
        session.add(LeaveBalance(company_id=destination.company_id, employee_id=destination.id,
            leave_type_id=target.id, year=year, extra_days=Decimal('0'),
            transferred_days=balance.remaining, transfer_on=effective, accrual_start_on=accrual_start,
            entitlement_at_transfer=baseline))
        changes.append(f'{rule.name}: {balance.remaining} days')
    await session.flush()
    return changes
