"""AI transport modules.

OpenRouter is the only AI transport. TTS providers live separately under
``services/tts_providers/``; the TTS dispatcher is at ``services/tts.py``.
"""

from . import openrouter

__all__ = ["openrouter"]
