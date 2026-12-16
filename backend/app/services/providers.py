"""Replaceable Embedding, Cross-Encoder Reranking, and ColBERT Providers (Milestone 6)."""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import mmh3

from app.core.config import get_settings
from app.models.retrieval import EMBEDDING_DIM

logger = logging.getLogger("sqip.providers")

TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)


class EmbeddingProvider(Protocol):
    model_name: str
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class RerankerProvider(Protocol):
    model_name: str

    def score_pairs(self, query: str, passages: list[str]) -> list[float]: ...


class ColbertProvider(Protocol):
    model_name: str

    def score_query_passages(self, query: str, passages: list[str]) -> list[float]: ...


class DeterministicHashEmbeddingProvider:
    """Zero-network 384-d L2-normalized feature-hash encoder for tests & offline mode."""

    def __init__(
        self, dim: int = EMBEDDING_DIM, model_name: str = "deterministic-mmh3-384"
    ) -> None:
        self.dim = dim
        self.model_name = model_name

    def _encode_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = TOKEN_RE.findall(text.lower())
        if not tokens:
            return vec
        # Word unigrams + character trigrams for subword/hyphen resilience (e.g. part numbers)
        for tok in tokens:
            idx = mmh3.hash(tok, signed=False) % self.dim
            vec[idx] += 1.0
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    tri = tok[i : i + 3]
                    t_idx = mmh3.hash(f"tri:{tri}", signed=False) % self.dim
                    vec[t_idx] += 0.35
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)


class FastEmbedDenseProvider:
    """Local ONNX dense embedder (`BAAI/bge-small-en-v1.5`, 384-d) via FastEmbed."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        from fastembed import TextEmbedding

        self.model_name = model_name
        self.dim = EMBEDDING_DIM
        self._model = TextEmbedding(model_name=model_name)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vecs = list(self._model.passage_embed(texts, batch_size=32))
        return [[float(x) for x in v.tolist()] for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        vecs = list(self._model.query_embed([text]))
        return [float(x) for x in vecs[0].tolist()]


class DeterministicOverlapReranker:
    """Offline fallback scorer weighting bigram/exact token overlap cleanly."""

    def __init__(self, model_name: str = "deterministic-token-overlap") -> None:
        self.model_name = model_name

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        q_tokens = set(TOKEN_RE.findall(query.lower()))
        if not q_tokens:
            return [0.0 for _ in passages]
        scores: list[float] = []
        q_clean = " ".join(TOKEN_RE.findall(query.lower()))
        for passage in passages:
            p_lower = passage.lower()
            p_tokens = set(TOKEN_RE.findall(p_lower))
            overlap = len(q_tokens & p_tokens) / max(1, len(q_tokens))
            exact_phrase_bonus = 0.25 if q_clean and q_clean in p_lower else 0.0
            scores.append(round(overlap + exact_phrase_bonus, 6))
        return scores


class FastEmbedCrossEncoderProvider:
    """Local ONNX cross-encoder reranker via FastEmbed."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2") -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model_name = model_name
        self._model = TextCrossEncoder(model_name=model_name)

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        return [float(s) for s in self._model.rerank(query, passages)]


class FastEmbedColbertProvider:
    """Late-interaction MaxSim scorer via FastEmbed ColBERT ONNX model."""

    def __init__(self, model_name: str = "answerdotai/answerai-colbert-small-v1") -> None:
        from fastembed import LateInteractionTextEmbedding

        self.model_name = model_name
        self._model = LateInteractionTextEmbedding(model_name=model_name)

    def score_query_passages(self, query: str, passages: list[str]) -> list[float]:
        import numpy as np

        if not passages:
            return []
        q_emb = np.asarray(next(iter(self._model.query_embed(query))), dtype=np.float32)
        docs = [np.asarray(d, dtype=np.float32) for d in self._model.passage_embed(passages)]
        scores: list[float] = []
        for d_emb in docs:
            # ColBERT MaxSim: sum over query tokens of max cosine similarity across doc tokens
            sim_matrix = q_emb @ d_emb.T
            max_per_q = sim_matrix.max(axis=1)
            scores.append(float(max_per_q.sum()))
        return scores


@lru_cache(maxsize=4)
def get_embedding_provider(override: str | None = None) -> EmbeddingProvider:
    settings = get_settings()
    choice = (override or settings.embedding_provider).lower()
    if choice == "hash":
        return DeterministicHashEmbeddingProvider()
    try:
        return FastEmbedDenseProvider(model_name=settings.embedding_model)
    except Exception as exc:  # pragma: no cover - fallback when HF cache offline
        logger.warning("Falling back to deterministic hash embeddings: %s", exc)
        return DeterministicHashEmbeddingProvider()


@lru_cache(maxsize=4)
def get_reranker_provider(override: str | None = None) -> RerankerProvider:
    settings = get_settings()
    choice = (override or settings.reranker_provider).lower()
    if choice in {"hash", "overlap"}:
        return DeterministicOverlapReranker()
    try:
        return FastEmbedCrossEncoderProvider(model_name=settings.reranker_model)
    except Exception as exc:  # pragma: no cover - fallback when HF cache offline
        logger.warning("Falling back to deterministic overlap reranker: %s", exc)
        return DeterministicOverlapReranker()


@lru_cache(maxsize=2)
def get_colbert_provider() -> ColbertProvider:
    settings = get_settings()
    return FastEmbedColbertProvider(model_name=settings.colbert_model)


@dataclass(frozen=True)
class LLMGenerationResult:
    provider: str
    model_name: str
    raw_text: str
    parsed_json: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int


class LLMProvider(Protocol):
    provider_name: str
    model_name: str

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> LLMGenerationResult: ...


class OllamaLLMProvider:
    """Replaceable local Ollama provider calling /api/chat with deterministic JSON format."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "gemma3:latest",
        timeout_seconds: float = 120.0,
    ) -> None:
        self.provider_name = "ollama"
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> LLMGenerationResult:
        import httpx

        payload = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": {"temperature": 0.0, "num_ctx": 3072, "num_predict": 420},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=self.timeout_seconds, trust_env=False) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        raw_content = str(data.get("message", {}).get("content", "")).strip()
        try:
            parsed = json.loads(raw_content) if raw_content else {}
        except json.JSONDecodeError:
            parsed = {}
        return LLMGenerationResult(
            provider=self.provider_name,
            model_name=self.model_name,
            raw_text=raw_content,
            parsed_json=parsed if isinstance(parsed, dict) else {},
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
        )


class DeterministicTestLLMProvider:
    """Offline deterministic grounded-extraction provider for isolated CI tests."""

    def __init__(self, model_name: str = "deterministic-grounded-v1") -> None:
        self.provider_name = "deterministic_test"
        self.model_name = model_name

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> LLMGenerationResult:
        del system_prompt
        # Extract evidence blocks `[EV-xxxx] ...` directly from the prompt context
        ev_blocks = re.findall(r"\[(EV-\d{4})\]\s*([^\n]+)", user_prompt)
        claims = []
        for code, body in ev_blocks[:3]:
            snippet = body.split(" | ")[0:3]
            stmt = " — ".join(p.strip() for p in snippet if p.strip())[:240]
            claims.append(
                {
                    "statement": stmt,
                    "evidence_codes": [code],
                    "claim_kind": "documented_fact",
                }
            )
        parsed: dict[str, Any] = {
            "summary": " ".join(
                f"{c['statement']} [{c['evidence_codes'][0]}]." for c in claims
            ),
            "claims": claims,
            "contradictions": [],
            "missing_evidence": [],
            "abstained": len(claims) == 0,
            "abstention_reason": None if claims else "No retrieved evidence blocks.",
        }
        return LLMGenerationResult(
            provider=self.provider_name,
            model_name=self.model_name,
            raw_text=json.dumps(parsed),
            parsed_json=parsed,
            prompt_tokens=max(10, len(user_prompt.split())),
            completion_tokens=max(10, len(json.dumps(parsed).split())),
        )


def get_llm_provider(
    *,
    provider_override: str | None = None,
    model_override: str | None = None,
) -> LLMProvider:
    settings = get_settings()
    choice = (provider_override or settings.llm_provider).lower()
    chosen_model = model_override or settings.ollama_model
    if choice == "deterministic_test":
        return DeterministicTestLLMProvider()
    return OllamaLLMProvider(base_url=settings.ollama_base_url, model_name=chosen_model)
