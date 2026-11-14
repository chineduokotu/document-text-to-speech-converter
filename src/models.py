"""
Database Models & Monetization Schema for SaaS Audio Study Companion.

Supports:
- User accounts & tiers (Free, Pro, Enterprise)
- Character/Token usage tracking for rate limiting and billing
- Documents, page bookmarks, and saved audio exports
- Stripe Customer and Subscription ID mapping
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    Boolean,
    ForeignKey,
    Float,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=True)  # Null if using OAuth (Google/GitHub)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Subscription & Billing (Stripe)
    stripe_customer_id = Column(String(128), unique=True, nullable=True)
    stripe_subscription_id = Column(String(128), unique=True, nullable=True)
    tier = Column(String(32), default="free")  # 'free', 'pro', 'enterprise'
    subscription_status = Column(String(32), default="active")  # 'active', 'past_due', 'canceled'

    # Quota & Usage Tracking
    monthly_character_quota = Column(Integer, default=50000)  # Free: 50k chars/mo
    characters_used_this_month = Column(Integer, default=0)
    quota_reset_date = Column(DateTime, default=datetime.utcnow)

    # Relationships
    documents = relationship("UserDocument", back_populates="owner", cascade="all, delete-orphan")
    audio_exports = relationship("AudioExport", back_populates="user", cascade="all, delete-orphan")

    def has_quota(self, char_count: int) -> bool:
        if self.tier in ["pro", "enterprise"]:
            return True
        return (self.characters_used_this_month + char_count) <= self.monthly_character_quota


class UserDocument(Base):
    __tablename__ = "user_documents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    file_storage_url = Column(String(512), nullable=True)  # S3 or Cloudflare R2 URL
    total_pages = Column(Integer, default=0)
    total_words = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    # Study State
    last_read_page = Column(Integer, default=1)
    chapter_summary = Column(Text, nullable=True)

    owner = relationship("User", back_populates="documents")


class AudioExport(Base):
    __tablename__ = "audio_exports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    voice_used = Column(String(64), nullable=False)
    provider = Column(String(32), default="openai")  # 'elevenlabs', 'openai', 'gtts'
    audio_storage_url = Column(String(512), nullable=False)  # S3 or Cloudflare R2 MP3 link
    duration_seconds = Column(Float, default=0.0)
    character_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="audio_exports")

