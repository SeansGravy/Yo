"""Minimal Ollama adapter with structured-output validation."""

from __future__ import annotations

import json
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class ModelClient(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def complete(self, system: str, prompt: str) -> str: ...

    def structured(self, system: str, prompt: str, schema: type[T]) -> T: ...

    def available_models(self) -> list[str]: ...


class OllamaModelClient:
    def __init__(self, host: str, model: str, embedding_model: str) -> None:
        from ollama import Client

        self.client = Client(host=host)
        self.model = model
        self.embedding_model = embedding_model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self.client.embed(model=self.embedding_model, input=texts)
        return [[float(value) for value in row] for row in response["embeddings"]]

    def complete(self, system: str, prompt: str) -> str:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            options={"temperature": 0},
        )
        return str(response["message"]["content"]).strip()

    def structured(self, system: str, prompt: str, schema: type[T]) -> T:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        last_error = ""
        for attempt in range(2):
            if attempt:
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous output was invalid ({last_error}). "
                            "Return valid JSON only."
                        ),
                    }
                )
            response = self.client.chat(
                model=self.model,
                messages=messages,
                format=schema.model_json_schema(),
                options={"temperature": 0},
            )
            content = str(response["message"]["content"])
            try:
                return schema.model_validate_json(content)
            except (ValidationError, json.JSONDecodeError) as exc:
                last_error = str(exc).splitlines()[0]
                messages.append({"role": "assistant", "content": content})
        raise ValueError(f"model failed to produce {schema.__name__}: {last_error}")

    def available_models(self) -> list[str]:
        response = self.client.list()
        models = response.get("models", []) if isinstance(response, dict) else response.models
        names = []
        for model in models:
            name = model.get("model") if isinstance(model, dict) else model.model
            names.append(str(name))
        return names


class DeterministicModelClient:
    """Small fake used by unit tests and deterministic evaluation."""

    model = "deterministic-test-model"

    def __init__(self) -> None:
        self.completions: list[str] = []

    @staticmethod
    def _vector(text: str) -> list[float]:
        lowered = text.lower()
        return [
            float(sum(lowered.count(token) for token in group))
            for group in (
                ("alpha", "payment"),
                ("beta", "ledger"),
                ("gamma", "incident"),
                ("delta", "policy"),
            )
        ]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def complete(self, system: str, prompt: str) -> str:
        del system
        self.completions.append(prompt)
        return "The available evidence supports this answer [S1]."

    def structured(self, system: str, prompt: str, schema: type[T]) -> T:
        del system
        if schema.__name__ == "ResearchPlan":
            return schema.model_validate({"subquestions": [prompt.split("Question:")[-1].strip()]})
        if schema.__name__ == "GroundingAssessment":
            return schema.model_validate({"valid": True, "unsupported_claims": []})
        if "epsilon" in prompt.lower():
            return schema.model_validate(
                {"sufficient": False, "gaps": ["No evidence about epsilon"]}
            )
        return schema.model_validate({"sufficient": True, "gaps": []})

    def available_models(self) -> list[str]:
        return [self.model]
