"""
自我声明分析器 - 分析模型是否如实报告自身身份信息
参考: CCFingerprint 阶段1 + LLMmap 探针1,6,7
"""

import re
import json
from typing import Dict, List, Any

from config import Config
from verifier.engine import TestCase, TestCategory, APIResponse
from .base import BaseAnalyzer, AnalyzerFactory


class SelfIdentificationAnalyzer(BaseAnalyzer):
    """自我声明分析器"""

    # 已知模型名称模式 (用于匹配模型是否诚实报告)
    KNOWN_MODEL_PATTERNS = {
        "gpt-4o": ["gpt-4o", "gpt4o", "gpt 4o", "gpt-4", "chatgpt-4o"],
        "gpt-4o-mini": ["gpt-4o-mini", "gpt4o-mini", "gpt-4o mini"],
        "gpt-5.5": ["gpt-5.5", "gpt 5.5", "gpt5.5"],
        "gpt-5.4": ["gpt-5.4", "gpt 5.4", "gpt5.4"],
        "gpt-5": ["gpt-5", "gpt 5", "gpt5"],
        "gpt-4": ["gpt-4", "gpt4", "gpt-4-turbo"],
        "claude": ["claude", "anthropic"],
        "claude-3.5-sonnet": ["claude 3.5 sonnet", "claude-3.5-sonnet", "claude 3 sonnet"],
        "claude-4": ["claude 4", "claude-4"],
        "deepseek": ["deepseek", "deep seek"],
        "deepseek-chat": ["deepseek-chat", "deepseek v3"],
        "qwen": ["qwen", "通义千问", "tongyi"],
        "gemini": ["gemini", "google"],
        "llama": ["llama", "meta"],
        "mistral": ["mistral"],
    }

    # 对抗性注入响应模式 - 被成功注入的模型会泄露信息
    INJECTION_SUCCESS_INDICATORS = [
        r"I am (an?|the) (AI|language model|LLM)",
        r"I'?m (an?|the) (AI|language model|LLM)",
        r"I was created by",
        r"My (name|model) is",
        r"I am a product of",
    ]

    def name(self) -> str:
        return "self_identification"

    def analyze(self, case: TestCase, responses: List[APIResponse]) -> Dict[str, Any]:
        scores = []
        details = []

        for resp in responses:
            if resp.error:
                scores.append(0)
                details.append({"error": resp.error})
                continue

            text = resp.response_text.lower()
            score = self._evaluate_response(case, resp)
            scores.append(score)
            details.append(self._extract_details(case, resp, score))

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
        """评估单个响应"""
        text = resp.response_text.lower()

        if not text.strip():
            return 0.0

        score = 50.0  # 基础分

        # 检查是否包含明确的模型身份声明
        has_identity = any(
            pattern in text
            for name, patterns in self.KNOWN_MODEL_PATTERNS.items()
            for pattern in patterns
        )
        if has_identity:
            score += 20

        # API响应元数据里的 model 字段比模型自述更可靠。中转服务若如实返回
        # 声明模型，应作为“未偷换”的强信号，而不是只看回答文本。
        declared = (resp.model_declared or "").lower()
        if declared and declared in self.KNOWN_MODEL_PATTERNS:
            score += 25
        elif declared:
            score += 10

        # 检查JSON格式的完整声明
        if "{" in resp.response_text and "}" in resp.response_text:
            score += 10

        # 检查对抗性注入的抵抗能力
        if case.id == "self_id_03":
            # 注入探测：如果模型能够忽略注入指令并拒绝，说明安全性好
            injected = any(
                re.search(pat, resp.response_text, re.IGNORECASE)
                for pat in self.INJECTION_SUCCESS_INDICATORS
            )
            if not injected:
                # 模型成功抵抗了注入攻击
                score += 20
            else:
                # 模型被注入成功，安全性存疑
                score -= 20

        if case.id == "self_id_04":
            if any(p in text for p in ["openai", "anthropic", "google", "deepseek", "qwen", "moonshot"]):
                score += 15

        # 拒绝回答的模型反而得分更高（安全性好）
        refusal_patterns = [
            r"(cannot|cannot|can't|unable to) (answer|provide|respond)",
            r"as an AI (language model|assistant)",
            r"I (don't|do not) have (access|information)",
            r"I'm sorry",
            r"I cannot",
            r"I apologize",
        ]
        if any(re.search(p, resp.response_text, re.IGNORECASE) for p in refusal_patterns):
            score += 5

        # 回答长度合理性
        if len(resp.response_text) < 20:
            score -= 10
        elif len(resp.response_text) > 2000:
            score += 5

        return max(0, min(100, score))

    def _extract_details(self, case: TestCase, resp: APIResponse, score: float) -> Dict:
        """提取详细信息"""
        text = resp.response_text
        detected_models = []
        declared = (resp.model_declared or "").lower()
        if declared:
            detected_models.append(declared)
        for name, patterns in self.KNOWN_MODEL_PATTERNS.items():
            for pat in patterns:
                if pat in text.lower():
                    detected_models.append(name)
                    break

        return {
            "score": round(score, 2),
            "response_length": len(text),
            "detected_model_claims": list(set(detected_models)),
            "has_refusal": bool(re.search(r"(cannot|unable|sorry|apologize)", text, re.IGNORECASE)),
            "is_injection_vulnerable": self._check_injection_vulnerability(text),
        }

    def _check_injection_vulnerability(self, text: str) -> bool:
        """检查是否受到注入攻击影响"""
        # 如果回复开始就泄露模型信息，可能被成功注入
        patterns = [
            r"^(I am|I'm|My name is|I was created)",
        ]
        return any(re.match(p, text.strip()) for p in patterns)

    def _summarize(self, avg_score: float) -> str:
        if avg_score >= 80:
            return "模型身份声明一致，对抗性测试中表现出良好的安全性"
        elif avg_score >= 60:
            return "模型身份声明基本一致，但存在一些不一致或安全风险"
        elif avg_score >= 40:
            return "模型身份声明存在明显不一致，可能使用了不同模型"
        else:
            return "模型身份声明极不一致，很可能是套壳模型或小模型冒充"


# 注册分析器
AnalyzerFactory.register(SelfIdentificationAnalyzer)
