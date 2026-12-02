"""Compatibility entry point; the existing guard implementation remains shared."""
from src.utils.limits_per_minute import RateLimitGuard

__all__ = ['RateLimitGuard']
