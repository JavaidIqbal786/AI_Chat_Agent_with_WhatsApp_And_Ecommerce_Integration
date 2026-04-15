"""Chat engine and conversation persistence helpers."""

import time
import uuid
from datetime import datetime

import requests
from flask import current_app

from app.models import Message, User, db, get_daily_usage
from config import Config


SYSTEM_PROMPT = (
    "You are a helpful, friendly AI assistant. You help users with their questions "
    "clearly and concisely. If integrated with a business, you assist customers "
    "with product information, order status, and general support queries."
)


def get_chat_response(
    user_message,
    conversation_history,
    user_id,
    extra_system_context='',
    request_timeout=30,
    max_retries=3,
):
    """
    Send a message to the configured model API and return an AI response.
    """
    messages = _build_messages(user_message, conversation_history, extra_system_context)

    api_key = Config.MODEL_API_KEY
    api_url = Config.MODEL_API_URL
    model = Config.MODEL_NAME
    max_tokens = Config.MODEL_MAX_TOKENS
    temperature = Config.MODEL_TEMPERATURE

    if not api_key:
        return {
            'success': False,
            'response': 'AI service is not configured. Please set MODEL_API_KEY (or GROQ_API_KEY) in your .env file.',
            'usage': None,
        }

    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    payload = {
        'model': model,
        'messages': messages,
        'max_tokens': max_tokens,
        'temperature': temperature,
    }

    for attempt in range(max_retries):
        try:
            response = requests.post(
                api_url,
                headers=headers,
                json=payload,
                timeout=request_timeout,
            )

            if response.status_code == 429:
                wait_time = (2 ** attempt) + 1
                current_app.logger.warning(
                    f'Model API rate limited (attempt {attempt + 1}/{max_retries}), waiting {wait_time}s'
                )
                time.sleep(wait_time)
                continue

            if response.status_code >= 500:
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                return {
                    'success': False,
                    'response': 'The AI service is temporarily unavailable. Please try again shortly.',
                    'usage': None,
                }

            if response.status_code != 200:
                error_detail = ''
                try:
                    error_data = response.json()
                    error_detail = error_data.get('error', {}).get('message', response.text)
                except Exception:
                    error_detail = response.text
                return {
                    'success': False,
                    'response': f'AI service error ({response.status_code}): {error_detail}',
                    'usage': None,
                }

            result = response.json()
            choices = result.get('choices', [])
            if not choices:
                return {
                    'success': False,
                    'response': 'The AI returned an empty response. Please try again.',
                    'usage': None,
                }

            first_choice = choices[0] if isinstance(choices[0], dict) else {}
            message_payload = first_choice.get('message', {}) if isinstance(first_choice, dict) else {}
            ai_message = message_payload.get('content', '') if isinstance(message_payload, dict) else ''
            if not ai_message or not ai_message.strip():
                return {
                    'success': False,
                    'response': 'The AI returned an empty response. Please try again.',
                    'usage': None,
                }

            usage = result.get('usage', {})
            return {
                'success': True,
                'response': ai_message.strip(),
                'usage': usage,
            }

        except requests.exceptions.Timeout:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            return {
                'success': False,
                'response': 'The AI service timed out. Please try again.',
                'usage': None,
            }

        except requests.exceptions.ConnectionError:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            return {
                'success': False,
                'response': 'Could not connect to the AI service. Please check your internet connection.',
                'usage': None,
            }

        except Exception as e:
            current_app.logger.error(f'Unexpected chat error: {e}')
            return {
                'success': False,
                'response': 'An unexpected error occurred. Please try again.',
                'usage': None,
            }

    return {
        'success': False,
        'response': 'The AI service is currently unavailable after multiple attempts. Please try again later.',
        'usage': None,
    }


def get_conversation_history(user_id, session_id, limit=20):
    """
    Fetch the last `limit` messages for a user/session from the database.
    """
    query = Message.query.filter_by(user_id=user_id, session_id=session_id).order_by(Message.timestamp.asc())

    if limit:
        total = query.count()
        offset = max(0, total - limit)
        messages = query.offset(offset).limit(limit).all()
    else:
        messages = query.all()

    return [{'role': msg.role, 'content': msg.content} for msg in messages]


def save_message(user_id, session_id, role, content):
    """
    Save a chat message to the messages table.
    """
    message = Message(
        user_id=user_id,
        role=role,
        content=content,
        timestamp=datetime.utcnow(),
        session_id=session_id,
    )
    db.session.add(message)
    db.session.commit()
    return message


def check_and_enforce_limit(user_id):
    """
    Check whether the user is allowed to send another message.
    """
    user = User.query.get(user_id)
    if not user:
        return {
            'allowed': False,
            'count': 0,
            'limit': Config.DAILY_FREE_LIMIT,
            'is_premium': False,
        }

    usage = get_daily_usage(user_id)
    count = usage['count']

    if user.is_premium:
        return {
            'allowed': True,
            'count': count,
            'limit': -1,
            'is_premium': True,
        }

    limit = Config.DAILY_FREE_LIMIT
    return {
        'allowed': count < limit,
        'count': count,
        'limit': limit,
        'is_premium': False,
    }


def generate_session_id():
    """Generate a unique chat session ID using UUID4."""
    return str(uuid.uuid4())


def _build_messages(user_message, conversation_history=None, extra_system_context=''):
    """
    Build a messages array for the model API payload.
    """
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]

    if extra_system_context:
        messages.append({'role': 'system', 'content': extra_system_context})

    if conversation_history:
        for msg in conversation_history[-20:]:
            messages.append({'role': msg['role'], 'content': msg['content']})

    messages.append({'role': 'user', 'content': user_message})
    return messages
