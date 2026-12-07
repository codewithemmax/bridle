"""Settings, read only from .env (context/4 section 5). The key and model ID never live in code."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    planner: str            # "mock" or "claude"
    llm_key: str            # only for planner == "claude"; never logged
    llm_model: str
    llm_budget_usd: float
    qnx_host: str
    aiproxy_port: int
    paneld_port: int
    host_port: int
    dry_run: bool = True    # BRIDLE_DRYRUN=off skips the U-19 plan dry-run, for the U-24 evaluation only (host side, not in the API or UI)

    def __repr__(self) -> str:  # keep the key out of logs and tracebacks
        key = "set" if self.llm_key else "empty"
        return (f"Config(planner={self.planner!r}, llm_key={key}, llm_model={self.llm_model!r}, "
                f"llm_budget_usd={self.llm_budget_usd}, "
                f"qnx_host={self.qnx_host!r}, aiproxy_port={self.aiproxy_port}, "
                f"paneld_port={self.paneld_port}, host_port={self.host_port}, dry_run={self.dry_run})")


def load(env_file: Path | None = None) -> Config:
    """Load .env (if present) over the process environment, with .env.example defaults."""
    load_dotenv(env_file or REPO_ROOT / ".env", override=False)
    planner = os.getenv("PLANNER", "mock").strip().lower()
    if planner not in ("mock", "claude"):
        raise ValueError(f"PLANNER must be mock or claude, not {planner!r}")
    return Config(
        planner=planner,
        llm_key=os.getenv("BRIDLE_LLM_KEY", "").strip(),
        llm_model=os.getenv("BRIDLE_LLM_MODEL", "").strip(),
        llm_budget_usd=float(os.getenv("BRIDLE_LLM_BUDGET_USD", "2.00")),
        qnx_host=os.getenv("BRIDLE_VM_HOST", "localhost").strip(),
        aiproxy_port=int(os.getenv("AIPROXY_PORT", "7001")),
        paneld_port=int(os.getenv("PANELD_PORT", "7002")),
        host_port=int(os.getenv("HOST_PORT", "8000")),
        dry_run=os.getenv("BRIDLE_DRYRUN", "on").strip().lower() != "off",
    )
