from __future__ import annotations

import json
import logging
import math
import socket
import time
from collections.abc import Sequence
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import (
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

logger = logging.getLogger(__name__)

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
_RETRYABLE_STATUS_CODES = {408, 409, 429}


class EmbeddingClientError(RuntimeError):
    """Raised when the embedding service cannot return valid vectors."""


class _RejectRedirects(HTTPRedirectHandler):
    """Prevent a local endpoint from redirecting a request elsewhere."""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


class EmbeddingClient:
    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8002/v1",
        model: str = "Qwen/Qwen3-Embedding-4B",
        expected_dimension: int = 2560,
        timeout_seconds: float = 60.0,
        max_retries: int = 1,
    ) -> None:
        self.base_url = self._validate_base_url(base_url)
        self.model = model
        self.expected_dimension = expected_dimension
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

        if expected_dimension <= 0:
            raise ValueError("expected_dimension must be positive")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")

        # Ignore HTTP(S)_PROXY variables and never follow redirects. Both
        # protections keep embedding payloads on the configured loopback URL.
        self._opener = build_opener(ProxyHandler({}), _RejectRedirects())

    @staticmethod
    def _validate_base_url(base_url: str) -> str:
        try:
            parsed = urlparse(base_url)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("Invalid embedding base URL") from exc

        if parsed.scheme != "http":
            raise ValueError("Embedding base URL must use http on loopback")
        if parsed.hostname not in _LOOPBACK_HOSTS:
            raise ValueError(
                "Embedding base URL must use 127.0.0.1, ::1, or localhost"
            )
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Embedding base URL must not contain credentials")
        if port is None:
            raise ValueError("Embedding base URL must include an explicit port")
        if parsed.path.rstrip("/") != "/v1":
            raise ValueError("Embedding base URL path must be /v1")
        if parsed.params or parsed.query or parsed.fragment:
            raise ValueError(
                "Embedding base URL must not contain parameters, query, or fragment"
            )

        return base_url.rstrip("/")

    def _request_json(
        self,
        *,
        method: str,
        path: str,
        operation: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"

        request = Request(
            f"{self.base_url}/{path.lstrip('/')}",
            data=body,
            headers=headers,
            method=method,
        )

        for attempt in range(self.max_retries + 1):
            try:
                with self._opener.open(
                    request,
                    timeout=self.timeout_seconds,
                ) as response:
                    result = json.load(response)
            except HTTPError as exc:
                retryable = (
                    exc.code in _RETRYABLE_STATUS_CODES or exc.code >= 500
                )
                if retryable and attempt < self.max_retries:
                    self._wait_before_retry(operation, attempt)
                    continue
                raise EmbeddingClientError(
                    f"{operation} returned HTTP {exc.code}"
                ) from exc
            except (TimeoutError, socket.timeout) as exc:
                if attempt < self.max_retries:
                    self._wait_before_retry(operation, attempt)
                    continue
                raise EmbeddingClientError(f"{operation} timed out") from exc
            except URLError as exc:
                if attempt < self.max_retries:
                    self._wait_before_retry(operation, attempt)
                    continue
                raise EmbeddingClientError(
                    f"Cannot connect during {operation}"
                ) from exc
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise EmbeddingClientError(
                    f"{operation} returned invalid JSON"
                ) from exc

            if not isinstance(result, dict):
                raise EmbeddingClientError(
                    f"{operation} returned an invalid response object"
                )
            return result

        raise AssertionError("retry loop ended unexpectedly")

    @staticmethod
    def _wait_before_retry(operation: str, attempt: int) -> None:
        logger.warning(
            "embedding_operation_retry operation=%s attempt=%d",
            operation,
            attempt + 1,
        )
        time.sleep(0.25 * (2**attempt))

    def health_check(self) -> None:
        """Verify that the server is reachable and the model is available."""
        response = self._request_json(
            method="GET",
            path="models",
            operation="Embedding health check",
        )

        data = response.get("data")
        if not isinstance(data, list):
            raise EmbeddingClientError(
                "Embedding health check returned invalid model data"
            )

        available_models = {
            item.get("id")
            for item in data
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        if self.model not in available_models:
            raise EmbeddingClientError(
                f"Required model is unavailable: {self.model}"
            )

        logger.info(
            "embedding_health_check_passed model=%s",
            self.model,
        )

    def embed(self, text: str) -> list[float]:
        """Embed one text string."""
        return self.embed_many([text])[0]

    def embed_many(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed multiple strings in one request."""
        inputs = list(texts)

        if not inputs:
            raise ValueError("At least one input is required")
        if any(not isinstance(text, str) or not text.strip() for text in inputs):
            raise ValueError("Inputs must be non-empty strings")

        # Never log input text, vector values, or response bodies.
        logger.info(
            "embedding_request_started model=%s input_count=%d",
            self.model,
            len(inputs),
        )

        response = self._request_json(
            method="POST",
            path="embeddings",
            operation="Embedding request",
            payload={
                "model": self.model,
                "input": inputs,
                "encoding_format": "float",
            },
        )

        data = response.get("data")
        if not isinstance(data, list):
            raise EmbeddingClientError(
                "Embedding request returned invalid vector data"
            )

        try:
            ordered_items = sorted(data, key=lambda item: item["index"])
        except (KeyError, TypeError) as exc:
            raise EmbeddingClientError(
                "Embedding response contains invalid indexes"
            ) from exc

        expected_indexes = list(range(len(inputs)))
        indexes = [item.get("index") for item in ordered_items]
        if indexes != expected_indexes:
            raise EmbeddingClientError(
                "Embedding response indexes do not match the inputs"
            )

        vectors: list[list[float]] = []
        for index, item in enumerate(ordered_items):
            vector = item.get("embedding")
            if not isinstance(vector, list):
                raise EmbeddingClientError(
                    f"Vector {index} is not a list of numbers"
                )
            if len(vector) != self.expected_dimension:
                raise EmbeddingClientError(
                    f"Vector {index} has dimension {len(vector)}; "
                    f"expected {self.expected_dimension}"
                )
            if not all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
                for value in vector
            ):
                raise EmbeddingClientError(
                    f"Vector {index} contains invalid values"
                )
            vectors.append([float(value) for value in vector])

        logger.info(
            "embedding_request_succeeded "
            "model=%s input_count=%d dimension=%d",
            self.model,
            len(inputs),
            self.expected_dimension,
        )

        return vectors
