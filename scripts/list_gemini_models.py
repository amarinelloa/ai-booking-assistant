"""
List the Gemini models your API key can use for chat.

    python scripts/list_gemini_models.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google import genai  # noqa: E402

from booking_assistant import config  # noqa: E402


def main() -> None:
    if not config.GOOGLE_API_KEY:
        raise SystemExit("Set GOOGLE_API_KEY in .env first.")
    client = genai.Client(api_key=config.GOOGLE_API_KEY)
    for model in client.models.list():
        if "generateContent" in (model.supported_actions or []):
            print(model.name)


if __name__ == "__main__":
    main()
