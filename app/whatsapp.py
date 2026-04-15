"""
app/whatsapp.py - WhatsApp Business API (Meta Cloud API) webhook and messaging helpers.
"""

from datetime import datetime
import re
import threading
import time

import requests
from flask import current_app

from app.chat import (
    check_and_enforce_limit,
    get_chat_response,
    get_conversation_history,
    save_message,
)
from app.models import User, WhatsAppSettings, WhatsAppInboundEvent, db, increment_usage
from app.settings import decrypt_api_key
from app.ecommerce import build_store_assistant_support
from config import Config


_PROCESSED_INBOUND_IDS = {}
_PROCESSED_INBOUND_LOCK = threading.Lock()
_PROCESSED_INBOUND_TTL_SECONDS = 60 * 20

_BUSINESS_DISPLAY_NUMBER_CACHE = {}
_BUSINESS_DISPLAY_NUMBER_LOCK = threading.Lock()
_BUSINESS_DISPLAY_NUMBER_TTL_SECONDS = 60 * 60

_GREETING_TEXTS = {
    'hi',
    'hello',
    'hey',
    'salam',
    'assalamualaikum',
    'assalam o alaikum',
}


def verify_webhook_token(token):
    """Return True if webhook verify token matches configuration."""
    expected = (Config.WHATSAPP_VERIFY_TOKEN or '').strip()
    provided = (token or '').strip()
    return bool(expected and provided and expected == provided)


def get_whatsapp_credentials(preferred_user_id=None):
    """
    Resolve WhatsApp API credentials from env and/or saved user settings.

    Env vars are used first. If missing, falls back to active settings rows.
    """
    phone_number_id = (Config.WHATSAPP_PHONE_NUMBER_ID or '').strip()
    access_token = (Config.WHATSAPP_ACCESS_TOKEN or '').strip()

    settings = None
    if preferred_user_id:
        # In tenant mode, prefer this user's credentials over global env defaults.
        settings = WhatsAppSettings.query.filter_by(user_id=preferred_user_id, is_active=True).first()
        if settings:
            phone_number_id = (settings.phone_number or '').strip() or phone_number_id
            decrypted_token = decrypt_api_key(settings.api_key_encrypted)
            access_token = decrypted_token or access_token
    elif not (phone_number_id and access_token):
        settings = WhatsAppSettings.query.filter_by(is_active=True).order_by(WhatsAppSettings.updated_at.desc()).first()
        if settings:
            if not phone_number_id:
                phone_number_id = (settings.phone_number or '').strip()
            if not access_token:
                access_token = decrypt_api_key(settings.api_key_encrypted)

    return {
        'phone_number_id': phone_number_id,
        'access_token': access_token,
        'api_version': (Config.WHATSAPP_API_VERSION or 'v22.0').strip() or 'v22.0',
    }


def _get_business_display_digits(phone_number_id, access_token, api_version):
    """Return the business display phone as digits for same-number safeguards."""
    if not phone_number_id or not access_token:
        return ''

    cache_key = f'{api_version}:{phone_number_id}'
    now = time.time()

    with _BUSINESS_DISPLAY_NUMBER_LOCK:
        cached = _BUSINESS_DISPLAY_NUMBER_CACHE.get(cache_key)
        if cached and (now - cached['ts']) < _BUSINESS_DISPLAY_NUMBER_TTL_SECONDS:
            return cached['digits']

    try:
        info_resp = requests.get(
            f'https://graph.facebook.com/{api_version}/{phone_number_id}',
            params={
                'access_token': access_token,
                'fields': 'display_phone_number',
            },
            timeout=10,
        )
        if info_resp.status_code != 200:
            return ''

        display_phone = (info_resp.json() or {}).get('display_phone_number', '')
        digits = re.sub(r'\D', '', display_phone)
        if digits:
            with _BUSINESS_DISPLAY_NUMBER_LOCK:
                _BUSINESS_DISPLAY_NUMBER_CACHE[cache_key] = {
                    'digits': digits,
                    'ts': now,
                }
        return digits
    except Exception:
        return ''


def _extract_whatsapp_error_message(response):
    """Extract a readable Meta API error message from an HTTP response."""
    error_message = response.text
    error_code = None

    try:
        err = response.json().get('error', {})
        error_code = err.get('code')
        details = (err.get('error_data') or {}).get('details', '')
        base_message = err.get('message', error_message)
        if details:
            error_message = f'{base_message} | {details}'
        else:
            error_message = base_message

        if error_code == 100:
            error_message += (
                ' | Ensure recipient is not your business number and is allowed in Meta app test settings.'
            )
    except Exception:
        pass

    return error_message, error_code


def _safe_log(level, message, *args):
    """Log safely even if no Flask app context is active."""
    try:
        getattr(current_app.logger, level)(message, *args)
    except Exception:
        pass


def send_whatsapp_message(to_number, message_text, phone_number_id='', access_token='', preferred_user_id=None):
    """Send a text message through WhatsApp Cloud API."""
    creds = get_whatsapp_credentials(preferred_user_id=preferred_user_id)
    phone_number_id = (phone_number_id or creds['phone_number_id']).strip()
    access_token = (access_token or creds['access_token']).strip()
    api_version = creds['api_version']

    recipient = re.sub(r'\D', '', to_number or '')
    if not recipient:
        return {'success': False, 'message': 'Missing recipient number.'}

    if not phone_number_id or not access_token:
        return {
            'success': False,
            'message': 'Missing WhatsApp credentials. Set WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID or save active WhatsApp settings.',
        }

    business_digits = _get_business_display_digits(phone_number_id, access_token, api_version)
    if business_digits and recipient == business_digits:
        return {
            'success': False,
            'message': (
                'Cannot send WhatsApp message to the same business number. '
                'Use a different customer/tester number.'
            ),
        }

    url = f'https://graph.facebook.com/{api_version}/{phone_number_id}/messages'
    payload = {
        'messaging_product': 'whatsapp',
        'to': recipient,
        'type': 'text',
        'text': {'body': message_text[:4096]},
    }

    max_attempts = max(1, int(getattr(Config, 'WHATSAPP_SEND_RETRY_ATTEMPTS', 2) or 2))
    retry_backoff = max(0.0, float(getattr(Config, 'WHATSAPP_SEND_RETRY_BACKOFF_SECONDS', 1.5) or 1.5))
    last_error_message = 'Unknown send failure.'

    for attempt in range(1, max_attempts + 1):
        try:
            response = requests.post(
                url,
                headers={
                    'Authorization': f'Bearer {access_token}',
                    'Content-Type': 'application/json',
                },
                json=payload,
                timeout=20,
            )

            if 200 <= response.status_code < 300:
                return {'success': True, 'message': 'Sent'}

            error_message, error_code = _extract_whatsapp_error_message(response)
            last_error_message = f'WhatsApp Cloud API error: {error_message}'

            transient_status = response.status_code in (429, 500, 502, 503, 504)
            if transient_status and attempt < max_attempts:
                _safe_log(
                    'warning',
                    'WhatsApp send retry attempt %s/%s for recipient=%s status=%s error_code=%s',
                    attempt,
                    max_attempts,
                    recipient,
                    response.status_code,
                    error_code,
                )
                if retry_backoff > 0:
                    time.sleep(retry_backoff * attempt)
                continue

            return {'success': False, 'message': last_error_message}

        except requests.exceptions.Timeout:
            last_error_message = 'Timeout when sending WhatsApp message.'
            if attempt < max_attempts:
                _safe_log(
                    'warning',
                    'WhatsApp send timeout retry attempt %s/%s for recipient=%s',
                    attempt,
                    max_attempts,
                    recipient,
                )
                if retry_backoff > 0:
                    time.sleep(retry_backoff * attempt)
                continue
            return {'success': False, 'message': last_error_message}

        except requests.exceptions.ConnectionError:
            last_error_message = 'Connection error while calling WhatsApp Cloud API.'
            if attempt < max_attempts:
                _safe_log(
                    'warning',
                    'WhatsApp send connection retry attempt %s/%s for recipient=%s',
                    attempt,
                    max_attempts,
                    recipient,
                )
                if retry_backoff > 0:
                    time.sleep(retry_backoff * attempt)
                continue
            return {'success': False, 'message': last_error_message}

        except Exception as exc:
            last_error_message = f'Unexpected send error: {exc}'
            return {'success': False, 'message': last_error_message}

    return {'success': False, 'message': last_error_message}


def _extract_text_messages(payload):
    """Yield incoming text messages from a Meta webhook payload."""
    for entry in payload.get('entry', []) or []:
        for change in entry.get('changes', []) or []:
            value = change.get('value', {}) or {}
            metadata = value.get('metadata', {}) or {}
            recipient_phone_number_id = (metadata.get('phone_number_id') or '').strip()
            for message in value.get('messages', []) or []:
                if message.get('type') != 'text':
                    continue
                body = ((message.get('text') or {}).get('body') or '').strip()
                sender = (message.get('from') or '').strip()
                message_id = (message.get('id') or '').strip()
                if body and sender:
                    yield sender, body, message_id, recipient_phone_number_id


def _is_duplicate_inbound_message(message_id, sender=''):
    """Return True if a webhook message id was already processed recently."""
    if not message_id:
        return False

    now = time.time()
    with _PROCESSED_INBOUND_LOCK:
        # prune expired ids
        expired = [mid for mid, ts in _PROCESSED_INBOUND_IDS.items() if now - ts > _PROCESSED_INBOUND_TTL_SECONDS]
        for mid in expired:
            _PROCESSED_INBOUND_IDS.pop(mid, None)

        if message_id in _PROCESSED_INBOUND_IDS:
            return True

    existing = WhatsAppInboundEvent.query.filter_by(message_id=message_id).first()
    if existing:
        with _PROCESSED_INBOUND_LOCK:
            _PROCESSED_INBOUND_IDS[message_id] = now
        return True

    try:
        db.session.add(WhatsAppInboundEvent(
            message_id=message_id,
            sender=re.sub(r'\D', '', sender or ''),
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        # Handle race conditions where another worker inserted this ID first.
        if WhatsAppInboundEvent.query.filter_by(message_id=message_id).first():
            with _PROCESSED_INBOUND_LOCK:
                _PROCESSED_INBOUND_IDS[message_id] = now
            return True

    with _PROCESSED_INBOUND_LOCK:
        _PROCESSED_INBOUND_IDS[message_id] = now
    return False


def _resolve_owner_user_id(recipient_phone_number_id):
    """Resolve the owning local user from the recipient Meta Phone Number ID."""
    normalized_phone_number_id = re.sub(r'\D', '', recipient_phone_number_id or '')
    if not normalized_phone_number_id:
        return None

    configured_phone_number_id = re.sub(r'\D', '', Config.WHATSAPP_PHONE_NUMBER_ID or '')

    matches = WhatsAppSettings.query.filter_by(
        phone_number=normalized_phone_number_id,
        is_active=True,
    ).all()
    if len(matches) != 1:
        if len(matches) > 1:
            current_app.logger.error(
                'Ambiguous WhatsApp ownership for phone_number_id=%s (matches=%s)',
                normalized_phone_number_id,
                len(matches),
            )

        if configured_phone_number_id and normalized_phone_number_id == configured_phone_number_id:
            default_owner = User.query.filter(
                ~User.google_id.like('whatsapp:%'),
                ~User.email.like('%@example.com'),
            ).order_by(User.last_login.desc(), User.created_at.asc()).first()

            if not default_owner:
                default_owner = User.query.filter(
                    ~User.google_id.like('whatsapp:%'),
                ).order_by(User.last_login.desc(), User.created_at.asc()).first()

            if default_owner:
                current_app.logger.warning(
                    'Using fallback WhatsApp owner user_id=%s for configured phone_number_id=%s',
                    default_owner.id,
                    normalized_phone_number_id,
                )
                return default_owner.id

        return None

    return matches[0].user_id


def _get_or_create_whatsapp_user(sender_number, owner_user_id):
    """
    Create a synthetic local user for WhatsApp sender numbers.

    This lets incoming WhatsApp messages use the same chat/history/limits pipeline.
    """
    normalized = re.sub(r'\D', '', sender_number or '')
    google_id = f'whatsapp:{owner_user_id}:{normalized}'

    user = User.query.filter_by(google_id=google_id).first()
    if not user:
        # Backward compatibility for previously single-tenant WhatsApp identities.
        legacy_google_id = f'whatsapp:{normalized}'
        user = User.query.filter_by(google_id=legacy_google_id).first()
        if user:
            user.google_id = google_id

    if user:
        user.last_login = datetime.utcnow()
        db.session.commit()
        return user

    user = User(
        google_id=google_id,
        email=f'whatsapp-{owner_user_id}-{normalized}@local.invalid',
        name=f'WhatsApp {normalized}',
        profile_picture='',
        created_at=datetime.utcnow(),
        last_login=datetime.utcnow(),
        is_premium=False,
    )
    db.session.add(user)
    db.session.commit()
    return user


def process_incoming_whatsapp(payload):
    """
    Process inbound webhook messages and send AI-generated replies.

    Returns a dict summary for logging and API responses.
    """
    processed = 0
    failed = 0

    for sender, text, message_id, recipient_phone_number_id in _extract_text_messages(payload):
        _safe_log(
            'info',
            'Inbound WhatsApp message id=%s from=%s phone_number_id=%s chars=%s',
            message_id,
            sender,
            recipient_phone_number_id,
            len(text or ''),
        )

        if _is_duplicate_inbound_message(message_id, sender=sender):
            current_app.logger.info('Skipping duplicate inbound WhatsApp message id=%s', message_id)
            continue

        owner_user_id = _resolve_owner_user_id(recipient_phone_number_id)
        if not owner_user_id:
            failed += 1
            current_app.logger.warning(
                'Skipping inbound WhatsApp message with unmapped phone_number_id=%s from=%s',
                recipient_phone_number_id,
                sender,
            )
            continue

        processed += 1

        try:
            user = _get_or_create_whatsapp_user(sender, owner_user_id)
            normalized_sender = re.sub(r'\D', '', sender)
            session_id = f'whatsapp:{owner_user_id}:{normalized_sender}'
            reply_source = 'limit'

            limit_info = check_and_enforce_limit(user.id)
            if not limit_info['allowed']:
                reply_text = (
                    'You have reached your daily free limit. '
                    'Please upgrade to Premium for unlimited access.'
                )
            else:
                history = get_conversation_history(user.id, session_id, limit=20)
                save_message(user.id, session_id, 'user', text)

                normalized_text = ' '.join(text.lower().split())
                if normalized_text in _GREETING_TEXTS:
                    reply_source = 'greeting'
                    reply_text = 'Hi! I am here. How can I help you today?'
                    save_message(user.id, session_id, 'assistant', reply_text)
                    increment_usage(user.id)
                else:
                    # Use the integration owner's store configuration for WhatsApp support.
                    store_support = build_store_assistant_support(owner_user_id, text, allow_global_fallback=False)
                    if store_support.get('direct_reply'):
                        reply_source = 'store'
                        reply_text = store_support['direct_reply']
                        save_message(user.id, session_id, 'assistant', reply_text)
                        increment_usage(user.id)
                    else:
                        ai_result = get_chat_response(
                            text,
                            history,
                            user.id,
                            extra_system_context=store_support.get('system_context', ''),
                            request_timeout=10,
                            max_retries=1,
                        )
                        if ai_result.get('success'):
                            reply_source = 'ai'
                            reply_text = (ai_result.get('response') or '').strip() or 'I could not generate a response.'
                            save_message(user.id, session_id, 'assistant', reply_text)
                            increment_usage(user.id)
                        else:
                            reply_source = 'ai-error'
                            reply_text = ai_result.get('response') or 'I am having trouble right now. Please try again shortly.'

            send_result = send_whatsapp_message(sender, reply_text, preferred_user_id=owner_user_id)
            if not send_result.get('success'):
                current_app.logger.warning(
                    'Owner-specific WhatsApp send failed for user_id=%s: %s. Retrying with fallback credentials.',
                    owner_user_id,
                    send_result.get('message', 'unknown error'),
                )
                fallback_send_result = send_whatsapp_message(sender, reply_text)
                if fallback_send_result.get('success'):
                    send_result = fallback_send_result

            if not send_result.get('success'):
                failed += 1
                current_app.logger.error(
                    'Failed to send WhatsApp reply id=%s from=%s owner_user_id=%s source=%s error=%s',
                    message_id,
                    sender,
                    owner_user_id,
                    reply_source,
                    send_result.get('message', 'unknown error'),
                )
            else:
                _safe_log(
                    'info',
                    'WhatsApp reply sent id=%s from=%s owner_user_id=%s source=%s session_id=%s',
                    message_id,
                    sender,
                    owner_user_id,
                    reply_source,
                    session_id,
                )

        except Exception:
            failed += 1
            current_app.logger.exception('Failed to process incoming WhatsApp message from %s', sender)

    return {'processed': processed, 'failed': failed}
