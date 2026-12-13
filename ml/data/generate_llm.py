"""STUB: LLM-generated paraphrases, as the brief asked. Not run yet (no API key).

When a key exists (GEMINI_API_KEY), run `uv run python data/generate_llm.py`; it writes
data/llm_generated.jsonl. Then add those rows in build_dataset.py before dedup, spot-check
~50 by hand, and rebuild the split.
"""

import json
import os
import sys
from pathlib import Path

from seeds import LABELS, SEEDS

MODEL = os.environ.get("INFRAPILOT_LLM_MODEL", "gemini/gemini-flash-lite-latest")
PER_LABEL = 100


def main() -> int:
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY not set: skipping LLM generation (templated data is used).")
        return 0
    import litellm

    out = Path(__file__).parent / "llm_generated.jsonl"
    with out.open("w") as f:
        for label in LABELS:
            examples = "\n".join(f"- {s}" for s in SEEDS[label][:8])
            prompt = (
                f"Write {PER_LABEL} diverse, realistic one-line requests an engineer might type "
                f"to an infrastructure assistant whose correct intent is '{label}'. Vary tone, "
                f"length, jargon and detail; include a few with typos. Examples:\n{examples}\n"
                "Return a JSON list of strings only."
            )
            resp = litellm.completion(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                timeout=60,
                response_format={"type": "json_object"},
            )
            raw = json.loads(resp.choices[0].message.content)
            items = raw if isinstance(raw, list) else next(iter(raw.values()))
            for text in items:
                f.write(json.dumps({"text": text, "label": label, "source": "llm"}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
