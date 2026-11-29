"""Vercel ASGI entrypoint. Persistent data uses the connected PostgreSQL service."""

import os

os.environ.setdefault("ARCHFORGE_SERVERLESS", "1")
os.environ.setdefault("ARCHFORGE_AUTH_MODE", "accounts")
os.environ.setdefault("ARCHFORGE_COOKIE_SECURE", "1")

from archforge.app import app
