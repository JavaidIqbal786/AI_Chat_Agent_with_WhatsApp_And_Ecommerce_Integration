"""Regression test for store-product replies and WhatsApp webhook replies."""

import os
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

TEST_DB_PATH = (Path(__file__).resolve().parent / 'database' / 'test_suite.db').as_posix()
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB_PATH}'

sys.path.insert(0, '.')

from app import create_app
from app.models import db, User
from app.settings import save_ecommerce_settings, save_whatsapp_settings

app = create_app()


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=''):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


def _fake_shopify_get(url, headers=None, params=None, timeout=None):
    if url.endswith('/products.json'):
        return _FakeResponse(200, {
            'products': [
                {
                    'title': 'Acme Hoodie',
                    'variants': [{'price': '49.00'}],
                },
                {
                    'title': 'Acme Cap',
                    'variants': [{'price': '19.00'}],
                },
            ]
        })
    return _FakeResponse(404, text='not found')


with app.app_context():
    unique_email = f'store-flow-test-{uuid4().hex[:8]}@example.com'
    phone_number_id = f'99{uuid4().int % 10**11:011d}'
    msg_prefix = f'msg-{uuid4().hex[:10]}'
    user = User.query.filter_by(email=unique_email).first()
    if not user:
        user = User(
            google_id=f'store-flow-google-{uuid4().hex}',
            email=unique_email,
            name='Store Flow Tester',
            profile_picture='',
            created_at=datetime.utcnow(),
            last_login=datetime.utcnow(),
            is_premium=False,
        )
        db.session.add(user)
        db.session.commit()

    save_ecommerce_settings(user.id, 'shopify', 'https://demo-store.myshopify.com', 'shpat_test_token')
    save_whatsapp_settings(user.id, phone_number_id, 'whatsapp_test_token_that_is_long_enough')

    import app.ecommerce as ecommerce_module
    import app.whatsapp as whatsapp_module

    original_get = ecommerce_module.requests.get
    original_send = whatsapp_module.send_whatsapp_message
    original_chat = whatsapp_module.get_chat_response

    captured_messages = []

    def fake_send_whatsapp_message(to_number, message_text, phone_number_id='', access_token='', preferred_user_id=None):
        captured_messages.append({
            'to_number': to_number,
            'message_text': message_text,
            'preferred_user_id': preferred_user_id,
        })
        return {'success': True, 'message': 'Sent'}

    def fake_chat_response(user_message, conversation_history, user_id, extra_system_context='', request_timeout=30, max_retries=3):
        return {
            'success': True,
            'response': 'AI fallback reply',
            'usage': {},
        }

    try:
        ecommerce_module.requests.get = _fake_shopify_get
        whatsapp_module.send_whatsapp_message = fake_send_whatsapp_message
        whatsapp_module.get_chat_response = fake_chat_response

        support = ecommerce_module.build_store_assistant_support(user.id, 'show products from store')
        assert support['direct_reply'], 'expected a direct product reply'
        assert 'Acme Hoodie' in support['direct_reply'], support['direct_reply']

        payload = {
            'object': 'whatsapp_business_account',
            'entry': [{
                'changes': [{
                    'value': {
                        'metadata': {'phone_number_id': phone_number_id},
                        'messages': [{
                            'from': '15551234567',
                            'id': f'{msg_prefix}-123',
                            'type': 'text',
                            'text': {'body': 'show products from store'},
                        }],
                    }
                }]
            }],
        }

        result = whatsapp_module.process_incoming_whatsapp(payload)
        assert result['processed'] == 1, result
        assert result['failed'] == 0, result
        assert captured_messages, 'expected a WhatsApp reply to be sent'
        assert 'Acme Hoodie' in captured_messages[0]['message_text'], captured_messages[0]['message_text']

        captured_messages.clear()
        payload['entry'][0]['changes'][0]['value']['messages'][0]['id'] = f'{msg_prefix}-124'
        payload['entry'][0]['changes'][0]['value']['messages'][0]['text']['body'] = 'hello'
        result = whatsapp_module.process_incoming_whatsapp(payload)
        assert result['processed'] == 1, result
        assert result['failed'] == 0, result
        assert captured_messages, 'expected a WhatsApp AI reply to be sent'
        assert captured_messages[0]['message_text'] == 'Hi! I am here. How can I help you today?', captured_messages[0]['message_text']

        captured_messages.clear()
        payload['entry'][0]['changes'][0]['value']['messages'][0]['id'] = f'{msg_prefix}-125'
        payload['entry'][0]['changes'][0]['value']['messages'][0]['text']['body'] = 'tell me something new'
        ecommerce_module.requests.get = lambda *args, **kwargs: _FakeResponse(200, {'products': []})
        result = whatsapp_module.process_incoming_whatsapp(payload)
        assert result['processed'] == 1, result
        assert result['failed'] == 0, result
        assert captured_messages, 'expected a WhatsApp AI fallback reply to be sent'
        assert captured_messages[0]['message_text'] == 'AI fallback reply', captured_messages[0]['message_text']

        print('OK - store product reply and WhatsApp webhook reply both work')
    finally:
        ecommerce_module.requests.get = original_get
        whatsapp_module.send_whatsapp_message = original_send
        whatsapp_module.get_chat_response = original_chat
