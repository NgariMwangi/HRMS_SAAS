import pytest


@pytest.mark.parametrize('method', ['GET', 'HEAD'])
@pytest.mark.parametrize('query', ['', '?next=%2Fdashboard%2F', '?next=https%3A%2F%2Fexample.com'])
async def test_login_navigation_redirects_to_same_site_login_page(client, method, query):
    response = await client.request(method, '/auth/login'+query, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers['location'] == '/'
    assert response.headers['cache-control'] == 'no-store'


async def test_login_api_still_requires_post_credentials(client):
    response = await client.post('/auth/login', json={}, follow_redirects=False)
    assert response.status_code == 422
    assert 'location' not in response.headers
    assert (await client.get('/auth/me')).status_code == 401
