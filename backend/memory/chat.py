"""Chat in the terminal and watch your preferences being remembered.

Run with:  python -m memory.chat --user anjali
Type a message, press Enter. Empty line or "quit" to exit.
"""

import argparse
import logging

from db.connection import get_connection
from db.users_repo import load_preferences, save_preferences
from embeddings.gemini import get_client
from llm.gemini_text import generate_structured
from memory.extract import describe_changes, update_preferences
from memory.models import Preferences


def main() -> None:
    parser = argparse.ArgumentParser(description="Talk to the preference memory.")
    parser.add_argument("--user", default="demo", help="user id to load and save")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    client = get_client()

    def generate(system: str, prompt: str) -> Preferences:
        return generate_structured(client, system, prompt, Preferences)

    with get_connection(register_vectors=False) as connection:
        prefs = load_preferences(connection, args.user)
        connection.commit()  # don't hold a transaction open while the user types
        print(f"Loaded preferences for '{args.user}':")
        print(f"  {prefs.summary or '(nothing yet)'}\n")

        while True:
            message = input("You: ").strip()
            if not message or message.lower() in {"quit", "exit"}:
                break
            updated = update_preferences(prefs, message, generate)
            save_preferences(connection, args.user, updated)
            connection.commit()

            print(f"\nElip-lite: {updated.summary}")
            for change in describe_changes(prefs, updated) or ["(no changes)"]:
                print(f"  {change}")
            print()
            prefs = updated

    print("\nSaved. Final preferences:")
    print(prefs.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
