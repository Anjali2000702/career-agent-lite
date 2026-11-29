"""Show which Gemini text models your API key can use.

Run with:  python -m llm.list_models
"""

from embeddings.gemini import get_client


def main() -> None:
    client = get_client()
    rows = []
    for model in client.models.list():
        actions = model.supported_actions or []
        name = (model.name or "").removeprefix("models/")
        if "generateContent" in actions and "flash" in name and "image" not in name:
            rows.append((name, model.display_name or ""))
    print(f"{len(rows)} Flash text models available to your key:\n")
    for name, display in sorted(rows):
        print(f"  {name:45} {display}")


if __name__ == "__main__":
    main()
