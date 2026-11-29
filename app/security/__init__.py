"""Security foundation: response headers, request ids, safe errors, body limits, rate limits,
output leak guard, transcript clean-up.

install(app, settings) is called once from create_app. Everything else here is a library the
the rest of the app calls (leakguard before speaking, policy.build_messages for every LLM prompt,
sanitize before storing text, ratelimit as a route dependency).
"""

from .headers import install

__all__ = ["install"]
