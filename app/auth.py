"""Google OAuth routes and session handling."""

from authlib.integrations.flask_client import OAuth
from flask import Blueprint, session, redirect, url_for, jsonify, current_app

from app.models import get_or_create_user

oauth = OAuth()
auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


def init_oauth(app):
    """
    Initialize the OAuth client and register Google as a provider.
    Called once during app startup in the application factory.

    Args:
        app: Flask application instance
    """
    oauth.init_app(app)
    oauth.register(
        name='google',
        client_id=app.config['GOOGLE_CLIENT_ID'],
        client_secret=app.config['GOOGLE_CLIENT_SECRET'],
        server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
        client_kwargs={
            'scope': 'openid email profile'
        }
    )


@auth_bp.route('/login')
def login():
    """
    Initiate Google OAuth login flow.
    Generates the authorization URL and redirects the user to Google.
    """
    configured_redirect_uri = (current_app.config.get('GOOGLE_REDIRECT_URI') or '').strip()
    redirect_uri = configured_redirect_uri or url_for('auth.callback', _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@auth_bp.route('/callback')
def callback():
    """
    Handle the OAuth callback from Google.
    Exchanges the authorization code for tokens, extracts user info,
    creates or updates the user in the database, and starts a session.

    Handles token exchange failures and missing profile data.
    """
    try:
        token = oauth.google.authorize_access_token()
    except Exception as e:
        current_app.logger.error(f'OAuth token exchange failed: {e}')
        return redirect(url_for('main.index'))

    user_info = token.get('userinfo')
    if not user_info:
        try:
            user_info = oauth.google.userinfo()
        except Exception as e:
            current_app.logger.error(f'Failed to fetch user info: {e}')
            return redirect(url_for('main.index'))

    if not user_info:
        current_app.logger.error('OAuth callback received no user info')
        return redirect(url_for('main.index'))

    google_id = user_info.get('sub', '')
    email = user_info.get('email', '')
    name = user_info.get('name', '')
    profile_picture = user_info.get('picture', '')

    if not google_id or not email:
        current_app.logger.error('OAuth callback missing google_id or email')
        return redirect(url_for('main.index'))

    user = get_or_create_user(
        google_id=google_id,
        email=email,
        name=name,
        profile_picture=profile_picture,
    )

    session.permanent = True
    session['user_id'] = user.id
    session['user_email'] = user.email
    session['user_name'] = user.name
    session['user_pic'] = user.profile_picture
    session.pop('chat_session_id', None)
    session['chat_user_id'] = user.id
    session['force_new_chat_session'] = True

    return redirect(url_for('main.chat'))


@auth_bp.route('/logout')
def logout():
    """
    Log the user out by clearing the Flask session.
    Redirects to the landing page.
    """
    session.clear()
    return redirect(url_for('main.index'))


@auth_bp.route('/status')
def status():
    """
    Return the current authentication status as JSON.
    Useful for frontend JavaScript to check if the user is logged in.

    Returns:
        JSON: {logged_in: bool, user: {id, email, name, picture} or null}
    """
    if 'user_id' in session:
        return jsonify({
            'logged_in': True,
            'user': {
                'id': session.get('user_id'),
                'email': session.get('user_email'),
                'name': session.get('user_name'),
                'picture': session.get('user_pic'),
            }
        })
    else:
        return jsonify({
            'logged_in': False,
            'user': None,
        })
