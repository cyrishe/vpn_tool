"""Standalone /v1 mock for development only. Run control_plane.local for /v2."""

from .factory import create_app

app = create_app()
