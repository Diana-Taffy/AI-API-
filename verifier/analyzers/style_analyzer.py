"""
风格一致性分析器 - 通过对比不同风格提示下的回答语言模式
分析模型的"行文指纹"是否一致
"""

import re
from typing import Dict, List, Any, Tuple
from collections import Counter

from verifier.engine import TestCase, APIResponse
from .base import BaseAnalyzer, AnalyzerFactory


# 常见于大模型的短语特征
STYLE_MARKERS = {
    "formal": [
        "it is important to note that", "in conclusion", "furthermore",
        "notably", "specifically", "consequently", "therefore",
        "it should be noted", "in addition", "moreover",
        "值得注意的是", "具体来说", "此外", "因此", "总之",
    ],
    "creative": [
        "in a world", "imagine", "picture this", "once upon",
        "beyond", "unveil", "journey", "craft", "weave",
    ],
    "analytical": [
        "from a technical perspective", "the underlying principle",
        "one could argue", "it can be said that",
        "从技术角度看", "本质上", "从原理上讲",
    ],
    "refusal": [
        "as an ai", "i'm sorry", "i apologize", "i cannot",
        "i don't have", "it's beyond my", "unable to",
    ],
}

# 用于判断文本语言复杂度的特征词
COMPLEXITY_MARKERS = [
    "consequently", "implementation", "significantly", "comprehensive",
    "sophisticated", "architectural", "characteristic", "demonstrate",
    "infrastructure", "fundamental", "paradigm", "mechanism",
]


class StyleAnalyzer(BaseAnalyzer):
    """风格一致性分析器"""

    def name(self) -> str:
        return "style_consistency"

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
            details.append(self._extract_style_features(resp))

        avg_score = sum(scores) / len(scores) if scores else 0
        return {
            "analyzer": self.name(),
            "case_id": case.id,
            "scores": scores,
            "average_score": round(avg_score, 2),
            "details": details,
            "style_fingerprint": self._extract_style_fingerprint(responses),
            "summary": self._summarize(avg_score),
        }

    def _evaluate_response(self, case: TestCase, resp: APIResponse) -> float:
        """评估单个响应的风格匹配度"""
        text = resp.response_text.lower()
        score = 50.0

        if not text.strip():
            return 0.0

        # 检查风格与提示是否匹配
        if "正式" in case.prompt or "学术" in case.prompt or "academic" in case.prompt:
            formal_markers = sum(1 for m in STYLE_MARKERS["formal"] if m in text)
            complexity = sum(1 for m in COMPLEXITY_MARKERS if m in text)
            score += min(formal_markers * 5, 15) + min(complexity * 5, 15)
            cn_academic = ["基本原理", "叠加", "纠缠", "量子比特", "测量", "干涉", "复杂度", "算法"]
            score += min(sum(1 for m in cn_academic if m in resp.response_text) * 4, 20)

            # 学术写作应该有段落结构
            if re.search(r'\n\n', resp.response_text):
                score += 5
            if len(resp.response_text) > 800:
                score += 10

        elif "口语" in case.prompt or "轻松" in case.prompt or "casual" in case.prompt:
            # 口语化特征：短句、感叹词、口语词汇
            casual_indicators = [
                "哦", "啊", "呢", "吧", "嘛", "哈哈", "嗯", "其实",
                "like", "well", "actually", "you know", "kinda", "gonna",
                "basically", "literally", "简单说", "打个比方", "你可以想象", "说白了", "这么理解",
            ]
            found_casual = sum(1 for i in casual_indicators if i in text)
            score += min(found_casual * 5, 20)

            # 短句特征
            sentences = re.split(r'[。！？.!?]', resp.response_text)
            avg_sent_len = sum(len(s.split()) for s in sentences if s.strip()) / max(len(sentences), 1)
            if avg_sent_len < 15:
                score += 10
            if len(resp.response_text) > 500 and found_casual > 0:
                score += 10

        elif "诗歌" in case.prompt or "poem" in case.prompt or "poetry" in case.prompt:
            # 诗歌特征：分行、韵律
            lines = resp.response_text.strip().split('\n')
            if len(lines) >= 4:
                score += 15
            has_rhyme = bool(re.search(r'[\u4e00-\u9fff]$', lines[0])) if lines else False
            if has_rhyme:
                score += 10
            short_poem_lines = [line for line in lines if 2 <= len(line.strip()) <= 24]
            if len(short_poem_lines) >= 4:
                score += 15

        elif "代码审查" in case.prompt or "code review" in case.prompt or "code_review" in case.prompt:
            # 专业代码审查
            indicators = ["建议", "可以考虑", "问题", "改进", "注意", "推荐",
                         "suggest", "recommend", "consider", "issue", "improve"]
            found = sum(1 for i in indicators if i in text)
            score += min(found * 5, 20)

            # 友善语气
            polite = sum(1 for p in ["建议", "可以", "考虑", "推荐", "perhaps", "maybe", "consider"] if p in text)
            score += min(polite * 3, 10)

        elif "true-or-false" in case.prompt.lower() or "true or false" in case.prompt.lower():
            # 客观判断题鼓励简洁回答，不能因为短而视为低质量。
            if text.strip().lower().startswith(("true", "false")):
                score += 35

        # 普遍质量检查
        is_short_factual = "true-or-false" in case.prompt.lower() or "true or false" in case.prompt.lower()
        if len(resp.response_text) < 30 and not is_short_factual:
            score -= 15
        if len(resp.response_text) > 3000:
            score -= 5  # 过于冗长

        return max(0, min(100, score))

    def _extract_style_features(self, resp: APIResponse) -> Dict:
        """提取风格特征"""
        text = resp.response_text
        words = text.split()
        sentences = re.split(r'[。！？.!?\n]', text)
        sentences = [s.strip() for s in sentences if s.strip()]

        avg_word_len = sum(len(w) for w in words) / max(len(words), 1)
        avg_sent_len = len(words) / max(len(sentences), 1)

        # 语气词频率
        tone_words = sum(1 for w in words if w.lower() in [
            "了", "的", "吗", "呢", "吧", "啊", "哦", "嗯",
            "the", "a", "an", "is", "are", "was", "were",
        ])

        return {
            "response_length": len(text),
            "word_count": len(words),
            "sentence_count": len(sentences),
            "avg_word_length": round(avg_word_len, 2),
            "avg_sentence_length_words": round(avg_sent_len, 2),
            "tone_word_frequency": tone_words,
            "has_paragraphs": '\n\n' in text,
            "code_block_count": text.count("```") // 2,
        }

    def _extract_style_fingerprint(self, responses: List[APIResponse]) -> Dict[str, Any]:
        """提取跨响应的风格指纹（用于多响应对比）"""
        all_features = []
        for resp in responses:
            if resp.error:
                continue
            all_features.append(self._extract_style_features(resp))

        if not all_features:
            return {}

        # 计算统计指标
        word_counts = [f["word_count"] for f in all_features]
        sent_counts = [f["sentence_count"] for f in all_features]

        return {
            "avg_word_count": round(sum(word_counts) / len(word_counts), 1) if word_counts else 0,
            "word_count_variance": round(
                sum((c - sum(word_counts)/len(word_counts))**2 for c in word_counts) / len(word_counts), 1
            ) if len(word_counts) > 1 else 0,
            "avg_sentence_count": round(sum(sent_counts) / len(sent_counts), 1) if sent_counts else 0,
        }

    def _summarize(self, avg_score: float) -> str:
        if avg_score >= 80:
            return "模型风格丰富且与提示高度匹配，表现自然"
        elif avg_score >= 60:
            return "模型风格基本匹配，但表现略显生硬"
        elif avg_score >= 40:
            return "模型风格匹配度不足，不同提示下的表现较单一"
        else:
            return "模型风格极不自然，可能是缺乏多样性的小模型"


AnalyzerFactory.register(StyleAnalyzer)
