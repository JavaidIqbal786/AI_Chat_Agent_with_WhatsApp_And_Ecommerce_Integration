"""Application configuration loaded from environment variables."""

import os
import sys
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Runtime configuration values."""

    # MUST be changed in production.
    FLASK_SECRET_KEY = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')
    SECRET_KEY = FLASK_SECRET_KEY

    FLASK_ENV = os.getenv('FLASK_ENV', 'development')

    FLASK_DEBUG = os.getenv('FLASK_DEBUG', 'True').lower() in ('true', '1', 'yes')
    DEBUG = FLASK_DEBUG

    GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '')
    GOOGLE_CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET', '')
    GOOGLE_REDIRECT_URI = os.getenv('GOOGLE_REDIRECT_URI', 'http://localhost:5000/auth/callback')

    MODEL_API_KEY = os.getenv('MODEL_API_KEY', os.getenv('GROQ_API_KEY', ''))
    MODEL_API_URL = os.getenv('MODEL_API_URL', os.getenv('GROQ_API_URL', 'https://api.groq.com/openai/v1/chat/completions'))
    MODEL_NAME = os.getenv('MODEL_NAME', os.getenv('GROQ_MODEL', 'openai/gpt-oss-20b'))
    MODEL_MAX_TOKENS = int(os.getenv('MODEL_MAX_TOKENS', os.getenv('GROQ_MAX_TOKENS', '1024')))
    MODEL_TEMPERATURE = float(os.getenv('MODEL_TEMPERATURE', os.getenv('GROQ_TEMPERATURE', '0.7')))

    GROQ_API_KEY = MODEL_API_KEY
    GROQ_API_URL = MODEL_API_URL
    GROQ_MODEL = MODEL_NAME
    GROQ_MAX_TOKENS = MODEL_MAX_TOKENS
    GROQ_TEMPERATURE = MODEL_TEMPERATURE

    _default_db_url = 'sqlite:///' + os.path.join(
        os.path.dirname(os.path.abspath(__file__)), 'database', 'ai_chat_agent.db'
    )
    _database_url = os.getenv('DATABASE_URL', _default_db_url)

    if _database_url.startswith('mysql://'):
        _database_url = _database_url.replace('mysql://', 'mysql+pymysql://', 1)

    SQLALCHEMY_DATABASE_URI = _database_url

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    FERNET_KEY = os.getenv('FERNET_KEY', '')

    WHATSAPP_PROVIDER = os.getenv('WHATSAPP_PROVIDER', 'meta').lower()
    WHATSAPP_API_VERSION = os.getenv('WHATSAPP_API_VERSION', 'v22.0')
    WHATSAPP_ACCESS_TOKEN = os.getenv('WHATSAPP_ACCESS_TOKEN', '')
    WHATSAPP_PHONE_NUMBER_ID = os.getenv('WHATSAPP_PHONE_NUMBER_ID', '')
    WHATSAPP_BUSINESS_ACCOUNT_ID = os.getenv('WHATSAPP_BUSINESS_ACCOUNT_ID', '')
    WHATSAPP_VERIFY_TOKEN = os.getenv('WHATSAPP_VERIFY_TOKEN', '')
    WHATSAPP_TEST_RECIPIENT = os.getenv('WHATSAPP_TEST_RECIPIENT', '')
    WHATSAPP_WEBHOOK_PUBLIC_BASE_URL = os.getenv('WHATSAPP_WEBHOOK_PUBLIC_BASE_URL', '')
    WHATSAPP_SEND_RETRY_ATTEMPTS = max(1, int(os.getenv('WHATSAPP_SEND_RETRY_ATTEMPTS', '2')))
    WHATSAPP_SEND_RETRY_BACKOFF_SECONDS = float(os.getenv('WHATSAPP_SEND_RETRY_BACKOFF_SECONDS', '1.5'))

    DAILY_FREE_LIMIT = int(os.getenv('DAILY_FREE_LIMIT', '100'))
    HOST = os.getenv('HOST', '0.0.0.0')
    PORT = int(os.getenv('PORT', '5000'))

    SESSION_TYPE = 'filesystem'
    SESSION_PERMANENT = True
    SESSION_USE_SIGNER = True
    SESSION_FILE_DIR = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), 'flask_session'
    )

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': 300,
        'pool_pre_ping': True,
    }

    @classmethod
    def validate(cls):
        """Validate required keys and warn/fail based on environment."""
        errors = []

        if cls.FLASK_ENV == 'production' and cls.FLASK_SECRET_KEY == 'dev-secret-key-change-in-production':
            errors.append(
                'FLASK_SECRET_KEY: You must set a strong secret key in production. '
                'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
            )

        if not cls.GOOGLE_CLIENT_ID:
            errors.append(
                'GOOGLE_CLIENT_ID: Missing. Get it from https://console.cloud.google.com/ '
                '→ APIs & Services → Credentials'
            )

        if not cls.GOOGLE_CLIENT_SECRET:
            errors.append(
                'GOOGLE_CLIENT_SECRET: Missing. Get it from https://console.cloud.google.com/ '
                '→ APIs & Services → Credentials'
            )

        if not cls.MODEL_API_KEY:
            errors.append(
                'MODEL_API_KEY: Missing. Set MODEL_API_KEY (or GROQ_API_KEY for backward compatibility).'
            )

        if not cls.FERNET_KEY:
            errors.append(
                'FERNET_KEY: Missing. API key encryption will use a derived key from FLASK_SECRET_KEY. '
                'For better security, generate one with: '
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            )

        if not cls.WHATSAPP_VERIFY_TOKEN:
            errors.append(
                'WHATSAPP_VERIFY_TOKEN: Missing. Required for Meta webhook verification at /webhooks/whatsapp.'
            )

        if errors:
            print('\n' + '=' * 60)
            print('  CONFIGURATION WARNINGS')
            print('=' * 60)
            for err in errors:
                print(f'  ⚠  {err}')
            print('=' * 60 + '\n')

            if cls.FLASK_ENV == 'production':
                critical_missing = not cls.GOOGLE_CLIENT_ID or not cls.GOOGLE_CLIENT_SECRET or not cls.MODEL_API_KEY
                if critical_missing:
                    print('FATAL: Critical configuration missing. Cannot start in production mode.')
                    sys.exit(1)
