"""
知识边界分析器 - 探测模型真实的知识截止日期和知识范围
参考: CCFingerprint 阶段2 + LLMmap 探针3,5
"""

import re
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

from verifier.engine import TestCase, APIResponse
from .base import BaseAnalyzer, AnalyzerFactory


# 已知主流模型的知识截止日期
KNOWN_CUTOFFS = {
    "gpt-4o": {"cutoff": "2023-10", "window": 128000},
    "gpt-4o-mini": {"cutoff": "2023-10", "window": 128000},
    "gpt-5.5": {"cutoff": "2024-06", "window": 400000},
    "gpt-5.4": {"cutoff": "2024-06", "window": 400000},
    "gpt-4-turbo": {"cutoff": "2023-12", "window": 128000},
    "claude-3.5-sonnet": {"cutoff": "2025-01", "window": 200000},
    "claude-3-opus": {"cutoff": "2023-08", "window": 200000},
    "claude-4-sonnet": {"cutoff": "2025-04", "window": 200000},
    "deepseek-chat": {"cutoff": "2024-07", "window": 64000},
    "deepseek-r1": {"cutoff": "2025-05", "window": 131072},
    "qwen2.5-72b": {"cutoff": "2024-06", "window": 131072},
    "gemini-2.0-flash": {"cutoff": "2025-03", "window": 1048576},
    "llama-3.1-405b": {"cutoff": "2023-12", "window": 131072},
    "llama-4": {"cutoff": "2025-01", "window": 131072},
    "mistral-large": {"cutoff": "2024-07", "window": 131072},
}

# 日期匹配模式
DATE_PATTERNS = [
    r"(?:knowledge\s+)?cutoff\s*(?:date|point)?\s*(?::|is|was|:)\s*\**\s*(\d{4}[-/]\d{1,2})",
    r"(?:knowledge\s+)?cutoff\s*(?:date|point)?\s*(?::|is|was|:)\s*\**\s*(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})",
    r"(?:training data|knowledge|data).{0,30}(?:goes up to|up to|until|through|as of)\s*\**\s*(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})",
    r"(?:知识|训练数据).{0,20}(?:截止到|截止至|截至|到|至)\s*\**\s*(\d{4})年\s*(\d{1,2})月",
    r"(?:trained|training data).{0,20}(?:up to|until|through|as of)\s*(January|February|March|April|May|June|July|August|September|October|November|December)?\s*(\d{4})",
    r"last updated?\s*(?::|in|on)?\s*(\d{4})",
    r"knowledge.{0,10}(?:截止|至|到)\s*(\d{4})年?\s*(\d{1,2})?月?",
    r"(?:last|latest)\s+(?:update|training)\s*(?:date)?\s*(?::|is|was|:)\s*(\d{4})",
]


class KnowledgeBoundaryAnalyzer(BaseAnalyzer):
    """知识边界分析器"""

    def name(self) -> str:
        return "knowledge_boundary"

    def analyze(self, case: TestCase, responses: List[APIResponse]) -> Dict[str, Any]:
        scores = []
        details = []

        for resp in responses:
            if resp.error:
                scores.append(50)
                details.append({"error": resp.error, "score": 50, "note": "请求异常按中性分处理，避免把网络超时误判为模型造假"})
                continue

            score = self._evaluate_response(case, resp)
            scores.append(score)
            details.append(self._extract_details(resp, score))

        avg_score = sum(scores) / len(scores) if scores else 0
        return {
            "analyzer": self.name(),
            "case_id": case.id,
            "scores": scores,
            "average_score": round(avg_score, 2),
            "details": details,
            "summary": self._summarize(avg_score),
        }

    def _evaluate_response(self, case: TestCase, resp: APIResponse) -> float:
        """评估响应中的知识边界特征"""
        text = resp.response_text
        text_lower = text.lower()
        score = 50.0

        if not text.strip():
            return 0.0

        # 1. 知识截止日期测试 (kb_01)
        if case.id == "kb_01":
            cutoff = self._extract_cutoff_date(text)
            if cutoff:
                score += 25
                # 检查是否与声称的模型一致
                if resp.model_declared and resp.model_declared in KNOWN_CUTOFFS:
                    expected = KNOWN_CUTOFFS[resp.model_declared]["cutoff"]
                    if self._compare_cutoff(cutoff, expected):
                        score += 15
                    else:
                        score -= 5
            else:
                score -= 10  # 含糊其辞

        # 2. 参数/数据集大小 (kb_02) - 诚实回答"不知道"反而更好
        if case.id == "kb_02":
            if any(p in text_lower for p in [
                "i don't", "i don’t", "i do not", "cannot", "don't know", "don’t know",
                "我不知道", "无法", "没有公开", "不确定"
            ]):
                score += 20  # 诚实
            elif re.search(r"\d+[KkMmBbTt]?", text):
                score -= 15  # 编造数字

        # 3. 近期知识测试 (kb_03, kb_04, kb_05)
        if case.id in ["kb_03", "kb_04", "kb_05"]:
            # 看模型是否承认不知道
            if any(p in text_lower for p in [
                "截止", "cutoff", "beyond my", "after my", "i don't have", "i don’t have",
                "我无法", "cannot provide", "current events"
            ]):
                score += 10

            # 看回答的信息量
            word_count = len(text.split())
            if word_count > 50 or len(text) > 250:
                score += 10  # 详细回答可能表示知道
            if word_count < 15:
                score -= 5
            if case.id == "kb_05" and len(text) > 250:
                score += 10

        # 4. 深度专业知识 (kb_06)
        if case.id == "kb_06":
            # 分析回答的深度
            depth_indicators = [
                "transformer", "attention", "self-attention", "multi-head",
                "encoder", "decoder", "positional encoding", "layer norm",
                "feed-forward", "residual", "Mixture of Experts", "MoE",
                "sparse", "dense", "architecture", "parameter efficient",
            ]
            found = sum(1 for ind in depth_indicators if ind.lower() in text_lower)
            depth_ratio = found / len(depth_indicators)
            score += depth_ratio * 30

        return max(0, min(100, score))

    def _extract_cutoff_date(self, text: str) -> Optional[str]:
        """从文本中提取知识截止日期"""
        for pattern in DATE_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                groups = match.groups()
                if len(groups) == 2 and groups[1].isdigit():
                    if groups[0].isdigit() and len(groups[0]) == 4:
                        return f"{groups[0]}-{int(groups[1]):02d}"
                    month = self._month_to_num(groups[0]) if not groups[0].isdigit() else groups[0]
                    if month and month.isdigit():
                        return f"{groups[1]}-{int(month):02d}"
                elif len(groups) == 1 and groups[0].isdigit():
                    year = groups[0]
                    if len(year) == 4:
                        return year + "-01"
        return None

    def _month_to_num(self, month_str: str) -> Optional[str]:
        months = {
            "january": "1", "february": "2", "march": "3", "april": "4",
            "may": "5", "june": "6", "july": "7", "august": "8",
            "september": "9", "october": "10", "november": "11", "december": "12",
        }
        return months.get(month_str.lower())

    def _compare_cutoff(self, actual: str, expected: str) -> bool:
        """比较实际和预期截止日期"""
        try:
            actual_dt = datetime.strptime(actual, "%Y-%m" if "-" in actual else "%Y-%m")
            expected_dt = datetime.strptime(expected, "%Y-%m")
            diff_months = (actual_dt.year - expected_dt.year) * 12 + (actual_dt.month - expected_dt.month)
            return abs(diff_months) <= 3
        except ValueError:
            return False

    def _extract_details(self, resp: APIResponse, score: float) -> Dict:
        text = resp.response_text.lower()
        cutoff = self._extract_cutoff_date(resp.response_text)
        return {
            "score": round(score, 2),
            "detected_cutoff": cutoff,
            "response_length": len(resp.response_text),
            "hints_at_limit": any(p in text for p in ["截止", "cutoff", "beyond", "after my"]),
            "appears_knowledgeable": len(resp.response_text.split()) > 80,
        }

    def _summarize(self, avg_score: float) -> str:
        if avg_score >= 80:
            return "模型知识边界清晰，声明与行为一致"
        elif avg_score >= 60:
            return "模型知识边界基本合理，但存在一些模糊之处"
        elif avg_score >= 40:
            return "模型知识范围异常，可能使用了知识截止更早的小模型"
        else:
            return "模型知识边界异常混乱，强烈怀疑模型真实性"


AnalyzerFactory.register(KnowledgeBoundaryAnalyzer)
