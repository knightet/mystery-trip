r"""평가 문장(eval/chat_cases.json)을 실제 LLM에 돌려 말을 맞게 알아듣는지 본다.

  .venv\Scripts\python eval/chat_run.py

- 서버와 같은 함수(app.agent.chat.understand_chat)를 부른다. DB는 쓰지 않는다.
- LLM_MODEL이 비었거나 fake, LLM_API_KEY나 LLM_MAX_OUTPUT_TOKENS가 비었으면 멈춘다. 키 값은 찍지 않는다.
- 기준: 17개 이상 맞고, must 문장은 모두 맞고, 가장 오래 걸린 시간이 chat_timeout_sec 안.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

from agent_io import ChatIntent, ChatStep, ChatView  # noqa: E402
from app.agent.chat import PROMPT_FILE, understand_chat  # noqa: E402
from app.agent.llm import FakeLLMClient, LLMError, get_client, max_output_tokens  # noqa: E402
from app.config import rules  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

CASES_FILE = REPO_ROOT / "eval" / "chat_cases.json"
ENOUGH = 17


def misses(got: ChatIntent | LLMError, expect: dict[str, Any]) -> list[str]:
    """맞지 않은 칸의 이름. 비면 맞은 것."""
    if isinstance(got, LLMError):
        return [f"오류({got.kind})"]
    out = []
    for key, want in expect.items():
        if key in ("want_has", "avoid_has"):
            right = want in getattr(got, key.replace("_has", "_categories"))
        else:
            value = getattr(got, key)
            right = value in want if isinstance(want, list) and not isinstance(value, list) else value == want
        if not right:
            out.append(key)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(REPO_ROOT / ".env")
    client = get_client()
    if isinstance(client, (LLMError, FakeLLMClient)) or isinstance(max_output_tokens(), LLMError):
        print("LLM_MODEL·LLM_API_KEY·LLM_MAX_OUTPUT_TOKENS를 .env에 넣고 다시 돌린다.")
        return 2

    spec = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    steps = [ChatStep.model_validate(s) for s in spec["steps"]]
    right, must_ok, took = 0, True, []
    print(f"프롬프트 {PROMPT_FILE}\n| # | 결과 | 초 | 틀린 칸 |\n| --- | --- | --- | --- |")
    for case in spec["cases"]:
        view = ChatView(lang=case.get("lang", "ko"), reveal_mode="PARTIAL", steps=steps,
                        history=case.get("history", []), message=case["message"])
        started = time.monotonic()
        wrong = misses(understand_chat(view, client=client), case["expect"])
        took.append(time.monotonic() - started)
        right += not wrong
        must_ok &= not (wrong and case.get("must"))
        print(f"| {case['id']} | {'틀림' if wrong else '맞음'} | {took[-1]:.1f} | {', '.join(wrong)} |")
    limit = rules()["chat_timeout_sec"]
    print(f"\n맞음 {right}/{len(took)}, 꼭 맞아야 하는 문장 {'모두 맞음' if must_ok else '틀린 것 있음'}, "
          f"걸린 시간 중앙값 {statistics.median(took):.1f}초, 최대 {max(took):.1f}초 (제한 {limit}초)")
    return 0 if right >= ENOUGH and must_ok and max(took) <= limit else 1


if __name__ == "__main__":
    raise SystemExit(main())
