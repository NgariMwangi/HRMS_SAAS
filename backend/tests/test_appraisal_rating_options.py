from decimal import Decimal
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from fastapi import HTTPException
from app.schemas.appraisals import Criterion, AssessmentInput
from app.services.appraisals import score, responses_valid, validate_form
from tests.test_simple_appraisals import setup, request, ready_and_publish, assessment


def criterion(identity='objective', options=None, section='OBJECTIVE', weight=0):
    values = dict(id=identity, title='Agreed result', expected='Expected outcome', section=section, weight=weight)
    if options is not None:
        values['rating_options'] = [dict(score=value, label=f'Level {value}') for value in options]
    return Criterion(**values).model_dump(mode='json')


def test_rating_options_validation_and_legacy_defaults():
    assert [Decimal(option['score']) for option in criterion()['rating_options']] == list(map(Decimal, [1, 2, 3, 4, 5]))
    for invalid in [[1], [1, 1], [5, 3], [-1, 5], [0, 1001]]:
        with pytest.raises(ValidationError): criterion(options=invalid)
    assert len(criterion(options=[0, '.5', 1])['rating_options']) == 3


def test_mixed_scales_and_zero_ratings_normalise_without_changing_weights():
    record = SimpleNamespace(criteria=[criterion(options=[0, 50, 100]), criterion('behaviour', [1, 2, 3], 'BEHAVIOUR')], manager_review={'responses': [{'criterion_id': 'objective', 'rating': 100}, {'criterion_id': 'behaviour', 'rating': 2}]})
    review = SimpleNamespace(template_snapshot={'weighted': False})
    assert score(record, review)['score'] == '90.00'
    record.manager_review['responses'][0]['rating'] = 0
    assert score(record, review)['score'] == '20.00'
    record.criteria = [criterion('one', [0, '.5', 1], weight=25), criterion('two', [0, 100], weight=75)]
    record.manager_review = {'responses': [{'criterion_id': 'one', 'rating': '.5'}, {'criterion_id': 'two', 'rating': 100}]}
    review.template_snapshot['weighted'] = True
    assert score(record, review)['score'] == '87.50'


def test_only_agreed_options_are_allowed_even_in_drafts():
    record = SimpleNamespace(criteria=[criterion(options=[0, 50, 100])])
    payload = AssessmentInput(version=1, responses=[{'criterion_id': 'objective', 'rating': 0}])
    responses_valid(record, payload, True)
    with pytest.raises(HTTPException): responses_valid(record, payload, False)
    payload.responses[0].rating = Decimal(20)
    with pytest.raises(HTTPException): responses_valid(record, payload, True)


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_individual_scale_snapshot_and_manager_submission(client):
    state = await setup(client)
    target = next(r for r in state['records'] if r['employee_id'] == state['alice']['id'])
    values = target['criteria']
    values[0]['rating_options'] = criterion(options=[0, 50, 100])['rating_options']
    changed = await request(client, 'PUT', f"/records/{target['id']}/prepare", state['hr'], dict(version=target['version'], manager_id=target['manager_id'], criteria=values, ready=True))
    state['records'] = [changed if r['id'] == target['id'] else r for r in state['records']]
    record = await ready_and_publish(client, state)
    assert [Decimal(o['score']) for o in record['criteria'][0]['rating_options']] == [0, 50, 100]
    other = await request(client, 'GET', f"/records?company_id={state['cid']}&scope=my", state['bh'])
    assert len(other[0]['criteria'][0]['rating_options']) == 5
    record = await request(client, 'PUT', f"/records/{record['id']}/self-review", state['ah'], assessment(record))
    await request(client, 'PUT', f"/records/{record['id']}/manager-review", state['mh'], assessment(record, True), 400)
    valid = assessment(record, True)
    valid['responses'][0]['rating'] = 100
    record = await request(client, 'PUT', f"/records/{record['id']}/manager-review", state['mh'], valid)
    assert record['result']['score'] == '88.00'
    assert record['result']['unit'] == 'percent'
    # The scale cannot be changed once the appraisal is in progress.
    await request(client, 'PUT', f"/records/{record['id']}/prepare", state['hr'], dict(version=record['version'], manager_id=record['manager_id'], criteria=[criterion()], ready=True), 403)


def test_relative_weights_need_not_total_one_hundred():
    review = SimpleNamespace(template_snapshot={'weighted': True})
    for weights in [(2, 6), (50, 150), (125, 375)]:
        criteria = [criterion('one', [0, 100], weight=weights[0]), criterion('two', [0, 100], weight=weights[1])]
        validate_form(criteria, True)
        record = SimpleNamespace(criteria=criteria, manager_review={'responses': [{'criterion_id': 'one', 'rating': 0}, {'criterion_id': 'two', 'rating': 100}]})
        assert score(record, review)['score'] == '75.00'
    with pytest.raises(HTTPException):
        validate_form([criterion(weight=0)], True)


def test_percentage_uses_maximum_without_rescaling_minimum():
    record = SimpleNamespace(criteria=[criterion(options=[10, 30, 40])], manager_review={'responses': [{'criterion_id': 'objective', 'rating': 30}]})
    result = score(record, SimpleNamespace(template_snapshot={'weighted': False}))
    assert result['score'] == '75.00'
    assert result['unit'] == 'percent'
