"""
Shared Groq LLM client for devops-ai-toolkit.
All tools import ask_groq() from this module.
"""

import os
from groq import Groq
from dotenv import load_dotenv

load_dotenv()


def ask_groq(system_prompt: str, user_message: str, max_tokens: int = 1024) -> str:
    """
    Send a prompt to Groq (llama-3.3-70b-versatile) and return the response text.

    Args:
        system_prompt: The system-level instruction for the model.
        user_message: The user-facing content / data to analyze.
        max_tokens: Maximum tokens in the response (default 1024).

    Returns:
        The model's response as a plain string.

    Raises:
        SystemExit: If GROQ_API_KEY is missing or the API call fails.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        print("\n[ERROR] GROQ_API_KEY environment variable is not set.")
        print("  1. Get a free key at https://console.groq.com")
        print("  2. Add it to your .env file: GROQ_API_KEY=gsk_...")
        raise SystemExit(1)

    client = Groq(api_key=api_key)

    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"\n[ERROR] Groq API call failed: {e}")
        raise SystemExit(1)
