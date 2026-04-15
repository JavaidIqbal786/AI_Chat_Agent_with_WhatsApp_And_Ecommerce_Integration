"""
app/models.py — SQLAlchemy ORM Models & Helper Functions

This module defines all database models using SQLAlchemy ORM:
- User: Google OAuth user accounts
- Message: Chat conversation history with session grouping
- DailyUsage: Daily message count tracking per user
- WhatsAppSettings: WhatsApp integration credentials (encrypted)
- EcommerceSettings: E-commerce integration credentials (encrypted)

Each model includes:
- to_dict() for JSON serialization
- __repr__ for debugging
- Relationships and back-references

Helper functions provide common database operations:
- get_or_create_user(): Upsert user on OAuth login
- get_daily_usage(): Get today's message count
- increment_usage(): Increment today's message counter
- reset_daily_usage_if_needed(): Auto-reset stale counters

Usage:
    from app.models import db, User, Message
    db.init_app(app)
"""

from datetime import datetime, date
from flask_sqlalchemy import SQLAlchemy

# Global SQLAlchemy instance — initialized in create_app()
db = SQLAlchemy()


# ============================================================
# MODEL: User
# ============================================================

class User(db.Model):
    """
    User account created via Google OAuth login.
    Stores profile info, premium status, and login timestamps.
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(255), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    profile_picture = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    is_premium = db.Column(db.Boolean, nullable=False, default=False)

    # Relationships
    messages = db.relationship('Message', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    daily_usages = db.relationship('DailyUsage', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    whatsapp_settings = db.relationship('WhatsAppSettings', backref='user', uselist=False, cascade='all, delete-orphan')
    ecommerce_settings = db.relationship('EcommerceSettings', backref='user', uselist=False, cascade='all, delete-orphan')

    def to_dict(self):
        """Serialize user to dictionary for JSON responses."""
        return {
            'id': self.id,
            'google_id': self.google_id,
            'email': self.email,
            'name': self.name,
            'profile_picture': self.profile_picture,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_login': self.last_login.isoformat() if self.last_login else None,
            'is_premium': self.is_premium,
        }

    def __repr__(self):
        return f'<User {self.id} {self.email}>'


# ============================================================
# MODEL: Message
# ============================================================

class Message(db.Model):
    """
    Individual chat message (user or assistant).
    Grouped by session_id to support multiple conversation threads.
    """
    __tablename__ = 'messages'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'user' or 'assistant'
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    session_id = db.Column(db.String(36), nullable=True, index=True)

    def to_dict(self):
        """Serialize message to dictionary for JSON responses."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'role': self.role,
            'content': self.content,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'session_id': self.session_id,
        }

    def __repr__(self):
        return f'<Message {self.id} {self.role} user={self.user_id}>'


# ============================================================
# MODEL: DailyUsage
# ============================================================

class DailyUsage(db.Model):
    """
    Tracks the number of messages a user sends per calendar day.
    Used to enforce the free tier daily limit (e.g. 100 messages/day).
    A new row is created for each user+date combination.
    """
    __tablename__ = 'daily_usage'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    message_count = db.Column(db.Integer, nullable=False, default=0)
    reset_at = db.Column(db.DateTime, nullable=True)

    # Unique constraint: one record per user per day
    __table_args__ = (db.UniqueConstraint('user_id', 'date', name='uq_user_date'),)

    def to_dict(self):
        """Serialize daily usage to dictionary for JSON responses."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'date': self.date.isoformat() if self.date else None,
            'message_count': self.message_count,
            'reset_at': self.reset_at.isoformat() if self.reset_at else None,
        }

    def __repr__(self):
        return f'<DailyUsage user={self.user_id} date={self.date} count={self.message_count}>'


# ============================================================
# MODEL: WhatsAppSettings
# ============================================================

class WhatsAppSettings(db.Model):
    """
    WhatsApp integration credentials for a user.
    API keys are stored encrypted (Fernet). Each user has at most one config.
    """
    __tablename__ = 'whatsapp_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    phone_number = db.Column(db.String(20), nullable=False)
    api_key_encrypted = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        """Serialize settings to dictionary (excludes encrypted key)."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'phone_number': self.phone_number,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f'<WhatsAppSettings user={self.user_id} active={self.is_active}>'


# ============================================================
# MODEL: EcommerceSettings
# ============================================================

class EcommerceSettings(db.Model):
    """
    E-commerce integration credentials for a user.
    Supports Shopify, WooCommerce, or other platforms.
    API keys are stored encrypted (Fernet). Each user has at most one config.
    """
    __tablename__ = 'ecommerce_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    store_type = db.Column(db.String(50), nullable=False)  # 'shopify', 'woocommerce', 'other'
    store_url = db.Column(db.String(500), nullable=False)
    api_key_encrypted = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        """Serialize settings to dictionary (excludes encrypted key)."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'store_type': self.store_type,
            'store_url': self.store_url,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f'<EcommerceSettings user={self.user_id} type={self.store_type}>'


# ============================================================
# MODEL: WhatsAppInboundEvent
# ============================================================

class WhatsAppInboundEvent(db.Model):
    """
    Tracks processed WhatsApp inbound message IDs for idempotency.
    Prevents duplicate replies when Meta retries old webhook deliveries.
    """
    __tablename__ = 'whatsapp_inbound_events'

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.String(255), unique=True, nullable=False, index=True)
    sender = db.Column(db.String(32), nullable=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    processed_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return f'<WhatsAppInboundEvent message_id={self.message_id}>'


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def init_db(app):
    """
    Initialize the database: create all tables if they don't exist.
    Called during app startup in the application factory.

    Args:
        app: Flask application instance
    """
    with app.app_context():
        db.create_all()


def get_or_create_user(google_id, email, name, profile_picture=None):
    """
    Find an existing user by Google ID, or create a new one.
    Updates profile info and last_login timestamp for returning users.

    Args:
        google_id (str): Google account unique identifier (sub claim)
        email (str): User's email address
        name (str): User's display name
        profile_picture (str): URL to Google profile picture

    Returns:
        User: The user object (existing or newly created)
    """
    now = datetime.utcnow()

    # Look up existing user by Google ID
    user = User.query.filter_by(google_id=google_id).first()

    if user:
        # Returning user — update profile info and last_login
        user.email = email
        user.name = name
        user.profile_picture = profile_picture
        user.last_login = now
        db.session.commit()
    else:
        # New user — create record
        user = User(
            google_id=google_id,
            email=email,
            name=name,
            profile_picture=profile_picture,
            created_at=now,
            last_login=now,
            is_premium=False,
        )
        db.session.add(user)
        db.session.commit()

    return user


def get_daily_usage(user_id):
    """
    Get today's message count for a user.
    Returns 0 if no usage record exists yet for today.

    Args:
        user_id (int): The user's internal ID

    Returns:
        dict: {'count': int, 'date': str}
    """
    today = date.today()
    usage = DailyUsage.query.filter_by(user_id=user_id, date=today).first()

    if usage:
        return {'count': usage.message_count, 'date': today.isoformat()}
    return {'count': 0, 'date': today.isoformat()}


def increment_usage(user_id):
    """
    Increment today's message counter for a user.
    Creates a new DailyUsage row if one doesn't exist for today.

    Args:
        user_id (int): The user's internal ID

    Returns:
        int: The new message count after incrementing
    """
    today = date.today()
    usage = DailyUsage.query.filter_by(user_id=user_id, date=today).first()

    if usage:
        # Increment existing counter
        usage.message_count += 1
    else:
        # Create new daily record
        usage = DailyUsage(
            user_id=user_id,
            date=today,
            message_count=1,
            reset_at=None,
        )
        db.session.add(usage)

    db.session.commit()
    return usage.message_count


def reset_daily_usage_if_needed(user_id):
    """
    Check if the user's daily usage needs to be reset (i.e. the date has changed).
    If a stale record from a previous day exists, it is left as-is (historical data).
    Today's record is created fresh automatically by increment_usage().

    Args:
        user_id (int): The user's internal ID

    Returns:
        bool: True if a new day has started (no record for today yet)
    """
    today = date.today()
    usage = DailyUsage.query.filter_by(user_id=user_id, date=today).first()
    return usage is None
