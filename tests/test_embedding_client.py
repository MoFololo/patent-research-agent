from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.request import Request

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.embedding_client import EmbeddingClient  # noqa: E402


class _FakeOpener:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = iter(responses)
        self.requests: list[Request] = []

    def open(self, request: Request, *, timeout: float) -> io.BytesIO:
        self.requests.append(request)
        return io.BytesIO(json.dumps(next(self.responses)).encode("utf-8"))


class EmbeddingClientTest(unittest.TestCase):
    def test_health_check_and_embeddings(self) -> None:
        fake_opener = _FakeOpener(
            [
                {"data": [{"id": "Qwen/Qwen3-Embedding-4B"}]},
                {
                    "data": [
                        {
                            "index": 0,
                            "embedding": [0.0] * 2560,
                        }
                    ]
                },
                {
                    "data": [
                        {
                            "index": 0,
                            "embedding": [0.0] * 2560,
                        },
                        {
                            "index": 1,
                            "embedding": [1.0] * 2560,
                        },
                    ]
                },
            ]
        )

        with patch(
            "patent_agent.embedding_client.build_opener",
            return_value=fake_opener,
        ):
            client = EmbeddingClient(max_retries=0)

        client.health_check()
        single = client.embed("public test text")
        batch = client.embed_many(["first public text", "second public text"])

        self.assertEqual(len(single), 2560)
        self.assertEqual([len(vector) for vector in batch], [2560, 2560])
        self.assertEqual(batch[0][0], 0.0)
        self.assertEqual(batch[1][0], 1.0)

        health_request, single_request, batch_request = fake_opener.requests
        self.assertEqual(health_request.method, "GET")
        self.assertEqual(
            health_request.full_url,
            "http://127.0.0.1:8002/v1/models",
        )
        self.assertEqual(single_request.method, "POST")
        self.assertEqual(
            single_request.full_url,
            "http://127.0.0.1:8002/v1/embeddings",
        )
        self.assertEqual(
            json.loads(single_request.data),
            {
                "model": "Qwen/Qwen3-Embedding-4B",
                "input": ["public test text"],
                "encoding_format": "float",
            },
        )
        self.assertEqual(
            json.loads(batch_request.data)["input"],
            ["first public text", "second public text"],
        )

    def test_rejects_non_loopback_base_url(self) -> None:
        with self.assertRaisesRegex(ValueError, "must use 127.0.0.1"):
            EmbeddingClient(base_url="http://example.com:8002/v1")


if __name__ == "__main__":
    unittest.main()
