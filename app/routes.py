"""Flask page routes, API routes, and WhatsApp webhook endpoints."""

import threading

from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, current_app

from app.utils import login_required, api_login_required, format_response, get_current_user, sanitize_input, generate_session_id
from app.chat import (
    get_chat_response,
    get_conversation_history,
    save_message,
    check_and_enforce_limit,
)
from app.models import db, Message, get_daily_usage, increment_usage
from app.settings import (
    get_whatsapp_settings,
    save_whatsapp_settings,
    WhatsAppOwnershipConflictError,
    get_ecommerce_settings,
    save_ecommerce_settings,
    validate_whatsapp_settings,
    validate_ecommerce_settings,
    test_whatsapp_connection,
    get_whatsapp_health,
    test_ecommerce_connection,
)
from app.whatsapp import verify_webhook_token, process_incoming_whatsapp
from app.ecommerce import build_store_assistant_support


main_bp = Blueprint('main', __name__)


def _ensure_active_session(user_id):
    """Ensure there is an active session; optionally force a fresh one after login."""
    current_session_id = (session.get('chat_session_id') or '').strip()
    current_owner_id = session.get('chat_user_id')

    # On fresh login we intentionally start a brand-new active chat session,
    # while older sessions remain available in history.
    if session.pop('force_new_chat_session', False):
        new_session_id = generate_session_id()
        session['chat_session_id'] = new_session_id
        session['chat_user_id'] = user_id
        return new_session_id

    if current_session_id and str(current_owner_id) == str(user_id):
        return current_session_id

    # Drop stale pointers before restoring from DB for this user.
    session.pop('chat_session_id', None)

    latest_message = Message.query.filter(
        Message.user_id == user_id,
        Message.session_id.isnot(None),
        Message.session_id != '',
    ).order_by(Message.timestamp.desc()).first()

    if latest_message and latest_message.session_id:
        session['chat_session_id'] = latest_message.session_id
    else:
        session['chat_session_id'] = generate_session_id()

    session['chat_user_id'] = user_id

    return session['chat_session_id']


def _process_whatsapp_async(app, payload):
    """Run inbound WhatsApp processing outside request lifecycle."""
    with app.app_context():
        try:
            process_incoming_whatsapp(payload)
        except Exception:
            app.logger.exception('Background WhatsApp processing failed')


@main_bp.route('/')
def index():
    """
    Landing page — shows login button if not authenticated,
    redirects to /chat if already logged in.
    """
    if 'user_id' in session:
        return redirect(url_for('main.chat'))
    return render_template('index.html')


@main_bp.route('/chat')
@login_required
def chat():
    """
    Main chat interface page.
    Initializes or retrieves the current chat session_id.
    Passes usage stats and limit info to the template.
    """
    user = get_current_user()

    # Keep active session across reloads; login can force a fresh session.
    active_session_id = _ensure_active_session(user.id)

    # Fetch usage stats for the template header
    usage = get_daily_usage(user.id)
    limit_info = check_and_enforce_limit(user.id)

    return render_template(
        'chat.html',
        user=user,
        usage=usage,
        limit=limit_info['limit'],
        session_id=active_session_id,
    )


@main_bp.route('/settings')
@login_required
def settings():
    """
    Settings page for WhatsApp and e-commerce integration configuration.
    Loads existing settings (with masked API keys) if available.
    """
    user = get_current_user()
    wa_settings = get_whatsapp_settings(user.id)
    ec_settings = get_ecommerce_settings(user.id)

    return render_template(
        'settings.html',
        user=user,
        wa_settings=wa_settings,
        ec_settings=ec_settings,
        wa_test_recipient=(current_app.config.get('WHATSAPP_TEST_RECIPIENT') or ''),
        wa_webhook_public_base_url=(current_app.config.get('WHATSAPP_WEBHOOK_PUBLIC_BASE_URL') or ''),
    )


@main_bp.route('/premium')
@login_required
def premium():
    """
    Premium upgrade information page with pricing tiers.
    """
    user = get_current_user()
    return render_template('premium.html', user=user)


@main_bp.route('/webhooks/whatsapp', methods=['GET'])
def whatsapp_webhook_verify():
    """
    Meta webhook verification endpoint.

    Meta sends hub.mode, hub.verify_token, and hub.challenge.
    Return the challenge when token matches WHATSAPP_VERIFY_TOKEN.
    """
    mode = request.args.get('hub.mode', '')
    token = request.args.get('hub.verify_token', '')
    challenge = request.args.get('hub.challenge', '')

    if mode == 'subscribe' and verify_webhook_token(token):
        return challenge, 200

    return 'Webhook verification failed.', 403


@main_bp.route('/webhooks/whatsapp', methods=['POST'])
def whatsapp_webhook_receive():
    """
    Receive inbound WhatsApp messages and dispatch AI replies.

    Always returns 200 for valid webhook payloads so Meta does not retry.
    """
    payload = request.get_json(silent=True) or {}

    # Ignore non-WhatsApp events without failing callback delivery.
    if payload.get('object') != 'whatsapp_business_account':
        return jsonify({'status': 'ignored'}), 200

    app_obj = current_app._get_current_object()
    threading.Thread(target=_process_whatsapp_async, args=(app_obj, payload), daemon=True).start()
    return jsonify({'status': 'accepted'}), 200


@main_bp.route('/api/chat', methods=['POST'])
@api_login_required
def api_chat():
    """
    Receive a user message, check the daily limit, get an AI response, save both,
    and return the response as JSON.

    Request Body:
        {"message": "Hello, how are you?"}

    Success Response (200):
        {"success": true, "data": {"response": "...", "count": 42, "limit": 100}}

    Limit Reached Response (429):
        {"success": false, "error": "Daily message limit reached.", "data": {"count": 100, "limit": 100}}
    """
    user = get_current_user()
    data = request.get_json()

    if not data or not data.get('message', '').strip():
        return format_response(False, error='Message cannot be empty.', status_code=400)

    user_message = sanitize_input(data['message'], max_length=4000)
    if not user_message:
        return format_response(False, error='Message cannot be empty after sanitization.', status_code=400)

    limit_info = check_and_enforce_limit(user.id)
    if not limit_info['allowed']:
        return format_response(
            False,
            data={'count': limit_info['count'], 'limit': limit_info['limit']},
            error='You have reached your daily message limit. Upgrade to Premium for unlimited access!',
            status_code=429,
        )

    session_id = _ensure_active_session(user.id)

    # Load prior conversation context before saving the new user message.
    # This avoids sending the latest user message twice to the AI API.
    conversation_history = get_conversation_history(user.id, session_id, limit=20)

    save_message(user.id, session_id, 'user', user_message)

    store_support = build_store_assistant_support(user.id, user_message)
    if store_support.get('direct_reply'):
        save_message(user.id, session_id, 'assistant', store_support['direct_reply'])
        new_count = increment_usage(user.id)
        return format_response(True, data={
            'response': store_support['direct_reply'],
            'count': new_count,
            'limit': limit_info['limit'],
        })

    ai_result = get_chat_response(
        user_message,
        conversation_history,
        user.id,
        extra_system_context=store_support.get('system_context', ''),
    )

    if ai_result['success']:
        save_message(user.id, session_id, 'assistant', ai_result['response'])
        new_count = increment_usage(user.id)

        return format_response(True, data={
            'response': ai_result['response'],
            'count': new_count,
            'limit': limit_info['limit'],
        })
    else:
        return format_response(
            False,
            error=ai_result['response'],
            status_code=500,
        )


@main_bp.route('/api/history', methods=['GET'])
@api_login_required
def api_history():
    """
    Return conversation history for the current session as JSON.

    Query Parameters:
        limit (int): Max messages to return (default: 50)
        offset (int): Number of messages to skip (default: 0)

    Response:
        {"success": true, "data": {"messages": [...], "total": 150, "session_id": "..."}}
    """
    user = get_current_user()
    session_id = _ensure_active_session(user.id)

    limit = request.args.get('limit', 50, type=int)
    offset = request.args.get('offset', 0, type=int)

    query = Message.query.filter_by(user_id=user.id, session_id=session_id) \
                         .order_by(Message.timestamp.asc())

    total = query.count()
    messages = query.offset(offset).limit(limit).all()

    return format_response(True, data={
        'messages': [msg.to_dict() for msg in messages],
        'total': total,
        'session_id': session_id,
    })


@main_bp.route('/api/history/sessions', methods=['GET'])
@api_login_required
def api_history_sessions():
    """Return recent chat sessions with preview text for the sidebar."""
    user = get_current_user()
    active_session_id = _ensure_active_session(user.id)
    limit = request.args.get('limit', 20, type=int)

    grouped_rows = db.session.query(
        Message.session_id,
        db.func.max(Message.timestamp).label('last_message_at'),
        db.func.count(Message.id).label('message_count'),
    ).filter(
        Message.user_id == user.id,
        Message.session_id.isnot(None),
        Message.session_id != '',
    ).group_by(Message.session_id).order_by(db.func.max(Message.timestamp).desc()).limit(limit).all()

    sessions_payload = []
    for row in grouped_rows:
        latest = Message.query.filter_by(user_id=user.id, session_id=row.session_id) \
            .order_by(Message.timestamp.desc()).first()

        preview = (latest.content if latest else '') or ''
        preview = preview.replace('\n', ' ').strip()

        sessions_payload.append({
            'session_id': row.session_id,
            'last_message_at': row.last_message_at.isoformat() if row.last_message_at else None,
            'message_count': int(row.message_count or 0),
            'preview': preview[:80],
            'is_active': row.session_id == active_session_id,
        })

    return format_response(True, data={
        'sessions': sessions_payload,
        'active_session_id': active_session_id,
    })


@main_bp.route('/api/history/session', methods=['POST'])
@api_login_required
def api_switch_history_session():
    """Switch active chat session so the UI can load previous conversations."""
    user = get_current_user()
    data = request.get_json() or {}
    session_id = (data.get('session_id') or '').strip()

    if not session_id:
        return format_response(False, error='session_id is required.', status_code=400)

    exists = Message.query.filter_by(user_id=user.id, session_id=session_id).first()
    if not exists:
        return format_response(False, error='Session not found.', status_code=404)

    session['chat_session_id'] = session_id
    session['chat_user_id'] = user.id
    return format_response(True, data={'session_id': session_id})


@main_bp.route('/api/history/session/delete', methods=['POST'])
@api_login_required
def api_delete_history_session():
    """Delete a chat session and all its messages for the current user only."""
    user = get_current_user()
    data = request.get_json() or {}
    session_id = (data.get('session_id') or '').strip()

    if not session_id:
        return format_response(False, error='session_id is required.', status_code=400)

    query = Message.query.filter_by(user_id=user.id, session_id=session_id)
    deleted_count = query.count()
    if deleted_count == 0:
        return format_response(False, error='Session not found.', status_code=404)

    query.delete(synchronize_session=False)
    db.session.commit()

    new_active_session_id = None
    current_session_id = (session.get('chat_session_id') or '').strip()
    if current_session_id == session_id:
        new_active_session_id = generate_session_id()
        session['chat_session_id'] = new_active_session_id
        session['chat_user_id'] = user.id

    return format_response(True, data={
        'deleted_count': deleted_count,
        'session_id': session_id,
        'new_active_session_id': new_active_session_id,
    })


@main_bp.route('/api/usage', methods=['GET'])
@api_login_required
def api_usage():
    """
    Return today's usage stats for the current user.

    Response:
        {"success": true, "data": {"count": 42, "limit": 100, "is_premium": false}}
    """
    user = get_current_user()
    usage = get_daily_usage(user.id)
    limit_info = check_and_enforce_limit(user.id)

    return format_response(True, data={
        'count': usage['count'],
        'limit': limit_info['limit'],
        'is_premium': limit_info['is_premium'],
    })


@main_bp.route('/api/new-session', methods=['POST'])
@api_login_required
def api_new_session():
    """
    Start a new chat session. Generates a new session_id and stores it
    in the Flask session. The old session's messages remain in the database.

    Response:
        {"success": true, "data": {"session_id": "new-uuid-here"}}
    """
    user = get_current_user()
    new_session_id = generate_session_id()
    session['chat_session_id'] = new_session_id
    session['chat_user_id'] = user.id

    return format_response(True, data={
        'session_id': new_session_id,
    })


@main_bp.route('/api/settings/whatsapp', methods=['GET'])
@api_login_required
def api_get_whatsapp():
    """
    Get current WhatsApp settings for the logged-in user.
    API key is masked for display.

    Response:
        {"success": true, "data": {"phone_number": "...", "api_key_masked": "••••xxxx", ...}}
    """
    user = get_current_user()
    settings = get_whatsapp_settings(user.id)

    if not settings:
        return format_response(True, data=None)

    return format_response(True, data=settings)


@main_bp.route('/api/settings/whatsapp', methods=['POST'])
@api_login_required
def api_save_whatsapp():
    """
    Save WhatsApp integration settings.

    Request Body:
        {"phone_number": "+1234567890", "api_key": "your-key"}
    """
    user = get_current_user()
    data = request.get_json()

    if not data:
        return format_response(False, error='Request body is required.', status_code=400)

    phone_number = data.get('phone_number', '').strip()
    api_key = data.get('api_key', '').strip()
    existing_settings = get_whatsapp_settings(user.id)

    errors = validate_whatsapp_settings(
        phone_number,
        api_key,
        require_api_key=existing_settings is None,
    )
    if errors:
        return format_response(False, error='; '.join(errors), status_code=400)

    try:
        save_whatsapp_settings(user.id, phone_number, api_key)
    except ValueError as exc:
        return format_response(False, error=str(exc), status_code=400)
    except WhatsAppOwnershipConflictError as exc:
        return format_response(False, error=str(exc), status_code=409)

    return format_response(True, data={'message': 'WhatsApp settings saved successfully.'})


@main_bp.route('/api/settings/test-whatsapp', methods=['POST'])
@api_login_required
def api_test_whatsapp():
    """
    Send a test WhatsApp message via WhatsApp Business API to verify the integration.

    Response:
        {"success": true/false, "data": {"message": "..."}}
    """
    user = get_current_user()
    data = request.get_json(silent=True) or {}
    recipient = (data.get('recipient') or '').strip()
    result = test_whatsapp_connection(user.id, test_recipient_override=recipient)

    status_code = 200 if result['success'] else 400
    return format_response(result['success'], data={'message': result['message']}, status_code=status_code)


@main_bp.route('/api/settings/health-whatsapp', methods=['POST'])
@api_login_required
def api_health_whatsapp():
    """Run WhatsApp health diagnostics and return detailed checks."""
    user = get_current_user()
    data = request.get_json(silent=True) or {}
    recipient = (data.get('recipient') or '').strip()
    result = get_whatsapp_health(user.id, test_recipient_override=recipient)
    return format_response(True, data=result, status_code=200)


@main_bp.route('/api/settings/ecommerce', methods=['GET'])
@api_login_required
def api_get_ecommerce():
    """
    Get current e-commerce settings for the logged-in user.
    API key is masked for display.

    Response:
        {"success": true, "data": {"store_type": "shopify", "store_url": "...", "api_key_masked": "••••xxxx", ...}}
    """
    user = get_current_user()
    settings = get_ecommerce_settings(user.id)

    if not settings:
        return format_response(True, data=None)

    return format_response(True, data=settings)


@main_bp.route('/api/settings/ecommerce', methods=['POST'])
@api_login_required
def api_save_ecommerce():
    """
    Save e-commerce integration settings.

    Request Body:
        {"store_type": "shopify", "store_url": "https://store.myshopify.com", "api_key": "your-key"}
    """
    user = get_current_user()
    data = request.get_json()

    if not data:
        return format_response(False, error='Request body is required.', status_code=400)

    store_type = data.get('store_type', '').strip()
    store_url = data.get('store_url', '').strip()
    api_key = data.get('api_key', '').strip()
    existing_settings = get_ecommerce_settings(user.id)

    errors = validate_ecommerce_settings(
        store_type,
        store_url,
        api_key,
        require_api_key=existing_settings is None,
    )
    if errors:
        return format_response(False, error='; '.join(errors), status_code=400)

    try:
        save_ecommerce_settings(user.id, store_type, store_url, api_key)
    except ValueError as exc:
        return format_response(False, error=str(exc), status_code=400)

    return format_response(True, data={'message': 'E-commerce settings saved successfully.'})


@main_bp.route('/api/settings/test-ecommerce', methods=['POST'])
@api_login_required
def api_test_ecommerce():
    """
    Test the e-commerce API connection using saved settings.

    Response:
        {"success": true/false, "data": {"message": "..."}}
    """
    user = get_current_user()
    result = test_ecommerce_connection(user.id)

    status_code = 200 if result['success'] else 400
    return format_response(result['success'], data={'message': result['message']}, status_code=status_code)


@main_bp.app_errorhandler(404)
def not_found_error(error):
    """Handle 404 Not Found errors."""
    if request.path.startswith('/api/'):
        return format_response(False, error='Resource not found.', status_code=404)
    return render_template('base.html'), 404


@main_bp.app_errorhandler(500)
def internal_error(error):
    """Handle 500 Internal Server errors."""
    db.session.rollback()
    if request.path.startswith('/api/'):
        return format_response(False, error='An internal server error occurred.', status_code=500)
    return render_template('base.html'), 500
