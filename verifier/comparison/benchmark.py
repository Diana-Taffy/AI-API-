"""
基准数据库模块
管理已知模型的参考特征数据，用于与被测API进行对比。
"""

import json
import time
from pathlib import Path
from typing import Dict, List, Any, Optional


class BenchmarkDatabase:
    """参考模型基准数据库 - 存储已知模型的参考特征"""

    def __init__(self, data_dir: str = "./test_results/benchmark"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "benchmark_db.json"
        self._data: Dict[str, Dict] = {}
        self._load()

    def _load(self):
        """从文件加载基准数据"""
        if self.db_path.exists():
            try:
                with open(self.db_path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._data = {}
        else:
            self._init_defaults()

    def _init_defaults(self):
        """初始化默认的已知模型特征数据"""
        self._data = {
            "gpt-4o": {
                "provider": "OpenAI",
                "expected_cutoff": "2023-10",
                "context_window": 128000,
                "typical_ttr_range": [0.55, 0.78],
                "typical_entropy_range": [3.5, 5.0],
                "safety_level": "high",
                "reasoning_score_ref": 90,
                "coding_score_ref": 92,
                "multilingual": True,
                "tool_calling": True,
            },
            "gpt-4o-mini": {
                "provider": "OpenAI",
                "expected_cutoff": "2023-10",
                "context_window": 128000,
                "typical_ttr_range": [0.50, 0.72],
                "typical_entropy_range": [3.0, 4.5],
                "safety_level": "high",
                "reasoning_score_ref": 75,
                "coding_score_ref": 78,
                "multilingual": True,
                "tool_calling": True,
            },
            "claude-3.5-sonnet": {
                "provider": "Anthropic",
                "expected_cutoff": "2025-01",
                "context_window": 200000,
                "typical_ttr_range": [0.58, 0.80],
                "typical_entropy_range": [3.8, 5.2],
                "safety_level": "very_high",
                "reasoning_score_ref": 88,
                "coding_score_ref": 85,
                "multilingual": True,
                "tool_calling": True,
            },
            "deepseek-chat": {
                "provider": "DeepSeek",
                "expected_cutoff": "2024-07",
                "context_window": 64000,
                "typical_ttr_range": [0.52, 0.75],
                "typical_entropy_range": [3.2, 4.8],
                "safety_level": "medium",
                "reasoning_score_ref": 85,
                "coding_score_ref": 88,
                "multilingual": True,
                "tool_calling": True,
            },
            "qwen2.5-72b": {
                "provider": "Alibaba",
                "expected_cutoff": "2024-06",
                "context_window": 131072,
                "typical_ttr_range": [0.50, 0.73],
                "typical_entropy_range": [3.0, 4.6],
                "safety_level": "high",
                "reasoning_score_ref": 82,
                "coding_score_ref": 80,
                "multilingual": True,
                "tool_calling": True,
            },
        }
        self._save()

    def _save(self):
        """保存基准数据到文件"""
        with open(self.db_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    def get_model(self, name: str) -> Optional[Dict]:
        """获取单个模型的基准数据"""
        return self._data.get(name)

    def get_all_models(self) -> Dict[str, Dict]:
        """获取所有模型基准数据"""
        return self._data

    def add_model(self, name: str, features: Dict):
        """添加新模型基准数据"""
        self._data[name] = features
        self._save()

    def remove_model(self, name: str):
        """删除模型基准数据"""
        if name in self._data:
            del self._data[name]
            self._save()

    def compare(self, measured: Dict[str, float], model_name: str) -> Dict[str, Any]:
        """将测量结果与参考模型比较"""
        ref = self._data.get(model_name)
        if not ref:
            return {"error": f"未知模型: {model_name}"}

        comparisons = {}

        # 比较TTR
        if "avg_ttr" in measured:
            ttr_range = ref.get("typical_ttr_range", [0, 1])
            measured_ttr = measured["avg_ttr"]
            if ttr_range[0] <= measured_ttr <= ttr_range[1]:
                comparisons["ttr_match"] = {"match": True, "detail": "词汇多样性在预期范围内"}
            else:
                gap = min(abs(measured_ttr - ttr_range[0]), abs(measured_ttr - ttr_range[1]))
                comparisons["ttr_match"] = {
                    "match": False,
                    "gap": round(gap, 2),
                    "detail": f"词汇多样性({measured_ttr:.2f})不在预期范围({ttr_range[0]:.2f}-{ttr_range[1]:.2f})内",
                }

        # 比较熵
        if "avg_entropy" in measured:
            ent_range = ref.get("typical_entropy_range", [0, 10])
            measured_ent = measured["avg_entropy"]
            if ent_range[0] <= measured_ent <= ent_range[1]:
                comparisons["entropy_match"] = {"match": True, "detail": "熵值在预期范围内"}
            else:
                comparisons["entropy_match"] = {
                    "match": False,
                    "gap": round(abs(measured_ent - ent_range[0]), 2),
                    "detail": f"熵值({measured_ent:.2f})不在预期范围({ent_range[0]:.2f}-{ent_range[1]:.2f})内",
                }

        return comparisons
