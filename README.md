# AI Chat Agent

Production-oriented Flask application for AI chat with Google OAuth, MySQL persistence, WhatsApp Cloud API webhook handling, and store-aware support (Shopify/WooCommerce).

## What This Project Does

- Authenticates users using Google OAuth 2.0.
- Provides a web chat experience backed by an OpenAI-compatible model API.
- Enforces daily free-tier usage limits with premium-user bypass.
- Stores chat history per user and per chat session.
- Lets each user securely connect:
  - WhatsApp Business Cloud API credentials
  - E-commerce store credentials (Shopify/WooCommerce/other)
- Uses store context to answer product/price and order-status requests in:
  - Web chat (`/api/chat`)
  - WhatsApp inbound webhook flow (`/webhooks/whatsapp`)
- Includes a Premium page with a demo checkout flow (Card/PayPal/UPI simulation).

## Tech Stack

- Backend: Flask, Flask-SQLAlchemy, Authlib, Flask-Session, Flask-Limiter
- Database: MySQL (recommended), SQLite fallback
- Integrations: Meta WhatsApp Cloud API, Shopify API, WooCommerce API
- Frontend: Jinja templates + vanilla JavaScript + CSS
- Security: Fernet encryption for stored integration API keys

## Repository Structure

```text
ai-chat-agent/
  app/
    __init__.py
    auth.py
    chat.py
    ecommerce.py
    models.py
    routes.py
    settings.py
    utils.py
    whatsapp.py
  database/
    schema.sql
  static/
    css/style.css
    js/chat.js
    js/settings.js
    js/premium.js
  templates/
    base.html
    index.html
    chat.html
    settings.html
    premium.html
  config.py
  run.py
  requirements.txt
  .env.example
  _preflight.py
  _test_endpoints.py
  _test_auth_features.py
  _test_browser_flow.py
  _validate_requirements.py
```

## Prerequisites

- Python 3.11+
- MySQL 8+ (recommended for local/production parity)
- Google OAuth credentials
- Model API key (OpenAI-compatible endpoint)
- Meta WhatsApp Cloud API credentials (optional, for WhatsApp features)

## Quick Start

### 1. Install dependencies

```powershell
pip install -r requirements.txt
```

### 2. Configure environment variables

Create `.env` from `.env.example` and set real values.

```powershell
copy .env.example .env
```

Minimum required values:

- `FLASK_SECRET_KEY`
- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `MODEL_API_KEY`
- `FERNET_KEY`

Recommended (MySQL):

- `DATABASE_URL=mysql+pymysql://root:<password>@127.0.0.1:3306/ai_chat_agent`

### 3. Initialize MySQL schema (optional but recommended)

```powershell
mysql -u root -p < database/schema.sql
```

### 4. Run the app

```powershell
python run.py
```

App URL: `http://localhost:5000`

## Core Configuration

### Model API (OpenAI-compatible)

Use the generic model variables:

- `MODEL_API_KEY`
- `MODEL_API_URL`
- `MODEL_NAME`
- `MODEL_MAX_TOKENS`
- `MODEL_TEMPERATURE`

Legacy `GROQ_*` variables are still supported as fallback.

### WhatsApp Cloud API

For webhook and send tests:

- `WHATSAPP_VERIFY_TOKEN`
- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_BUSINESS_ACCOUNT_ID` (recommended, enables subscribed-app diagnostics)
- `WHATSAPP_TEST_RECIPIENT`
- `WHATSAPP_WEBHOOK_PUBLIC_BASE_URL` (recommended, enables callback URL health verification)
- `WHATSAPP_SEND_RETRY_ATTEMPTS` and `WHATSAPP_SEND_RETRY_BACKOFF_SECONDS` (optional send retry tuning)

Webhook endpoints:

- Verify: `GET /webhooks/whatsapp`
- Receive: `POST /webhooks/whatsapp`

### E-commerce Integration

Saved per user from the Settings page:

- Store type: `shopify | woocommerce | other`
- Store URL
- API key (encrypted at rest)

## Functional Flows

### Web Chat

1. User sends message to `POST /api/chat`
2. Limit check runs (`daily_usage` + premium flag)
3. Store-support layer tries direct ecommerce answer:
   - Order status if order reference is found
   - Product list/context for product-related queries
4. If no direct store reply, model API is called
5. Messages are persisted in `messages`

### WhatsApp Inbound

1. Meta webhook payload arrives at `POST /webhooks/whatsapp`
2. Owner is resolved using `metadata.phone_number_id`
3. Synthetic sender user is scoped to owner + sender number
4. Same support pipeline is used (store-aware + AI fallback)
5. Reply is sent through WhatsApp Cloud API
6. Messages and usage are persisted

### Premium Demo Checkout

- `templates/premium.html` + `static/js/premium.js`
- Plan selection (Pro/Business)
- Payment method selection (Card/PayPal/UPI)
- Client-side validation and simulated success result
- No external payment gateway calls

## Database Notes

- SQLAlchemy models are in `app/models.py`.
- MySQL DDL with indexes and reporting views is in `database/schema.sql`.
- Credentials are encrypted using Fernet before persistence.
- `daily_usage` enforces one row per user/day via unique constraint.

## Verification and Test Commands

Run these from project root:

```powershell
python _preflight.py
python _test_endpoints.py
python _validate_requirements.py
python _test_auth_features.py
python _test_browser_flow.py
```

What each script covers:

- `_preflight.py`: app factory, DB init, env and model connectivity checks
- `_test_endpoints.py`: unauthenticated route and static asset smoke tests
- `_validate_requirements.py`: deterministic end-to-end requirement validation
- `_test_auth_features.py`: authenticated feature checks + encryption/settings save
- `_test_browser_flow.py`: session-based browser flow checks

## API Summary

### Auth and Pages

- `GET /`
- `GET /chat`
- `GET /settings`
- `GET /premium`
- `GET /auth/login`
- `GET /auth/callback`
- `GET /auth/logout`
- `GET /auth/status`

### Chat and History APIs

- `POST /api/chat`
- `GET /api/history`
- `GET /api/history/sessions`
- `POST /api/history/session`
- `POST /api/new-session`
- `GET /api/usage`

### Integration APIs

- `GET /api/settings/whatsapp`
- `POST /api/settings/whatsapp`
- `POST /api/settings/test-whatsapp`
- `POST /api/settings/health-whatsapp`
- `GET /api/settings/ecommerce`
- `POST /api/settings/ecommerce`
- `POST /api/settings/test-ecommerce`

## Security Considerations

- Never commit `.env`.
- Use strong `FLASK_SECRET_KEY` and `FERNET_KEY`.
- Restrict MySQL user permissions.
- Use HTTPS and secure proxy headers in production.
- Validate webhook source and token in production deployment.

## Deployment Notes

For production:

- Set `FLASK_ENV=production`
- Run behind Gunicorn/reverse proxy
- Use MySQL with backups and monitoring
- Configure real OAuth redirect URI and public WhatsApp webhook URL

## License

No license file is currently included in this repository.
