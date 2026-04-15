"""Shared Flask decorators and response/input helpers."""

import uuid
from functools import wraps
from datetime import datetime

from flask import session, redirect, url_for, jsonify
from markupsafe import escape


def _clear_auth_session():
    """Remove authentication and chat-session state from the Flask session."""
    for key in (
        'user_id',
        'user_email',
        'user_name',
        'user_pic',
        'chat_session_id',
        'chat_user_id',
        'force_new_chat_session',
    ):
        session.pop(key, None)


def login_required(f):
    """Redirect to landing page when no authenticated session exists."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user:
            _clear_auth_session()
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


def api_login_required(f):
    """Return 401 JSON when API calls are made without authentication."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user:
            _clear_auth_session()
            return jsonify({
                'success': False,
                'data': None,
                'error': 'Authentication required. Please log in.',
            }), 401
        return f(*args, **kwargs)
    return decorated_function


def format_response(success, data=None, error=None, status_code=200):
    """
    Build a standardized JSON response.

    Args:
        success (bool): Whether the operation succeeded
        data: Payload data (dict, list, or None)
        error (str): Error message if success is False
        status_code (int): HTTP status code

    Returns:
        tuple: (Response, status_code)
    """
    body = {
        'success': success,
        'data': data,
        'error': error,
    }
    return jsonify(body), status_code


def get_current_user():
    """
    Get the current user object from the database using the session user_id.

    Returns:
        User: SQLAlchemy User object, or None if not logged in
    """
    user_id = session.get('user_id')
    if not user_id:
        return None

    # Imported lazily to avoid circular imports.
    from app.models import User
    user = User.query.get(user_id)
    if not user:
        _clear_auth_session()
    return user


def generate_session_id():
    """Generate a UUID4 chat session identifier."""
    return str(uuid.uuid4())


def sanitize_input(text, max_length=2000):
    """
    Sanitize user input by stripping dangerous HTML tags and enforcing max length.

    Args:
        text (str): Raw user input
        max_length (int): Maximum allowed character count

    Returns:
        str: Cleaned and trimmed text
    """
    if not text:
        return ''

    text = text.strip()
    text = str(escape(text))
    text = text.replace('\x00', '')
    if len(text) > max_length:
        text = text[:max_length]

    return text


def format_timestamp(dt):
    """
    Format a datetime object to a human-readable string.

    Args:
        dt: datetime object or ISO format string

    Returns:
        str: Formatted string (e.g. "Mar 7, 2026 at 2:30 PM")
    """
    if dt is None:
        return ''

    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except (ValueError, TypeError):
            return dt

    return dt.strftime('%b %d, %Y at %I:%M %p')
