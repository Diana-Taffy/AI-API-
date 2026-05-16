"""
Token分布分析器 - 分析模型输出的词汇分布、熵值等统计特征
用于识别不同模型在语言学统计特征上的差异
"""

import re
import math
from typing import Dict, List, Any, Counter as CounterType
from collections import Counter

from verifier.engine import TestCase, APIResponse
from .base import BaseAnalyzer, AnalyzerFactory


# 不同难度级别模型的典型词汇多样性范围 (基于经验估计)
# 大模型通常有更高的词汇多样性和更低的重复率
EXPECTED_DIVERSITY_RANGES = {
    "high": {"ttr": (0.55, 0.80), "hapax": (0.45, 0.70)},    # 大模型 (如 GPT-4, Claude 3.5)
    "medium": {"ttr": (0.40, 0.65), "hapax": (0.30, 0.55)},   # 中等模型
    "low": {"ttr": (0.25, 0.50), "hapax": (0.15, 0.40)},      # 小模型
}


class DistributionAnalyzer(BaseAnalyzer):
    """Token分布分析器"""

    def name(self) -> str:
        return "token_distribution"

    def analyze(self, case: TestCase, responses: List[APIResponse]) -> Dict[str, Any]:
        scores = []
        details = []

        for resp in responses:
            if resp.error:
                scores.append(0)
                details.append({"error": resp.error})
                continue

            score = self._evaluate_response(case, resp)
            scores.append(score)
            details.append(self._extract_distribution_features(resp))

        avg_score = sum(scores) / len(scores) if scores else 0

        # 跨响应一致性分析
        consistency = self._analyze_consistency(responses)
        cross_response_score = consistency.get("consistency_score", 50)

        return {
            "analyzer": self.name(),
            "case_id": case.id,
            "scores": scores,
            "average_score": round((avg_score * 0.6 + cross_response_score * 0.4), 2),
            "details": details,
            "cross_response_analysis": consistency,
            "summary": self._summarize(avg_score),
        }

    def _evaluate_response(self, case: TestCase, resp: APIResponse) -> float:
        """评估Token分布质量"""
        text = resp.response_text
        score = 50.0

        if not text.strip():
            return 0.0

        words = self._tokenize(text)
        if len(words) < 3:
            return 30.0

        # 1. 词汇多样性 (Type-Token Ratio, TTR)
        ttr = len(set(words)) / len(words)
        score += self._score_ttr(ttr)

        # 2. Hapax Legomena比率 (只出现一次的词)
        word_counts = Counter(words)
        hapax_ratio = sum(1 for v in word_counts.values() if v == 1) / len(words) if words else 0
        score += self._score_hapax(hapax_ratio)

        # 3. 熵值 (信息量)
        entropy = self._calculate_entropy(words)
        score += self._score_entropy(entropy)

        # 4. 重复模式检测 (小模型常见)
        repetition = self._detect_repetition(text)
        if repetition:
            score -= 15 * repetition

        # 5. 长度约束遵循 (token_02 要求10字以内)
        if case.id == "token_02":
            char_count = len(text.strip())
            if char_count <= 15:
                score += 20
            elif char_count <= 30:
                score += 10
            else:
                score -= 10

        return max(0, min(100, score))

    def _tokenize(self, text: str) -> List[str]:
        """分词"""
        # 中英文混合分词
        tokens = []
        # 英文单词
        english_words = re.findall(r'[a-zA-Z]+', text)
        tokens.extend([w.lower() for w in english_words])
        # 中文词语 (按字符)
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', text)
        tokens.extend(chinese_chars)
        return tokens

    def _score_ttr(self, ttr: float) -> float:
        """基于TTR评分"""
        # TTR过高可能意味着回答太短或过于花哨
        # TTR过低意味着词汇重复率高（小模型特征）
        if 0.50 <= ttr <= 0.85:
            return 20  # 理想范围
        elif 0.35 <= ttr < 0.50:
            return 10
        elif ttr > 0.85:
            return 5
        else:
            return 0

    def _score_hapax(self, hapax: float) -> float:
        """基于Hapax比率评分"""
        if 0.40 <= hapax <= 0.75:
            return 15
        elif 0.25 <= hapax < 0.40:
            return 8
        elif hapax > 0.75:
            return 5
        else:
            return 0

    def _calculate_entropy(self, words: List[str]) -> float:
        """计算词分布熵"""
        word_counts = Counter(words)
        total = len(words)
        entropy = 0.0
        for count in word_counts.values():
            prob = count / total
            entropy -= prob * math.log2(prob)
        return entropy

    def _score_entropy(self, entropy: float) -> float:
        """基于熵值评分"""
        # 大模型的熵值通常较高 (更高的词汇多样性)
        # 对小文本进行归一化
        if entropy > 3.0:
            return 15
        elif entropy > 2.0:
            return 10
        elif entropy > 1.0:
            return 5
        else:
            return 0

    def _detect_repetition(self, text: str) -> float:
        """检测重复模式 (返回重复严重度 0-1)"""
        text_lower = text.lower()

        # 1. n-gram 重复检测
        words = text_lower.split()
        repetition_score = 0.0

        # 检测连续重复词 (如 "the the the")
        for i in range(len(words) - 1):
            if words[i] == words[i + 1]:
                repetition_score += 0.1

        # 检测短句重复
        sentences = re.split(r'[。！？.!?\n]', text_lower)
        if len(sentences) >= 4:
            bigrams = [' '.join(sentences[i:i+2]) for i in range(len(sentences)-1)]
            unique_bigrams = len(set(bigrams))
            if unique_bigrams < len(bigrams) * 0.5:
                repetition_score += 0.3

        return min(repetition_score, 1.0)

    def _extract_distribution_features(self, resp: APIResponse) -> Dict:
        """提取分布特征"""
        text = resp.response_text
        words = self._tokenize(text)
        word_counts = Counter(words)

        if not words:
            return {"error": "empty response"}

        ttr = len(set(words)) / len(words)
        hapax = sum(1 for v in word_counts.values() if v == 1) / len(words) if words else 0
        entropy = self._calculate_entropy(words)

        # 高频词统计
        top_10 = word_counts.most_common(10)

        return {
            "word_count": len(words),
            "unique_words": len(set(words)),
            "type_token_ratio": round(ttr, 3),
            "hapax_legomena_ratio": round(hapax, 3),
            "entropy": round(entropy, 3),
            "top_10_words": top_10,
            "repetition_score": round(self._detect_repetition(text), 3),
        }

    def _analyze_consistency(self, responses: List[APIResponse]) -> Dict[str, Any]:
        """分析跨响应的一致性"""
        valid_responses = [r for r in responses if r.error is None]
        if len(valid_responses) < 2:
            return {"consistency_score": 50, "note": "需要至少2个有效响应"}

        # 比较不同温度下的输出差异
        tt_ratios = []
        entropies = []
        lengths = []

        for resp in valid_responses:
            words = self._tokenize(resp.response_text)
            if len(words) >= 3:
                tt_ratios.append(len(set(words)) / len(words))
                entropies.append(self._calculate_entropy(words))
                lengths.append(len(resp.response_text))

        if len(tt_ratios) < 2:
            return {"consistency_score": 50}

        # 计算变异系数 (CV) - 越低越一致
        tt_cv = self._coefficient_variation(tt_ratios)
        ent_cv = self._coefficient_variation(entropies)

        # 低CV = 高一致性
        consistency_score = 50
        if tt_cv < 0.1:
            consistency_score += 25
        elif tt_cv < 0.2:
            consistency_score += 15
        else:
            consistency_score -= 10

        if ent_cv < 0.1:
            consistency_score += 15
        elif ent_cv < 0.2:
            consistency_score += 10
        else:
            consistency_score -= 5

        return {
            "consistency_score": min(100, max(0, consistency_score)),
            "ttr_coefficient_variation": round(tt_cv, 3),
            "entropy_coefficient_variation": round(ent_cv, 3),
            "num_responses_analyzed": len(valid_responses),
        }

    def _coefficient_variation(self, values: List[float]) -> float:
        """计算变异系数"""
        if len(values) < 2:
            return 0
        mean = sum(values) / len(values)
        if mean == 0:
            return 0
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return math.sqrt(variance) / mean

    def _summarize(self, avg_score: float) -> str:
        if avg_score >= 80:
            return "模型输出具有丰富的词汇多样性和良好的统计特征"
        elif avg_score >= 60:
            return "模型输出统计特征符合预期范围"
        elif avg_score >= 40:
            return "模型词汇多样性偏低，可能使用了较小模型"
        else:
            return "模型输出高度重复、词汇贫乏，强烈怀疑是小模型"


AnalyzerFactory.register(DistributionAnalyzer)
