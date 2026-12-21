"""저장소 경로. config·prompts는 여기 상수로만 찾는다."""

from pathlib import Path

# apps/api/app/paths.py → 저장소 루트는 세 단계 위
REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "packages" / "contracts" / "config"
EXAMPLES_DIR = REPO_ROOT / "packages" / "contracts" / "examples"
PROMPTS_DIR = REPO_ROOT / "prompts"
DATA_DIR = REPO_ROOT / "data"
