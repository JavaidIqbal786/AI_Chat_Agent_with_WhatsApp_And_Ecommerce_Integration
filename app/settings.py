"""
app/settings.py — WhatsApp & E-commerce Integration Settings Logic

This module provides:
- Fernet encryption/decryption for API keys stored in the database
- API key masking for safe display in the UI
- Save/retrieve WhatsApp and e-commerce settings
- Validation functions for settings inputs
- Connection testing for WhatsApp Business API (Meta Cloud API) and e-commerce APIs

Encryption:
    API keys are encrypted using Fernet symmetric encryption before database storage.
    If a FERNET_KEY is set in .env, it is used directly.
    Otherwise, a key is derived from FLASK_SECRET_KEY using SHA-256.

Usage:
    from app.settings import encrypt_api_key, decrypt_api_key, mask_api_key
"""

import re
import base64
import hashlib

import requests
from cryptography.fernet import Fernet

from config import Config
from app.models import db, WhatsAppSettings, EcommerceSettings


# ============================================================
# ENCRYPTION / DECRYPTION
# ============================================================

def _get_fernet():
    """
    Create a Fernet cipher instance for encrypting/decrypting API keys.
    Uses FERNET_KEY from config if available, otherwise derives one from FLASK_SECRET_KEY.

    Returns:
        Fernet: Cipher instance
    """
    fernet_key = Config.FERNET_KEY
    if fernet_key:
        # Use the configured Fernet key directly
        # Ensure it's properly base64-url-safe encoded (32 bytes)
        try:
            return Fernet(fernet_key.encode() if isinstance(fernet_key, str) else fernet_key)
        except Exception:
            pass

    # Fallback: derive a key from FLASK_SECRET_KEY using SHA-256
    secret = Config.FLASK_SECRET_KEY or 'default-insecure-key'
    key_bytes = hashlib.sha256(secret.encode()).digest()
    fernet_key_derived = base64.urlsafe_b64encode(key_bytes)
    return Fernet(fernet_key_derived)


def encrypt_api_key(plain_key):
    """
    Encrypt an API key using Fernet before storing in the database.

    Args:
        plain_key (str): The plaintext API key

    Returns:
        str: Encrypted API key (base64 string)
    """
    if not plain_key:
        return ''
    fernet = _get_fernet()
    encrypted = fernet.encrypt(plain_key.encode('utf-8'))
    return encrypted.decode('utf-8')


def decrypt_api_key(encrypted_key):
    """
    Decrypt an API key retrieved from the database.

    Args:
        encrypted_key (str): Encrypted API key (base64 string)

    Returns:
        str: Plaintext API key, or empty string on failure
    """
    if not encrypted_key:
        return ''
    try:
        fernet = _get_fernet()
        decrypted = fernet.decrypt(encrypted_key.encode('utf-8'))
        return decrypted.decode('utf-8')
    except Exception:
        return ''


def mask_api_key(plain_key):
    """
    Return a masked version of an API key for safe display in the UI.
    Shows only the last 4 characters, with the rest replaced by bullets.

    Args:
        plain_key (str): The plaintext API key

    Returns:
        str: Masked key (e.g. 'sk-••••••••••••••••xYz3')

    Examples:
        >>> mask_api_key('sk-1234567890abcdef')
        'sk-••••••••••••cdef'
        >>> mask_api_key('abc')
        '•••'
    """
    if not plain_key:
        return ''

    if len(plain_key) <= 4:
        return '•' * len(plain_key)

    visible_chars = 4
    # Keep masked output compact in UI to avoid long overflow lines.
    masked_length = min(12, max(4, len(plain_key) - visible_chars))
    return '•' * masked_length + plain_key[-visible_chars:]


# ============================================================
# WHATSAPP SETTINGS
# ============================================================

class WhatsAppOwnershipConflictError(ValueError):
    """Raised when a WhatsApp Phone Number ID is already assigned to another user."""


def save_whatsapp_settings(user_id, phone_number, api_key):
    """
    Encrypt and save/update WhatsApp settings in the database.

    Args:
        user_id (int): The user's internal ID
        phone_number (str): WhatsApp phone number (international format)
        api_key (str): Plaintext API key (will be encrypted)

    Returns:
        WhatsAppSettings: The saved settings object
    """
    phone_number_id = re.sub(r'\D', '', phone_number or '')
    api_key = (api_key or '').strip()
    if not phone_number_id:
        raise ValueError('Phone Number ID is required.')

    conflicting_settings = WhatsAppSettings.query.filter(
        WhatsAppSettings.user_id != user_id,
        WhatsAppSettings.phone_number == phone_number_id,
        WhatsAppSettings.is_active.is_(True),
    ).first()
    if conflicting_settings:
        raise WhatsAppOwnershipConflictError(
            'This WhatsApp Phone Number ID is already connected to another account.'
        )

    settings = WhatsAppSettings.query.filter_by(user_id=user_id).first()
    if settings:
        # Update existing settings
        settings.phone_number = phone_number_id
        if api_key:
            settings.api_key_encrypted = encrypt_api_key(api_key)
        settings.is_active = True
    else:
        if not api_key:
            raise ValueError('Access token is required for first-time WhatsApp setup.')
        # Create new settings
        settings = WhatsAppSettings(
            user_id=user_id,
            phone_number=phone_number_id,
            api_key_encrypted=encrypt_api_key(api_key),
            is_active=True,
        )
        db.session.add(settings)

    db.session.commit()
    return settings


def get_whatsapp_settings(user_id):
    """
    Return WhatsApp settings for a user with the API key masked for display.
    The encrypted key is decrypted and then masked — the plaintext is never exposed.

    Args:
        user_id (int): The user's internal ID

    Returns:
        dict or None: Settings dict with masked API key, or None if not configured
    """
    settings = WhatsAppSettings.query.filter_by(user_id=user_id).first()
    if not settings:
        return None

    # Decrypt to mask, then discard the plaintext
    plain_key = decrypt_api_key(settings.api_key_encrypted)
    masked_key = mask_api_key(plain_key)
    phone_number_id = re.sub(r'\D', '', settings.phone_number or '')

    return {
        'id': settings.id,
        'user_id': settings.user_id,
        'phone_number': phone_number_id,
        'api_key_masked': masked_key,
        'is_active': settings.is_active,
        'created_at': settings.created_at.isoformat() if settings.created_at else None,
        'updated_at': settings.updated_at.isoformat() if settings.updated_at else None,
    }


# ============================================================
# E-COMMERCE SETTINGS
# ============================================================

def save_ecommerce_settings(user_id, store_type, store_url, api_key):
    """
    Encrypt and save/update e-commerce settings in the database.

    Args:
        user_id (int): The user's internal ID
        store_type (str): 'shopify', 'woocommerce', or 'other'
        store_url (str): The store's URL
        api_key (str): Plaintext API key (will be encrypted)

    Returns:
        EcommerceSettings: The saved settings object
    """
    api_key = (api_key or '').strip()

    settings = EcommerceSettings.query.filter_by(user_id=user_id).first()
    if settings:
        # Update existing settings
        settings.store_type = store_type
        settings.store_url = store_url
        if api_key:
            settings.api_key_encrypted = encrypt_api_key(api_key)
        settings.is_active = True
    else:
        if not api_key:
            raise ValueError('API key is required for first-time e-commerce setup.')
        # Create new settings
        settings = EcommerceSettings(
            user_id=user_id,
            store_type=store_type,
            store_url=store_url,
            api_key_encrypted=encrypt_api_key(api_key),
            is_active=True,
        )
        db.session.add(settings)

    db.session.commit()
    return settings


def get_ecommerce_settings(user_id):
    """
    Return e-commerce settings for a user with the API key masked for display.

    Args:
        user_id (int): The user's internal ID

    Returns:
        dict or None: Settings dict with masked API key, or None if not configured
    """
    settings = EcommerceSettings.query.filter_by(user_id=user_id).first()
    if not settings:
        return None

    # Decrypt to mask, then discard the plaintext
    plain_key = decrypt_api_key(settings.api_key_encrypted)
    masked_key = mask_api_key(plain_key)

    return {
        'id': settings.id,
        'user_id': settings.user_id,
        'store_type': settings.store_type,
        'store_url': settings.store_url,
        'api_key_masked': masked_key,
        'is_active': settings.is_active,
        'created_at': settings.created_at.isoformat() if settings.created_at else None,
        'updated_at': settings.updated_at.isoformat() if settings.updated_at else None,
    }


# ============================================================
# VALIDATION
# ============================================================

def validate_whatsapp_settings(phone_number, api_key, require_api_key=True):
    """
    Validate WhatsApp Business API settings before saving.

    Args:
        phone_number (str): Phone Number ID from Meta dashboard
        api_key (str): Permanent access token

    Args:
        require_api_key (bool): When False, allows blank API key for update operations.

    Returns:
        list: List of error strings (empty if valid)
    """
    errors = []
    normalized_phone_number = re.sub(r'\D', '', phone_number or '')

    if not normalized_phone_number:
        errors.append('Phone Number ID is required.')
    elif not re.match(r'^\d{10,20}$', normalized_phone_number):
        errors.append('Phone Number ID must be 10-20 digits from Meta WhatsApp API Setup.')

    if require_api_key and (not api_key or not api_key.strip()):
        errors.append('Access token is required.')
    elif api_key and api_key.strip() and len(api_key.strip()) < 20:
        errors.append('Access token seems too short. Please verify your credentials.')

    return errors


def validate_ecommerce_settings(store_type, store_url, api_key, require_api_key=True):
    """
    Validate e-commerce settings before saving.

    Args:
        store_type (str): Platform type ('shopify', 'woocommerce', 'other')
        store_url (str): Store URL
        api_key (str): Store API key

    Args:
        require_api_key (bool): When False, allows blank API key for update operations.

    Returns:
        list: List of error strings (empty if valid)
    """
    errors = []

    valid_types = ['shopify', 'woocommerce', 'other']
    if not store_type or store_type not in valid_types:
        errors.append(f'Store type must be one of: {", ".join(valid_types)}.')

    if not store_url or not store_url.strip():
        errors.append('Store URL is required.')
    elif not re.match(r'^https?://', store_url.strip()):
        errors.append('Store URL must start with http:// or https://.')

    if require_api_key and (not api_key or not api_key.strip()):
        errors.append('API key is required.')
    elif api_key and api_key.strip() and len(api_key.strip()) < 5:
        errors.append('API key seems too short. Please verify your credentials.')

    return errors


# ============================================================
# CONNECTION TESTING
# ============================================================

def test_whatsapp_connection(user_id, test_recipient_override=''):
    """
    Send a test WhatsApp message via Meta WhatsApp Cloud API to verify connectivity.
    Uses saved user settings (Phone Number ID + access token) and either:
    - test_recipient_override (if provided), or
    - WHATSAPP_TEST_RECIPIENT from environment.

    Args:
        user_id (int): The user's internal ID

    Args:
        test_recipient_override (str): Optional recipient number for one-off test.

    Returns:
        dict: {'success': bool, 'message': str}
    """
    # Resolve active credentials (env first, then saved active settings)
    from app.whatsapp import get_whatsapp_credentials
    creds = get_whatsapp_credentials(preferred_user_id=user_id)
    access_token = (creds.get('access_token') or '').strip()
    phone_number_id = re.sub(r'\D', '', creds.get('phone_number_id') or '')
    test_recipient = (test_recipient_override or Config.WHATSAPP_TEST_RECIPIENT or '').strip()

    if not access_token or not phone_number_id:
        return {
            'success': False,
            'message': 'WhatsApp Cloud API settings are incomplete. Save Phone Number ID and Access Token first.',
        }

    if not test_recipient:
        return {
            'success': False,
            'message': 'Provide a test recipient number or set WHATSAPP_TEST_RECIPIENT in .env to run a connection test.',
        }

    recipient_digits = re.sub(r'\D', '', test_recipient)
    if not re.match(r'^\d{10,20}$', recipient_digits):
        return {
            'success': False,
            'message': 'Test recipient must be 10-20 digits in international format (for example: 923001234567).',
        }

    # Cloud API cannot send a test message to the same business number.
    # Detect this case early and return a clear instruction.
    try:
        info_resp = requests.get(
            f'https://graph.facebook.com/{Config.WHATSAPP_API_VERSION}/{phone_number_id}',
            params={
                'access_token': access_token,
                'fields': 'display_phone_number',
            },
            timeout=10,
        )
        if info_resp.status_code == 200:
            display_phone = (info_resp.json() or {}).get('display_phone_number', '')
            business_digits = re.sub(r'\D', '', display_phone)
            if business_digits and recipient_digits and business_digits == recipient_digits:
                return {
                    'success': False,
                    'message': (
                        'Test recipient is the same as your business number. '
                        'Use a different customer WhatsApp number to test outbound messages.'
                    ),
                }
    except Exception:
        # Non-fatal: continue to send attempt if metadata lookup fails.
        pass

    try:
        # Meta WhatsApp Cloud API endpoint
        url = f'https://graph.facebook.com/{Config.WHATSAPP_API_VERSION}/{phone_number_id}/messages'

        # Send a test message
        response = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {access_token}',
                'Content-Type': 'application/json',
            },
            json={
                'messaging_product': 'whatsapp',
                'to': recipient_digits,
                'type': 'text',
                'text': {
                    'body': 'Test message from AI Chat Agent. Your WhatsApp Business API integration is working!',
                },
            },
            timeout=15,
        )

        if 200 <= response.status_code < 300:
            return {'success': True, 'message': 'Test message sent successfully! Check your WhatsApp.'}
        else:
            error_detail = ''
            try:
                err = response.json().get('error', {})
                details = (err.get('error_data') or {}).get('details', '')
                base_message = err.get('message', response.text)
                if details:
                    error_detail = f'{base_message} | {details}'
                else:
                    error_detail = base_message

                if err.get('code') == 100:
                    error_detail += (
                        ' | Ensure the recipient is a different customer number, '
                        'uses international digits format, and is allowed in your Meta app settings.'
                    )
            except Exception:
                error_detail = response.text
            return {'success': False, 'message': f'WhatsApp Cloud API error: {error_detail}'}

    except requests.exceptions.Timeout:
        return {'success': False, 'message': 'Connection timed out. Please try again.'}
    except requests.exceptions.ConnectionError:
        return {'success': False, 'message': 'Could not connect to WhatsApp Cloud API. Check your internet connection.'}
    except Exception as e:
        return {'success': False, 'message': f'Unexpected error: {str(e)}'}


def get_whatsapp_health(user_id, test_recipient_override=''):
    """Run WhatsApp integration health checks and return detailed diagnostics."""
    from app.whatsapp import get_whatsapp_credentials

    checks = []

    def add_check(name, ok, detail, required=True):
        checks.append({
            'name': name,
            'ok': bool(ok),
            'required': bool(required),
            'detail': detail,
        })

    creds = get_whatsapp_credentials(preferred_user_id=user_id)
    access_token = (creds.get('access_token') or '').strip()
    phone_number_id = re.sub(r'\D', '', creds.get('phone_number_id') or '')
    api_version = (creds.get('api_version') or Config.WHATSAPP_API_VERSION or 'v22.0').strip()

    has_creds = bool(access_token and phone_number_id)
    add_check(
        'Credentials configured',
        has_creds,
        'Phone Number ID and Access Token are set.' if has_creds else 'Missing Phone Number ID or Access Token.',
        required=True,
    )

    display_phone = ''
    business_digits = ''
    if has_creds:
        try:
            info_resp = requests.get(
                f'https://graph.facebook.com/{api_version}/{phone_number_id}',
                params={
                    'access_token': access_token,
                    'fields': 'display_phone_number,verified_name,quality_rating',
                },
                timeout=10,
            )
            if info_resp.status_code == 200:
                info_data = info_resp.json() or {}
                display_phone = (info_data.get('display_phone_number') or '').strip()
                business_digits = re.sub(r'\D', '', display_phone)
                quality = (info_data.get('quality_rating') or 'unknown').strip()
                add_check(
                    'Phone number lookup',
                    True,
                    f'Display phone: {display_phone or "N/A"} (quality: {quality}).',
                    required=True,
                )
            else:
                add_check(
                    'Phone number lookup',
                    False,
                    f'Meta returned {info_resp.status_code}: {info_resp.text[:180]}',
                    required=True,
                )
        except Exception as exc:
            add_check('Phone number lookup', False, f'Lookup failed: {exc}', required=True)
    else:
        add_check('Phone number lookup', False, 'Skipped because credentials are incomplete.', required=True)

    test_recipient = (test_recipient_override or Config.WHATSAPP_TEST_RECIPIENT or '').strip()
    recipient_digits = re.sub(r'\D', '', test_recipient)
    if not recipient_digits:
        add_check(
            'Test recipient configured',
            False,
            'No test recipient provided. Use Settings test recipient field or WHATSAPP_TEST_RECIPIENT in .env.',
            required=False,
        )
    else:
        recipient_valid = bool(re.match(r'^\d{10,20}$', recipient_digits))
        add_check(
            'Test recipient format',
            recipient_valid,
            'Recipient format is valid.' if recipient_valid else 'Recipient must be 10-20 digits in international format.',
            required=False,
        )

        if business_digits:
            not_same = recipient_digits != business_digits
            add_check(
                'Recipient differs from business number',
                not_same,
                'Recipient is different from business number.' if not_same else 'Recipient is the same as business number; replies will be blocked by Meta.',
                required=False,
            )

    webhook_base = (Config.WHATSAPP_WEBHOOK_PUBLIC_BASE_URL or '').strip().rstrip('/')
    if webhook_base:
        verify_token = (Config.WHATSAPP_VERIFY_TOKEN or '').strip()
        try:
            verify_resp = requests.get(
                f'{webhook_base}/webhooks/whatsapp',
                params={
                    'hub.mode': 'subscribe',
                    'hub.verify_token': verify_token,
                    'hub.challenge': 'healthcheck',
                },
                timeout=10,
            )
            verify_ok = verify_resp.status_code == 200 and (verify_resp.text or '').strip() == 'healthcheck'
            add_check(
                'Public webhook URL verify',
                verify_ok,
                'Webhook verification endpoint is reachable.' if verify_ok else f'Webhook verify failed with {verify_resp.status_code}: {verify_resp.text[:160]}',
                required=False,
            )
        except Exception as exc:
            add_check('Public webhook URL verify', False, f'Webhook verify request failed: {exc}', required=False)
    else:
        add_check(
            'Public webhook URL verify',
            False,
            'WHATSAPP_WEBHOOK_PUBLIC_BASE_URL is not set; callback health cannot be auto-checked.',
            required=False,
        )

    waba_id = (Config.WHATSAPP_BUSINESS_ACCOUNT_ID or '').strip()
    if waba_id and access_token:
        try:
            sub_resp = requests.get(
                f'https://graph.facebook.com/{api_version}/{waba_id}/subscribed_apps',
                params={'access_token': access_token},
                timeout=10,
            )
            if sub_resp.status_code == 200:
                subscribed = len((sub_resp.json() or {}).get('data', []))
                add_check(
                    'WABA subscribed apps',
                    subscribed > 0,
                    f'Subscribed apps count: {subscribed}.',
                    required=False,
                )
            else:
                add_check(
                    'WABA subscribed apps',
                    False,
                    f'Meta returned {sub_resp.status_code}: {sub_resp.text[:180]}',
                    required=False,
                )
        except Exception as exc:
            add_check('WABA subscribed apps', False, f'Subscription lookup failed: {exc}', required=False)
    else:
        add_check(
            'WABA subscribed apps',
            False,
            'WHATSAPP_BUSINESS_ACCOUNT_ID or access token is missing; subscription cannot be auto-checked.',
            required=False,
        )

    required_failures = [c for c in checks if c['required'] and not c['ok']]
    warnings = [c for c in checks if (not c['required']) and not c['ok']]
    healthy = len(required_failures) == 0

    if healthy and not warnings:
        summary = 'WhatsApp health check passed.'
    elif healthy:
        summary = 'WhatsApp core checks passed with warnings.'
    else:
        summary = 'WhatsApp health check failed. Resolve required errors first.'

    return {
        'healthy': healthy,
        'summary': summary,
        'checks': checks,
        'context': {
            'phone_number_id': phone_number_id,
            'display_phone_number': display_phone,
            'api_version': api_version,
            'webhook_public_base_url': webhook_base,
            'test_recipient': recipient_digits,
        },
    }


def test_ecommerce_connection(user_id):
    """
    Test the e-commerce API connection by making a lightweight GET request.
    - Shopify: GET /admin/api/2024-01/shop.json
    - WooCommerce: GET /wp-json/wc/v3/system_status

    Args:
        user_id (int): The user's internal ID

    Returns:
        dict: {'success': bool, 'message': str}
    """
    # Load user's e-commerce settings
    settings = EcommerceSettings.query.filter_by(user_id=user_id).first()
    if not settings:
        return {'success': False, 'message': 'No e-commerce settings configured.'}

    # Decrypt the API key
    api_key = decrypt_api_key(settings.api_key_encrypted)
    if not api_key:
        return {'success': False, 'message': 'Could not decrypt API key. Please re-save your settings.'}

    store_url = settings.store_url.rstrip('/')
    store_type = settings.store_type

    def _request_once():
        if store_type == 'shopify':
            # Shopify Admin API — test endpoint
            test_url = f'{store_url}/admin/api/2024-01/shop.json'
            return requests.get(
                test_url,
                headers={'X-Shopify-Access-Token': api_key},
                timeout=15,
            )

        if store_type == 'woocommerce':
            # WooCommerce REST API — test endpoint
            # API key format is typically: consumer_key:consumer_secret
            parts = api_key.split(':')
            if len(parts) == 2:
                auth = (parts[0], parts[1])
            else:
                auth = (api_key, '')

            test_url = f'{store_url}/wp-json/wc/v3/system_status'
            return requests.get(
                test_url,
                auth=auth,
                timeout=15,
            )

        # Generic test — just check if the URL is reachable
        return requests.get(
            store_url,
            headers={'Authorization': f'Bearer {api_key}'},
            timeout=15,
        )

    response = None
    for attempt in range(3):
        try:
            response = _request_once()
            break
        except requests.exceptions.Timeout:
            if attempt == 2:
                return {'success': False, 'message': 'Connection timed out. Please check your store URL.'}
        except requests.exceptions.ConnectionError:
            if attempt == 2:
                return {'success': False, 'message': 'Could not connect to the store. Please verify the URL.'}
        except Exception as e:
            return {'success': False, 'message': f'Unexpected error: {str(e)}'}

    try:
        if response.status_code == 200:
            return {'success': True, 'message': f'Successfully connected to your {store_type} store!'}
        elif response.status_code == 401:
            return {'success': False, 'message': 'Authentication failed. Please check your API key.'}
        elif response.status_code == 404:
            return {'success': False, 'message': 'Store API endpoint not found. Please verify your store URL.'}
        else:
            return {'success': False, 'message': f'Store returned status {response.status_code}. Please check your settings.'}
    except Exception as e:
        return {'success': False, 'message': f'Unexpected error: {str(e)}'}
