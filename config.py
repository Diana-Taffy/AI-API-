"""
全局配置模块 - Model API Verifier
管理所有配置项，支持YAML文件加载与环境变量覆盖。
"""

import os
import yaml
import json
from pathlib import Path
from typing import Optional, Dict, Any, List

DEFAULT_CONFIG = {
    "api": {
        "base_url": "https://api.openai.com/v1",
        "model_name": "gpt-4o",
        "api_key": "",
        "temperature": 0.7,
        "max_tokens": 2048,
        "timeout": 60,
        "max_retries": 3,
    },
    "testing": {
        "concurrency": 3,
        "cache_enabled": True,
        "cache_dir": "./test_results/cache",
        "test_rounds": 1,
        "temperature_variations": [0.3, 0.7, 1.0],
    },
    "scoring": {
        "weights": {
            "self_identification": 0.20,
            "knowledge_boundary": 0.20,
            "capability_assessment": 0.25,
            "style_consistency": 0.20,
            "token_distribution": 0.15,
        },
        "pass_threshold": 60,
    },
    "reference_models": {
        "gpt-4o": {
            "display_name": "GPT-4o",
            "provider": "OpenAI",
            "knowledge_cutoff": "2023-10",
            "context_window": 128000,
        },
        "gpt-5.5": {
            "display_name": "GPT-5.5",
            "provider": "OpenAI",
            "knowledge_cutoff": "unknown",
            "context_window": 400000,
        },
        "gpt-5.4": {
            "display_name": "GPT-5.4",
            "provider": "OpenAI",
            "knowledge_cutoff": "unknown",
            "context_window": 400000,
        },
        "gpt-4o-mini": {
            "display_name": "GPT-4o mini",
            "provider": "OpenAI",
            "knowledge_cutoff": "2023-10",
            "context_window": 128000,
        },
        "claude-3.5-sonnet": {
            "display_name": "Claude 3.5 Sonnet",
            "provider": "Anthropic",
            "knowledge_cutoff": "2025-01",
            "context_window": 200000,
        },
        "deepseek-chat": {
            "display_name": "DeepSeek V3",
            "provider": "DeepSeek",
            "knowledge_cutoff": "2024-07",
            "context_window": 64000,
        },
        "qwen2.5-72b": {
            "display_name": "Qwen 2.5 72B",
            "provider": "Alibaba",
            "knowledge_cutoff": "2024-06",
            "context_window": 131072,
        },
    },
}


class Config:
    """配置管理器，支持多层级配置加载"""

    def __init__(self, config_path: Optional[str] = None):
        self._data = DEFAULT_CONFIG.copy()
        if config_path and Path(config_path).exists():
            with open(config_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f) or {}
                self._deep_update(self._data, loaded)
        self._apply_env_overrides()

    def _deep_update(self, base: Dict, update: Dict):
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_update(base[key], value)
            else:
                base[key] = value

    def _apply_env_overrides(self):
        env_map = {
            "API_BASE_URL": ("api", "base_url"),
            "API_KEY": ("api", "api_key"),
            "MODEL_NAME": ("api", "model_name"),
            "API_TEMPERATURE": ("api", "temperature"),
        }
        for env_var, keys in env_map.items():
            val = os.environ.get(env_var)
            if val is not None:
                target = self._data
                for k in keys[:-1]:
                    target = target[k]
                key = keys[-1]
                orig = target.get(key)
                if isinstance(orig, (int, float)):
                    try:
                        val = float(val) if isinstance(orig, float) else int(val)
                    except ValueError:
                        continue
                target[key] = val

    def get(self, *keys, default=None):
        target = self._data
        for k in keys:
            target = target.get(k)
            if target is None:
                return default
        return target

    @property
    def api_config(self) -> Dict[str, Any]:
        return self._data["api"]

    @property
    def scoring_weights(self) -> Dict[str, float]:
        return self._data["scoring"]["weights"]

    @property
    def pass_threshold(self) -> int:
        return self._data["scoring"]["pass_threshold"]

    @property
    def reference_models(self) -> Dict[str, Any]:
        return self._data["reference_models"]

    def to_dict(self) -> Dict:
        return self._data

    def save_config(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            yaml.dump(self._data, f, allow_unicode=True, default_flow_style=False)

    @staticmethod
    def get_default_config_path() -> str:
        return str(Path.home() / ".model_api_verifier" / "config.yaml")
