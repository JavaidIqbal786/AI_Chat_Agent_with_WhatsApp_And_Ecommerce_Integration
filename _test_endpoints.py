"""Quick endpoint tests using Flask test client (no external server required)."""
import os
import sys
from pathlib import Path

TEST_DB_PATH = (Path(__file__).resolve().parent / 'database' / 'test_suite.db').as_posix()
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB_PATH}'

sys.path.insert(0, '.')

from app import create_app

app = create_app()

with app.test_client() as client:
    # Test 1: Landing page
    r = client.get('/')
    body = r.data.decode(errors='replace')
    has_signin = 'Sign in with Google' in body
    print(f'1. Landing page: {r.status_code} - Has Sign In: {has_signin}')

    # Test 2: Chat without login (should redirect)
    r = client.get('/chat', follow_redirects=False)
    loc = r.headers.get('Location', 'none')
    print(f'2. Chat (no auth): {r.status_code} -> {loc}')

    # Test 3: Auth status
    r = client.get('/auth/status')
    payload = r.get_json(silent=True)
    print(f'3. Auth status: {r.status_code} {payload}')

    # Test 4: API without login
    r = client.get('/api/usage')
    payload = r.get_json(silent=True)
    print(f'4. API usage (no auth): {r.status_code} {payload}')

    # Test 5: Settings page redirect
    r = client.get('/settings', follow_redirects=False)
    loc = r.headers.get('Location', 'none')
    print(f'5. Settings (no auth): {r.status_code} -> {loc}')

    # Test 6: Premium page redirect
    r = client.get('/premium', follow_redirects=False)
    loc = r.headers.get('Location', 'none')
    print(f'6. Premium (no auth): {r.status_code} -> {loc}')

    # Test 7: Auth login
    r = client.get('/auth/login', follow_redirects=False)
    loc = r.headers.get('Location', '')
    print(f'7. Auth login: {r.status_code} -> redirects to Google: {"accounts.google.com" in loc}')

    # Test 8: Static CSS
    r = client.get('/static/css/style.css')
    print(f'8. Static CSS: {r.status_code} length={len(r.data)}')

    # Test 9: Static JS
    r = client.get('/static/js/chat.js')
    print(f'9. Static JS: {r.status_code} length={len(r.data)}')

print('\nAll endpoint tests complete.')
