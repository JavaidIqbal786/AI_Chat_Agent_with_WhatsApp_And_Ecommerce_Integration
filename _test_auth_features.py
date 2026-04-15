"""Test authenticated features: chat, settings, premium."""
import os
import sys
from pathlib import Path

TEST_DB_PATH = (Path(__file__).resolve().parent / 'database' / 'test_suite.db').as_posix()
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB_PATH}'

sys.path.insert(0, '.')

from app import create_app
from app.models import db, User, Message, DailyUsage
from datetime import datetime

app = create_app()

with app.app_context():
    # Create a test user (simulating OAuth login)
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
        print(f'Created test user: id={user.id}, email={user.email}')
    else:
        print(f'Test user exists: id={user.id}, email={user.email}')

    # Test chat engine directly
    from app.chat import get_chat_response, check_and_enforce_limit, save_message, generate_session_id

    # Check limit
    limit_info = check_and_enforce_limit(user.id)
    print(f'\nLimit check: allowed={limit_info["allowed"]}, count={limit_info["count"]}, limit={limit_info["limit"]}')

    # Send a message to GroqCloud
    print('\nSending test message to GroqCloud...')
    result = get_chat_response('What is 2 + 2?', [], user.id)
    print(f'AI response success: {result["success"]}')
    if result['success']:
        print(f'AI says: {result["response"][:200]}')
    else:
        print(f'Error: {result["response"]}')

    # Save messages
    session_id = generate_session_id()
    save_message(user.id, session_id, 'user', 'What is 2 + 2?')
    if result['success']:
        save_message(user.id, session_id, 'assistant', result['response'])

    # Test settings encryption
    from app.settings import encrypt_api_key, decrypt_api_key, mask_api_key
    encrypted = encrypt_api_key('test_api_key_12345')
    decrypted = decrypt_api_key(encrypted)
    masked = mask_api_key(decrypted)
    print(f'\nEncryption test:')
    print(f'  Original: test_api_key_12345')
    print(f'  Encrypted: {encrypted[:30]}...')
    print(f'  Decrypted: {decrypted}')
    print(f'  Masked: {masked}')
    print(f'  Round-trip OK: {decrypted == "test_api_key_12345"}')

    # Test WhatsApp settings save
    from app.settings import save_whatsapp_settings, get_whatsapp_settings
    save_whatsapp_settings(user.id, '+1234567890', 'test_whatsapp_key_abc')
    wa = get_whatsapp_settings(user.id)
    print(f'\nWhatsApp settings: phone={wa["phone_number"]}, key_masked={wa["api_key_masked"]}')

    # Test E-commerce settings save
    from app.settings import save_ecommerce_settings, get_ecommerce_settings
    save_ecommerce_settings(user.id, 'shopify', 'https://test.myshopify.com', 'shopify_key_xyz')
    ec = get_ecommerce_settings(user.id)
    print(f'E-commerce settings: type={ec["store_type"]}, url={ec["store_url"]}, key_masked={ec["api_key_masked"]}')

    # DB stats
    print(f'\nDatabase stats:')
    print(f'  Users: {User.query.count()}')
    print(f'  Messages: {Message.query.count()}')
    print(f'  Daily usage records: {DailyUsage.query.count()}')

    print('\nAll authenticated feature tests complete.')
