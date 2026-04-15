"""Validate functional requirements end-to-end with deterministic checks."""

import os
import sys
from datetime import date, datetime
from pathlib import Path

# Ensure default target model is present for validation when MODEL_NAME is not set.
os.environ.setdefault('MODEL_NAME', 'openai/gpt-oss-20b')
TEST_DB_PATH = (Path(__file__).resolve().parent / 'database' / 'test_suite.db').as_posix()
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB_PATH}'

sys.path.insert(0, '.')

from app import create_app
import app.chat as chat_module
import app.routes as routes_module
from app.chat import check_and_enforce_limit
from app.models import DailyUsage, EcommerceSettings, Message, User, WhatsAppSettings, db
from config import Config


results = []


def record(req_id, description, passed, detail=''):
    status = 'PASS' if passed else 'FAIL'
    line = f'[{status}] R{req_id}: {description}'
    if detail:
        line += f' | {detail}'
    print(line)
    results.append(passed)


app = create_app()

with app.app_context():
    user = User.query.filter_by(email='requirements-validator@example.com').first()
    if not user:
        user = User(
            google_id='requirements_validator_google_id',
            email='requirements-validator@example.com',
            name='Requirements Validator',
            profile_picture='',
            created_at=datetime.utcnow(),
            last_login=datetime.utcnow(),
            is_premium=False,
        )
        db.session.add(user)
        db.session.commit()
    user_id = user.id

with app.test_client() as client:
    # Requirement 1: User login via Google account
    login_resp = client.get('/auth/login', follow_redirects=False)
    login_location = login_resp.headers.get('Location', '')
    record(
        1,
        'User login via Google account',
        login_resp.status_code in (302, 303) and 'accounts.google.com' in login_location,
        f'status={login_resp.status_code}',
    )

    with client.session_transaction() as sess:
        sess['user_id'] = user_id
        sess['user_email'] = 'requirements-validator@example.com'
        sess['user_name'] = 'Requirements Validator'
        sess['user_pic'] = ''

    # Requirement 2: Chat interface where user can send and receive messages
    chat_page = client.get('/chat')
    chat_html = chat_page.data.decode(errors='replace')
    has_chat_ui = all(token in chat_html for token in ['id="message-input"', 'id="send-btn"', 'id="chat-messages"'])

    original_route_chat = routes_module.get_chat_response
    routes_module.get_chat_response = lambda *_args, **_kwargs: {
        'success': True,
        'response': 'Validation reply from AI.',
        'usage': {},
    }
    chat_api = client.post('/api/chat', json={'message': 'Hello validator'})
    chat_payload = chat_api.get_json(silent=True) or {}
    routes_module.get_chat_response = original_route_chat

    chat_send_receive_ok = (
        chat_api.status_code == 200
        and chat_payload.get('success') is True
        and (chat_payload.get('data') or {}).get('response') == 'Validation reply from AI.'
    )
    record(2, 'Chat interface send/receive works', has_chat_ui and chat_send_receive_ok, f'api_status={chat_api.status_code}')

    # Requirement 3: Integration with openai/gpt-oss-20b model API
    captured = {}

    class DummyResponse:
        status_code = 200
        text = 'ok'

        @staticmethod
        def json():
            return {
                'choices': [{'message': {'content': 'Model OK'}}],
                'usage': {'total_tokens': 1},
            }

    original_post = chat_module.requests.post
    original_key = Config.MODEL_API_KEY
    original_url = Config.MODEL_API_URL
    original_name = Config.MODEL_NAME
    try:
        Config.MODEL_API_KEY = 'test-model-key'
        Config.MODEL_API_URL = 'https://example.invalid/v1/chat/completions'
        Config.MODEL_NAME = 'openai/gpt-oss-20b'

        def fake_post(url, headers=None, json=None, timeout=0):
            captured['url'] = url
            captured['headers'] = headers or {}
            captured['json'] = json or {}
            captured['timeout'] = timeout
            return DummyResponse()

        chat_module.requests.post = fake_post
        model_result = chat_module.get_chat_response('Ping', [], user_id)
        model_ok = (
            model_result.get('success') is True
            and captured.get('json', {}).get('model') == 'openai/gpt-oss-20b'
            and captured.get('url') == 'https://example.invalid/v1/chat/completions'
        )
    finally:
        chat_module.requests.post = original_post
        Config.MODEL_API_KEY = original_key
        Config.MODEL_API_URL = original_url
        Config.MODEL_NAME = original_name

    record(3, 'openai/gpt-oss-20b model API integration', model_ok)

    # Requirement 4: Enforce free tier limit of 100 messages/day
    with app.app_context():
        today = date.today()
        usage = DailyUsage.query.filter_by(user_id=user_id, date=today).first()
        if usage:
            usage.message_count = 100
        else:
            usage = DailyUsage(user_id=user_id, date=today, message_count=100, reset_at=None)
            db.session.add(usage)
        db.session.commit()

        limit_info = check_and_enforce_limit(user_id)

    limit_ok = Config.DAILY_FREE_LIMIT == 100 and limit_info['allowed'] is False and limit_info['count'] >= 100
    record(4, 'Free tier limit enforced at 100/day', limit_ok, f'count={limit_info["count"]}, limit={limit_info["limit"]}')

    # Requirement 5: Display count and notify users when limit reached
    over_limit_resp = client.post('/api/chat', json={'message': 'This should be blocked'})
    over_limit_payload = over_limit_resp.get_json(silent=True) or {}
    has_limit_ui = all(token in chat_html for token in ['id="message-count"', 'id="warning-banner"', 'id="limit-modal"'])
    limit_notify_ok = (
        over_limit_resp.status_code == 429
        and 'daily message limit' in (over_limit_payload.get('error') or '').lower()
        and has_limit_ui
    )
    record(5, 'Message count display and limit notification', limit_notify_ok, f'api_status={over_limit_resp.status_code}')

    # Reset usage so remaining checks can execute through chat APIs.
    with app.app_context():
        usage = DailyUsage.query.filter_by(user_id=user_id, date=date.today()).first()
        if usage:
            usage.message_count = 0
            db.session.commit()

    # Requirement 6 + 7: Settings pages/fields
    settings_page = client.get('/settings')
    settings_html = settings_page.data.decode(errors='replace')

    wa_fields_ok = all(token in settings_html for token in ['id="whatsapp-form"', 'id="wa-phone"', 'id="wa-api-key"'])
    ec_fields_ok = all(token in settings_html for token in ['id="ecommerce-form"', 'id="ec-store-type"', 'id="ec-store-url"', 'id="ec-api-key"'])

    record(6, 'WhatsApp settings page fields available', settings_page.status_code == 200 and wa_fields_ok)
    record(7, 'E-commerce settings page fields available', settings_page.status_code == 200 and ec_fields_ok)

    # Requirement 8: Save integration details in DB
    wa_test_phone_number = f'+1555{user_id:07d}'
    wa_save = client.post('/api/settings/whatsapp', json={
        'phone_number': wa_test_phone_number,
        'api_key': 'wa_test_access_token_1234567890',
    })
    ec_save = client.post('/api/settings/ecommerce', json={
        'store_type': 'shopify',
        'store_url': 'https://store.myshopify.com',
        'api_key': 'shpat_test_key_12345',
    })

    with app.app_context():
        wa_row = WhatsAppSettings.query.filter_by(user_id=user_id).first()
        ec_row = EcommerceSettings.query.filter_by(user_id=user_id).first()

    saved_ok = (
        wa_save.status_code == 200
        and ec_save.status_code == 200
        and wa_row is not None
        and ec_row is not None
        and bool(wa_row.api_key_encrypted)
        and bool(ec_row.api_key_encrypted)
    )
    record(8, 'Integration details saved in database', saved_ok)

    # Requirement 9: Show premium details after free limit exhausted
    premium_page = client.get('/premium')
    premium_html = premium_page.data.decode(errors='replace')
    premium_details_ok = (
        over_limit_resp.status_code == 429
        and premium_page.status_code == 200
        and 'pricing-card' in premium_html
        and 'comparison-table' in premium_html
    )
    record(9, 'Premium tier details shown after limit exhaustion', premium_details_ok)

    # Requirement 10: Store conversation history in database
    original_route_chat = routes_module.get_chat_response
    routes_module.get_chat_response = lambda *_args, **_kwargs: {
        'success': True,
        'response': 'History validation reply.',
        'usage': {},
    }
    client.post('/api/chat', json={'message': 'History check message'})
    routes_module.get_chat_response = original_route_chat

    history_api = client.get('/api/history')
    history_payload = history_api.get_json(silent=True) or {}
    history_messages = ((history_payload.get('data') or {}).get('messages') or [])

    with app.app_context():
        msg_count = Message.query.filter_by(user_id=user_id).count()

    history_ok = history_api.status_code == 200 and msg_count > 0 and len(history_messages) > 0
    record(10, 'Conversation history persisted in database', history_ok, f'message_rows={msg_count}')

    # Requirement 11: Simple user-friendly HTML/CSS/JS interface
    ui_page = client.get('/chat')
    static_css = client.get('/static/css/style.css')
    static_js = client.get('/static/js/chat.js')
    ui_html = ui_page.data.decode(errors='replace')
    simple_ui_ok = (
        ui_page.status_code == 200
        and static_css.status_code == 200
        and static_js.status_code == 200
        and 'style.css' in ui_html
        and 'chat.js' in ui_html
    )
    record(11, 'HTML/CSS/JS interface present and served', simple_ui_ok)

all_ok = all(results)
print('\nValidation summary:', 'PASS' if all_ok else 'FAIL')
sys.exit(0 if all_ok else 1)
