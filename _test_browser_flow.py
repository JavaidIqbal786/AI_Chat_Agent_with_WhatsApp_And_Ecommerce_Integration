"""Test browser-like flow with Flask test client (simulates session)."""
import os
import sys
from pathlib import Path

TEST_DB_PATH = (Path(__file__).resolve().parent / 'database' / 'test_suite.db').as_posix()
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB_PATH}'

sys.path.insert(0, '.')

from app import create_app
from app.models import db, User
from datetime import datetime

app = create_app()

with app.test_client() as client:
    # Simulate logged-in session
    with app.app_context():
        user = User.query.filter_by(email='test@example.com').first()
        if not user:
            user = User(
                google_id='test_google_id_12345',
                email='test@example.com',
                name='Test User',
                profile_picture='',
                created_at=datetime.utcnow(),
                last_login=datetime.utcnow(),
                is_premium=False,
            )
            db.session.add(user)
            db.session.commit()

    with client.session_transaction() as sess:
        sess['user_id'] = user.id
        sess['user_email'] = user.email
        sess['user_name'] = user.name
        sess['user_pic'] = user.profile_picture or ''

    # Test 1: Chat page loads (should return 200 with chat UI)
    r = client.get('/chat')
    has_chat_layout = 'chat-layout' in r.data.decode()
    has_js = 'chat.js' in r.data.decode()
    print(f'1. Chat page: {r.status_code} has_layout={has_chat_layout} has_js={has_js}')

    # Test 2: Send a chat message via API
    r = client.post('/api/chat', json={'message': 'Hello! Who are you?'})
    data = r.get_json()
    print(f'2. Chat API: {r.status_code} success={data["success"]}')
    if data['success']:
        print(f'   AI response: {data["data"]["response"][:100]}...')
        print(f'   Count: {data["data"]["count"]}, Limit: {data["data"]["limit"]}')

    # Test 3: Check usage
    r = client.get('/api/usage')
    data = r.get_json()
    print(f'3. Usage API: {r.status_code} count={data["data"]["count"]} limit={data["data"]["limit"]}')

    # Test 4: Chat history
    r = client.get('/api/history')
    data = r.get_json()
    msg_count = len(data['data']['messages']) if data['data'] else 0
    print(f'4. History API: {r.status_code} messages={msg_count}')

    # Test 5: New session
    r = client.post('/api/new-session')
    data = r.get_json()
    print(f'5. New session: {r.status_code} session_id={data["data"]["session_id"][:8]}...')

    # Test 6: Settings page loads
    r = client.get('/settings')
    has_whatsapp = 'whatsapp-form' in r.data.decode()
    has_ecommerce = 'ecommerce-form' in r.data.decode()
    print(f'6. Settings page: {r.status_code} has_wa_form={has_whatsapp} has_ec_form={has_ecommerce}')

    # Test 7: Save WhatsApp settings via API
    r = client.post('/api/settings/whatsapp', json={
        'phone_number': '+15551234567',
        'api_key': 'new_test_wa_key_xyz789'
    })
    data = r.get_json()
    print(f'7. Save WA settings: {r.status_code} success={data["success"]}')

    # Test 8: Get WhatsApp settings (should be masked)
    r = client.get('/api/settings/whatsapp')
    data = r.get_json()
    if data['data']:
        print(f'8. Get WA settings: masked={data["data"]["api_key_masked"]}')
    else:
        print(f'8. Get WA settings: no data')

    # Test 9: Save E-commerce settings via API
    r = client.post('/api/settings/ecommerce', json={
        'store_type': 'shopify',
        'store_url': 'https://mystore.myshopify.com',
        'api_key': 'shpat_abc123def456'
    })
    data = r.get_json()
    print(f'9. Save EC settings: {r.status_code} success={data["success"]}')

    # Test 10: Premium page loads
    r = client.get('/premium')
    has_pricing = 'pricing-card' in r.data.decode()
    has_table = 'comparison-table' in r.data.decode()
    print(f'10. Premium page: {r.status_code} has_pricing={has_pricing} has_table={has_table}')

    # Test 11: Auth status (logged in)
    r = client.get('/auth/status')
    data = r.get_json()
    print(f'11. Auth status: logged_in={data["logged_in"]} user={data["user"]["email"]}')

    # Test 12: Logout
    r = client.get('/auth/logout', follow_redirects=False)
    print(f'12. Logout: {r.status_code} -> {r.headers.get("Location", "none")}')

    # Test 13: After logout, /chat should redirect
    r = client.get('/chat', follow_redirects=False)
    print(f'13. Chat after logout: {r.status_code} -> {r.headers.get("Location", "none")}')

    print('\nAll browser-flow tests complete!')
