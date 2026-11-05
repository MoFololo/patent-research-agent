from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.embedding_client import (  # noqa: E402
    EmbeddingClient,
    EmbeddingClientError,
)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
    )

    client = EmbeddingClient(
        base_url=os.getenv(
            "EMBEDDING_BASE_URL",
            "http://127.0.0.1:8002/v1",
        ),
        model=os.getenv(
            "EMBEDDING_MODEL",
            "Qwen/Qwen3-Embedding-4B",
        ),
        expected_dimension=int(
            os.getenv("EMBEDDING_DIMENSION", "2560")
        ),
        timeout_seconds=float(
            os.getenv("EMBEDDING_TIMEOUT_SECONDS", "60")
        ),
    )

    try:
        client.health_check()

        single_vector = client.embed(
            "A fictional public example of an optical wearable sensor."
        )

        batch_vectors = client.embed_many(
            [
                "A fictional solar-powered irrigation controller.",
                "A publicly known mechanical bicycle brake.",
            ]
        )
    except (EmbeddingClientError, ValueError) as exc:
        print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
        return 1

    print("SMOKE TEST PASSED")
    print(f"single_dimension={len(single_vector)}")
    print(f"batch_count={len(batch_vectors)}")
    print(f"batch_dimensions={[len(v) for v in batch_vectors]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())