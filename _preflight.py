"""Pre-flight check script — run from project root."""
import sys
print(f"Python: {sys.version}")

# Check 1: App factory
try:
    from app import create_app
    app = create_app()
    print(f"OK - App created, routes: {len(list(app.url_map.iter_rules()))}")
except Exception as e:
    print(f"FAIL - App factory: {e}")
    sys.exit(1)

# Check 2: Database
try:
    with app.app_context():
        from app.models import db, User, Message, DailyUsage, WhatsAppSettings, EcommerceSettings
        db.create_all()
        print("OK - Database tables created, all 5 models imported")
except Exception as e:
    print(f"FAIL - Database: {e}")

# Check 3: Config validation
import os
from dotenv import load_dotenv
load_dotenv()
required = ['FLASK_SECRET_KEY', 'FERNET_KEY', 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET']
missing = [k for k in required if not os.getenv(k)]
if not (os.getenv('MODEL_API_KEY') or os.getenv('GROQ_API_KEY')):
    missing.append('MODEL_API_KEY (or GROQ_API_KEY)')
if missing:
    print(f"WARN - Missing .env keys: {missing}")
else:
    print("OK - All required .env keys set")

# Check 4: WhatsApp Business API env configuration
from config import Config
if Config.WHATSAPP_ACCESS_TOKEN and Config.WHATSAPP_PHONE_NUMBER_ID and Config.WHATSAPP_VERIFY_TOKEN:
    print("OK - WhatsApp Business API environment variables are configured")
else:
    print("WARN - WhatsApp Business API is not fully configured (set WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_VERIFY_TOKEN)")

# Check 5: Model API quick test
try:
    import requests
    api_key = os.getenv('MODEL_API_KEY', '') or os.getenv('GROQ_API_KEY', '')
    api_url = os.getenv('MODEL_API_URL', '') or os.getenv('GROQ_API_URL', 'https://api.groq.com/openai/v1/chat/completions')
    model_name = os.getenv('MODEL_NAME', '') or os.getenv('GROQ_MODEL', 'openai/gpt-oss-20b')
    if api_key:
        resp = requests.post(
            api_url,
            headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
            json={'model': model_name, 'messages': [{'role': 'user', 'content': 'Say hello in one word'}], 'max_tokens': 10},
            timeout=15,
        )
        if resp.status_code == 200:
            word = resp.json()['choices'][0]['message']['content'].strip()
            print(f"OK - Model API works ({model_name}): '{word}'")
        else:
            print(f"WARN - Model API returned {resp.status_code}: {resp.text[:100]}")
    else:
        print("WARN - MODEL_API_KEY/GROQ_API_KEY not set")
except Exception as e:
    print(f"WARN - Model API test failed: {e}")

print("\nPre-flight checks complete.")
