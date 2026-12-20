"""Portable path & LLM provider resolution shared by PrimordialOcean-data eval scripts.

Environment overrides (all optional):
  PRIMORDIAL_OCEAN_DATA_DIR        Root of PrimordialOcean-data (defaults to repo root of this script)
  PRIMORDIAL_OCEAN_CODE_DIR        Root of sibling PrimordialOcean.cs repo (defaults to ../PrimordialOcean.cs)
  PRIMORDIAL_OCEAN_BENCHMARKS_DIR  Directory containing third-party benchmark repos (EnterpriseRAG-Bench,
                                   MultiHop-RAG, DomainRAG, TRACE-OU-Bench). Defaults to <DATA_DIR>/external-benchmarks
  PRIMORDIAL_OCEAN_MODEL_CONFIG    Path to llm-providers.json (auto-probes <CODE_DIR>/config/llm-providers.json)
  PRIMORDIAL_OCEAN_Model__Provider Provider id inside llm-providers.json
  PRIMORDIAL_OCEAN_Model__Name     Model id inside llm-providers.json (or direct model name)
  PRIMORDIAL_OCEAN_Model__BaseUrl  Direct OpenAI-compatible base URL (fallback: OPENAI_BASE_URL)
  PRIMORDIAL_OCEAN_Model__ApiKey   Direct API key (fallback: OPENAI_API_KEY)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Tuple

DATA_ROOT = Path(
    os.environ.get("PRIMORDIAL_OCEAN_DATA_DIR")
    or Path(__file__).resolve().parents[2]
).expanduser().resolve()

CODE_ROOT = Path(
    os.environ.get("PRIMORDIAL_OCEAN_CODE_DIR")
    or (DATA_ROOT.parent / "PrimordialOcean.cs")
).expanduser().resolve()

BENCHMARKS_ROOT = Path(
    os.environ.get("PRIMORDIAL_OCEAN_BENCHMARKS_DIR")
    or (DATA_ROOT / "external-benchmarks")
).expanduser().resolve()

REPORTS_DIR = str(DATA_ROOT / "eval" / "reports")
GOLD_DIR = str(DATA_ROOT / "eval" / "gold")
SKILL_PATH = str(CODE_ROOT / "skills" / "primordial-ocean-evidence-qa" / "SKILL.md")


def benchmark_path(name: str, env_var: str | None = None) -> str:
    if env_var and os.environ.get(env_var):
        return str(Path(os.environ[env_var]).expanduser().resolve())
    return str(BENCHMARKS_ROOT / name)


def resolve_provider_config_path() -> Path | None:
    explicit = os.environ.get("PRIMORDIAL_OCEAN_MODEL_CONFIG", "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    for candidate in (
        CODE_ROOT / "config" / "llm-providers.json",
        DATA_ROOT / "config" / "llm-providers.json",
        Path.cwd() / "config" / "llm-providers.json",
    ):
        if candidate.is_file():
            return candidate
    return None


def load_llm_provider() -> Tuple[str, str, str, str]:
    """Returns (base_url, api_key, model_id, model_identity)."""
    cfg_path = resolve_provider_config_path()
    if cfg_path is not None:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        providers = cfg.get("providers") or []
        if not providers:
            raise RuntimeError(f"No providers configured in {cfg_path}")
        wanted_provider = os.environ.get("PRIMORDIAL_OCEAN_Model__Provider", "").strip()
        wanted_model = os.environ.get("PRIMORDIAL_OCEAN_Model__Name", "").strip()
        prov = None
        if wanted_provider:
            matches = [p for p in providers if p.get("id") == wanted_provider]
            if not matches:
                raise RuntimeError(f"Provider '{wanted_provider}' not found in {cfg_path}")
            prov = matches[0]
        elif wanted_model:
            matches = [
                p for p in providers
                if any(m.get("id") == wanted_model for m in (p.get("models") or []))
            ]
            prov = matches[0] if matches else providers[0]
        else:
            prov = providers[0]
        opts = prov.get("options") or {}
        base_url = str(opts.get("baseURL") or "").rstrip("/")
        api_key = str(opts.get("apiKey") or "")
        models = prov.get("models") or []
        model_id = wanted_model or (str(models[0]["id"]) if models else "")
        if not base_url or not model_id:
            raise RuntimeError(f"Incomplete provider entry in {cfg_path}")
        host = base_url.split("://")[-1].split("/")[0]
        return base_url, api_key, model_id, f"{host}/{model_id}"

    base_url = (
        os.environ.get("PRIMORDIAL_OCEAN_Model__BaseUrl")
        or os.environ.get("OPENAI_BASE_URL")
        or ""
    ).strip().rstrip("/")
    api_key = (
        os.environ.get("PRIMORDIAL_OCEAN_Model__ApiKey")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    model_id = (
        os.environ.get("PRIMORDIAL_OCEAN_Model__Name")
        or os.environ.get("OPENAI_MODEL")
        or ""
    ).strip()
    if base_url and model_id:
        host = base_url.split("://")[-1].split("/")[0]
        return base_url, api_key, model_id, f"{host}/{model_id}"

    raise RuntimeError(
        "LLM provider not configured. Copy PrimordialOcean.cs/config/llm-providers.example.json "
        "to config/llm-providers.json, or set PRIMORDIAL_OCEAN_MODEL_CONFIG, or set "
        "OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL."
    )
