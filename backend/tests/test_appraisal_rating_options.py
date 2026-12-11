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
    assert Decimal(criterion()['max_marks']) == 5
    for invalid in [[1], [1, 1], [5, 3], [-1, 5], [0, 1001]]:
        with pytest.raises(ValidationError): criterion(options=invalid)
    assert len(criterion(options=[0, '.5', 1])['rating_options']) == 3


def test_mixed_scales_and_zero_ratings_normalise_without_changing_weights():
    record = SimpleNamespace(criteria=[criterion(options=[0, 50, 100]), criterion('behaviour', [1, 2, 3], 'BEHAVIOUR')], manager_review={'responses': [{'criterion_id': 'objective', 'rating': 100}, {'criterion_id': 'behaviour', 'rating': 2}]})
    review = SimpleNamespace(template_snapshot={'weighted': False})
    assert score(record, review)['score'] == '83.33'
    record.manager_review['responses'][0]['rating'] = 0
    assert score(record, review)['score'] == '33.33'
    record.criteria = [criterion('one', [0, '.5', 1], weight=25), criterion('two', [0, 100], weight=75)]
    record.manager_review = {'responses': [{'criterion_id': 'one', 'rating': '.5'}, {'criterion_id': 'two', 'rating': 100}]}
    review.template_snapshot['weighted'] = True
    assert score(record, review)['score'] == '87.50'


def test_marks_range_enforced_even_in_drafts():
    record = SimpleNamespace(criteria=[criterion(options=[0, 50, 100])])
    payload = AssessmentInput(version=1, responses=[{'criterion_id': 'objective', 'rating': 0}])
    responses_valid(record, payload, True)
    with pytest.raises(HTTPException): responses_valid(record, payload, False)
    payload.responses[0].rating = Decimal("20.25")
    responses_valid(record, payload, True)
    payload.responses[0].rating = Decimal("100.01")
    with pytest.raises(HTTPException): responses_valid(record, payload, True)


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_individual_scale_snapshot_and_manager_submission(client):
    state = await setup(client)
    target = next(r for r in state['records'] if r['employee_id'] == state['alice']['id'])
    values = target['criteria']
    values[0]['max_marks'] = 23
    values[0]['rating_options'] = None
    changed = await request(client, 'PUT', f"/records/{target['id']}/prepare", state['hr'], dict(version=target['version'], manager_id=target['manager_id'], criteria=values, ready=True))
    state['records'] = [changed if r['id'] == target['id'] else r for r in state['records']]
    record = await ready_and_publish(client, state)
    assert Decimal(record['criteria'][0]['max_marks']) == 23
    other = await request(client, 'GET', f"/records?company_id={state['cid']}&scope=my", state['bh'])
    assert Decimal(other[0]['criteria'][0]['max_marks']) == 5
    record = await request(client, 'PUT', f"/records/{record['id']}/self-review", state['ah'], assessment(record))
    invalid = assessment(record, True)
    invalid["responses"][0]["rating"] = 24
    await request(client, 'PUT', f"/records/{record['id']}/manager-review", state['mh'], invalid, 400)
    valid = assessment(record, True)
    valid['responses'][0]['rating'] = 17.5
    record = await request(client, 'PUT', f"/records/{record['id']}/manager-review", state['mh'], valid)
    assert record['result']['score'] == '68.04'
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


def test_legacy_behaviours_become_objectives_without_section_split():
    objective = criterion('one', [0, 100], weight=2)
    legacy = {**criterion('two', [0, 100]), 'section': 'BEHAVIOUR', 'weight': 0}
    parsed = Criterion.model_validate(legacy)
    assert parsed.weight == 1
    validate_form([objective, legacy], True)
    record = SimpleNamespace(criteria=[objective, legacy], manager_review={'responses': [{'criterion_id': 'one', 'rating': 100}, {'criterion_id': 'two', 'rating': 0}]})
    assert score(record, SimpleNamespace(template_snapshot={'weighted': True}))['score'] == '66.67'


def test_configurable_sections_validate_and_score():
    sections = [{'id': 'delivery', 'name': 'Delivery', 'percentage': 60}, {'id': 'growth', 'name': 'Growth', 'percentage': 40}]
    criteria = [{**criterion('one', [0, 100], weight=2), 'section': 'delivery'}, {**criterion('two', [0, 100], weight=6), 'section': 'delivery'}, {**criterion('three', [0, 100], weight=3), 'section': 'growth'}]
    validate_form(criteria, True, sections=sections)
    record = SimpleNamespace(criteria=criteria, manager_review={'responses': [{'criterion_id': 'one', 'rating': 0}, {'criterion_id': 'two', 'rating': 100}, {'criterion_id': 'three', 'rating': 50}]})
    result = score(record, SimpleNamespace(template_snapshot={'weighted': True, 'sections': sections}))
    assert result['sections'] == {'delivery': '75.00', 'growth': '50.00'}
    assert result['score'] == '65.00'
    # Objective weights can total 8 or 3; only section percentages total 100.
    for invalid in [[{**sections[0], 'percentage': 30}, sections[1]], [sections[0], {**sections[1], 'id': 'delivery'}], [sections[0], {**sections[1], 'name': 'delivery'}]]:
        with pytest.raises(HTTPException): validate_form(criteria, True, sections=invalid)
    with pytest.raises(HTTPException): validate_form(criteria[:2], True, sections=sections)
    with pytest.raises(HTTPException): validate_form([{**criteria[0], 'section': 'unknown'}, *criteria[1:]], True, sections=sections)


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_section_configuration_saved_snapshotted_and_enforced(client):
    state = await setup(client)
    sections = [{'id': 'delivery', 'name': 'Delivery', 'percentage': 60}, {'id': 'team', 'name': 'Team objectives', 'percentage': 40}]
    criteria = [{**c, 'section': sections[index]['id']} for index, c in enumerate(state['template']['criteria'])]
    template = await request(client, 'PUT', f"/templates/{state['template']['id']}?company_id={state['cid']}", state['hr'], dict(name='Sectioned form', weighted=False, sections=sections, criteria=criteria, version=state['template']['version']))
    assert template['sections'][0]['name'] == 'Delivery'
    review = await request(client, 'POST', f"/reviews?company_id={state['cid']}", state['hr'], {**state['review_data'], 'name': 'Sectioned review'}, 201)
    records = await request(client, 'GET', f"/records?company_id={state['cid']}&scope=manage&review_id={review['id']}", state['hr'])
    state.update(review=review, records=records)
    # Changing the template later cannot change a review's agreed section shares.
    await request(client, 'PUT', f"/templates/{template['id']}?company_id={state['cid']}", state['hr'], dict(name='Updated form', weighted=False, sections=[{**sections[0], 'percentage': 50}, {**sections[1], 'percentage': 50}], criteria=criteria, version=template['version']))
    invalid = [{**c, 'section': 'missing'} for c in records[0]['criteria']]
    await request(client, 'PUT', f"/records/{records[0]['id']}/prepare", state['hr'], dict(version=records[0]['version'], manager_id=records[0]['manager_id'], criteria=invalid, ready=True), 400)
    record = await ready_and_publish(client, state)
    assert Decimal(record['review']['template_snapshot']['sections'][0]['percentage']) == 60
    record = await request(client, 'PUT', f"/records/{record['id']}/self-review", state['ah'], assessment(record))
    record = await request(client, 'PUT', f"/records/{record['id']}/manager-review", state['mh'], assessment(record, True))
    assert record['result']['sections'] == {'delivery': '80.00', 'team': '60.00'}
    assert record['result']['score'] == '72.00'


def test_maximum_marks_and_continuous_scores():
    for invalid in [0, -1, '1.001']:
        with pytest.raises(ValidationError): Criterion(title='Objective', expected='Result', max_marks=invalid)
    c = Criterion(id='objective', title='Objective', expected='Result', max_marks=23)
    record = SimpleNamespace(criteria=[c.model_dump(mode='json')])
    for value in [0, 1, '17.5', 23]:
        payload = AssessmentInput(version=1, responses=[{'criterion_id': 'objective', 'rating': value}])
        responses_valid(record, payload, True)
    for value in ['23.01', 24]:
        payload = AssessmentInput(version=1, responses=[{'criterion_id': 'objective', 'rating': value}])
        with pytest.raises(HTTPException): responses_valid(record, payload, True)
    with pytest.raises(ValidationError): AssessmentInput(version=1, responses=[{'criterion_id': 'objective', 'rating': -1}])
    record.manager_review = {'responses': [{'criterion_id': 'objective', 'rating': '17.5'}]}
    assert score(record, SimpleNamespace(template_snapshot={'weighted': False}))['score'] == '76.09'
