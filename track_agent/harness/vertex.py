"""Vertex AI 모델 클라이언트. `clients.ModelClient` 프로토콜을 따릅니다.

    # 모델 목록부터 확인하십시오. 모델 이름을 추측하지 마십시오.
    .venv/bin/python -m track_agent.harness.vertex --list
    .venv/bin/python -m track_agent.harness.vertex --model <정확한-이름> --smoke

`clients.RealClient` 의 TODO 를 이 파일이 대신합니다. 요구사항을 그대로 지킵니다.

  - 모델 이름을 고정해 `ModelResponse` 와 로그에 남깁니다.
  - `temperature` 가 None 이면 sampling 파라미터를 **아예 보내지 않습니다.**
  - 도구 호출을 `harness.call()` 로 경유시킵니다. SDK 의 자동 함수 호출을 끕니다.
  - 토큰과 지연을 실제 응답에서 채웁니다.

비용은 0 으로 둡니다. 단가를 모르기 때문입니다. `--price-in` 과 `--price-out` 으로
백만 토큰당 단가를 넣으면 그때 계산합니다. 모르는 단가를 코드에 적지 않습니다.

인증은 ADC 입니다. 이 노드에 `gcloud` 가 없으므로 둘 중 하나가 필요합니다.

  1. 서비스 계정 키: `.env.secret` 에 `GOOGLE_APPLICATION_CREDENTIALS=/절대/경로.json`
  2. gcloud 가 있는 곳에서 `gcloud auth application-default login` 을 돌린 뒤
     `~/.config/gcloud/application_default_credentials.json` 을 이 머신으로 복사

`.env.secret` 은 `.gitignore:3` 에 있습니다. 값은 로그에 찍지 않습니다.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from google import genai
from google.genai import types

from .clients import ModelResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCATION = "us-central1"
MAX_TOOL_TURNS = 6

# `clients._default_registry()` 와 짝을 이룹니다. 레지스트리에 도구를 넣으면 여기도 넣어야
# 합니다. `_declarations()` 가 빠진 것을 찾아 즉시 실패시킵니다.
TOOL_DECLARATIONS: dict[str, dict] = {
    "search_literature": {
        "description": "Search the literature for a compound-target pair.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"query": {"type": "STRING",
                                     "description": "Free-text search query."}},
            "required": ["query"],
        },
    },
    "lookup_compound": {
        "description": "Look up a measured binding affinity for a compound-target pair.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"query": {"type": "STRING",
                                     "description": "Compound and target identifiers."}},
            "required": ["query"],
        },
    },
}


def load_env_secret(path: Path | None = None) -> dict[str, str]:
    """`.env.secret` 을 읽어 dict 로 돌려줍니다. 값은 절대 출력하지 않습니다."""
    path = path or REPO_ROOT / ".env.secret"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip("'\"")
    return out


def _declarations(tool_names) -> list[types.Tool]:
    missing = [t for t in tool_names if t not in TOOL_DECLARATIONS]
    if missing:
        raise ValueError(
            f"TOOL_DECLARATIONS 에 없는 도구입니다: {missing}. "
            f"{Path(__file__).name} 의 TOOL_DECLARATIONS 에 추가하십시오."
        )
    return [types.Tool(function_declarations=[
        types.FunctionDeclaration(name=t, **TOOL_DECLARATIONS[t]) for t in tool_names
    ])]


def make_client(project: str | None = None, location: str | None = None) -> genai.Client:
    env = load_env_secret()
    project = project or env.get("PROJECT_ID") or os.environ.get("GOOGLE_CLOUD_PROJECT")
    location = (location or env.get("LOCATION")
                or os.environ.get("GOOGLE_CLOUD_LOCATION") or DEFAULT_LOCATION)
    if not project:
        raise RuntimeError(
            ".env.secret 에 PROJECT_ID= 를 넣거나 GOOGLE_CLOUD_PROJECT 를 설정하십시오."
        )
    cred = env.get("GOOGLE_APPLICATION_CREDENTIALS")
    if cred:
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = cred
    return genai.Client(vertexai=True, project=project, location=location)


class VertexClient:
    """Vertex AI 모델 하나를 감쌉니다."""

    def __init__(self, model: str, project: str | None = None,
                 location: str | None = None, temperature: float | None = None,
                 price_in_per_mtok: float = 0.0, price_out_per_mtok: float = 0.0,
                 max_tool_turns: int = MAX_TOOL_TURNS,
                 response_schema: dict | None = None):
        self.name = model
        self.temperature = temperature
        self.price_in = price_in_per_mtok
        self.price_out = price_out_per_mtok
        self.max_tool_turns = max_tool_turns
        self.response_schema = response_schema
        self.client = make_client(project, location)

    def _config(self, system: str, harness) -> types.GenerateContentConfig:
        kwargs: dict = {"system_instruction": system}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if harness is not None:
            kwargs["tools"] = _declarations(sorted(harness.registry))
            kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(
                disable=True
            )
        if self.response_schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_schema"] = self.response_schema
        return types.GenerateContentConfig(**kwargs)

    def complete(self, system: str, user: str, harness=None) -> ModelResponse:
        t0 = time.time()
        config = self._config(system, harness)
        contents: list[types.Content] = [
            types.Content(role="user", parts=[types.Part.from_text(text=user)])
        ]
        tokens_in = tokens_out = 0
        text = ""

        for _ in range(self.max_tool_turns if harness is not None else 1):
            resp = self.client.models.generate_content(
                model=self.name, contents=contents, config=config
            )
            usage = resp.usage_metadata
            if usage is not None:
                tokens_in += usage.prompt_token_count or 0
                tokens_out += (usage.candidates_token_count or 0) + (
                    usage.thoughts_token_count or 0
                )

            candidate = resp.candidates[0] if resp.candidates else None
            parts = (candidate.content.parts if candidate and candidate.content
                     else None) or []
            calls = [p.function_call for p in parts if p.function_call is not None]
            if not calls or harness is None:
                text = resp.text or ""
                break

            contents.append(candidate.content)
            contents.append(types.Content(role="user", parts=[
                types.Part.from_function_response(
                    name=c.name, response=harness.call(c.name, **dict(c.args or {}))
                ) for c in calls
            ]))
        else:
            text = text or ""

        return ModelResponse(
            text=text,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=round(tokens_in / 1e6 * self.price_in
                           + tokens_out / 1e6 * self.price_out, 8),
            latency_sec=round(time.time() - t0, 4),
            tool_calls=list(harness.calls) if harness else [],
        )


def list_models(project: str | None = None, location: str | None = None) -> list[str]:
    """프로젝트가 실제로 볼 수 있는 모델 이름입니다. 이름을 추측하지 않기 위해 씁니다."""
    client = make_client(project, location)
    return sorted(m.name for m in client.models.list() if m.name)


def _main() -> int:
    import argparse
    from .clients import ToolHarness

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="프로젝트가 보는 모델을 나열합니다")
    ap.add_argument("--model", help="정확한 모델 이름. --list 로 확인하십시오")
    ap.add_argument("--smoke", action="store_true", help="도구 호출 한 바퀴를 돌립니다")
    ap.add_argument("--location")
    ap.add_argument("--grep", default="", help="--list 결과를 거릅니다")
    args = ap.parse_args()

    if args.list:
        names = list_models(location=args.location)
        hits = [n for n in names if args.grep.lower() in n.lower()]
        print(f"모델 {len(hits)} / {len(names)} 개")
        for n in hits:
            print(" ", n)
        return 0

    if not args.smoke or not args.model:
        ap.error("--list 또는 (--model 과 --smoke) 가 필요합니다")

    harness = ToolHarness(max_calls=4)
    client = VertexClient(args.model, location=args.location)
    system = (REPO_ROOT / "track_agent/prompts/system_shared.txt").read_text(
        encoding="utf-8")
    user = ("Does imatinib bind ABL1? Call lookup_compound first, then answer as JSON "
            'with keys binds, confidence, direct_measurement_found.')
    r = client.complete(system, user, harness)

    print(f"모델      {client.name}")
    print(f"토큰      in {r.tokens_in:,}  out {r.tokens_out:,}")
    print(f"비용      ${r.cost_usd:.6f}  (단가 0 이면 0 입니다)")
    print(f"지연      {r.latency_sec:.2f} s")
    print(f"도구 호출 {len(r.tool_calls)} 회")
    for c in r.tool_calls:
        print(f"  {c.tool}({json.dumps(c.args, ensure_ascii=False)[:70]}) "
              f"-> {json.dumps(c.result, ensure_ascii=False)[:90]}")
    print(f"\n--- 응답 ---\n{r.text[:1200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
