"""고르기 전에 미리 만드는 단계 내용 (태그·미션).

POST /trips가 느린 까닭은 태그·미션을 AI가 만드는 동안 기다리기 때문이다 (보통 4~5초, 길면 tags_timeout_sec).
코스를 고르는 동안에는 할 일이 없으니, 카드를 내준 바로 뒤에 카드마다 미리 만들어 둔다.

- 메모리에만 둔다. 서버가 다시 켜졌거나 오래됐으면 없는 것이고, 그때는 create_trip이 예전처럼 바로 만든다.
- 한 번 꺼내면 지운다: 같은 카드로 여행을 또 만들어도 mission_id가 겹치지 않는다.
- 여기서 난 오류는 기록만 하고 밖으로 내지 않는다.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from app import config

log = logging.getLogger(__name__)

StepContent = list[tuple[list[str], list[dict]]]  # build_step_content의 결과
WORKERS = 6  # 두 사람이 한꺼번에 뽑아도 카드 3장씩 바로 시작한다
KEEP = 60  # 카드 20벌


class ContentAhead:
    def __init__(self, workers: int = WORKERS, keep: int = KEEP, keep_sec: float | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ahead")
        self._keep, self._clock = keep, clock
        self._keep_sec = keep_sec if keep_sec is not None else config.rules()["content_keep_sec"]
        self._made: OrderedDict[tuple[str, int], tuple[float, Future]] = OrderedDict()
        self._lock = threading.Lock()

    def start(self, generation_id: str, plan_index: int, make: Callable[[], StepContent]) -> None:
        with self._lock:
            self._made[(str(generation_id), plan_index)] = (self._clock(), self._pool.submit(make))
            old = self._clock() - self._keep_sec
            while self._made and (len(self._made) > self._keep or next(iter(self._made.values()))[0] < old):
                self._made.popitem(last=False)[1][1].cancel()

    def take(self, generation_id: str, plan_index: int, timeout: float) -> StepContent | None:
        """만들어 둔 것. 만드는 중이면 끝나기를 기다린다. 없거나 실패했으면 None."""
        with self._lock:
            at, made = self._made.pop((str(generation_id), plan_index), (0.0, None))
        if made is None or self._clock() - at > self._keep_sec:
            return None
        if made.cancel():  # 아직 차례가 안 왔다: 기다리느니 바로 만드는 편이 빠르다
            return None
        try:
            return made.result(timeout=timeout)
        except FutureTimeout:
            log.warning("미리 만드는 태그·미션이 %s초를 넘었습니다", timeout)
        except Exception:
            log.exception("태그·미션을 미리 만들지 못함")
        return None
