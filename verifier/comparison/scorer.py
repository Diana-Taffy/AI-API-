"""
评分引擎 - 核心评分逻辑
基于5个维度的加权评估，输出0-100的综合评分。
"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field

from config import Config
from verifier.analyzers import AnalyzerFactory
from verifier.engine import TestCase, TestCategory, APIResponse, get_cases_by_category


@dataclass
class DimensionScore:
    """单维度评分"""
    name: str
    display_name: str
    score: float
    weight: float
    weighted_score: float
    details: List[Dict] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "score": round(self.score, 2),
            "weight": self.weight,
            "weighted_score": round(self.weighted_score, 2),
            "summary": self.summary,
            "details": self.details,
        }


@dataclass
class ScoreReport:
    """完整评分报告"""
    total_score: float
    dimensions: Dict[str, DimensionScore]
    config: Dict
    timestamp: str
    model_name: str
    api_base_url: str
    is_passing: bool
    risk_level: str
    recommendations: List[str] = field(default_factory=list)
    analyzer_raw_results: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "total_score": round(self.total_score, 2),
            "is_passing": self.is_passing,
            "risk_level": self.risk_level,
            "model_name": self.model_name,
            "api_base_url": self.api_base_url,
            "timestamp": self.timestamp,
            "dimensions": {k: v.to_dict() for k, v in self.dimensions.items()},
            "recommendations": self.recommendations,
        }


class ScoreEngine:
    """评分引擎 - 集成分析器结果并生成综合评分"""

    # 维度中文名映射
    DIMENSION_NAMES = {
        "self_identification": "自我声明与身份识别",
        "knowledge_boundary": "知识边界探测",
        "capability_assessment": "能力验证",
        "style_consistency": "风格一致性分析",
        "token_distribution": "Token分布特征",
    }

    def __init__(self, config: Config):
        self.config = config
        self.weights = config.scoring_weights
        self.analyzers = AnalyzerFactory.get_all_analyzers()

    def evaluate(self, raw_results: Dict[str, Any]) -> ScoreReport:
        """
        评估测试结果并生成综合评分
        
        Args:
            raw_results: 来自TestRunner的原始结果
        """
        test_results = raw_results.get("test_results", {})

        # 1. 运行5个维度的分析器
        analyzer_results = self._run_analyzers(test_results)

        # 2. 计算各维度评分
        dimension_scores = self._compute_dimension_scores(analyzer_results)

        # 3. 计算综合可信度
        #
        # 原始加权平均适合“能力打分”，但本项目的目标是判断 API 是否明显
        # 偷换/套皮。真实性评分更适合用“反证扣分”模型：默认可信，
        # 只有出现身份不一致、能力明显降级、安全异常、统计特征异常等证据时扣分。
        raw_weighted_score = sum(ds.weighted_score for ds in dimension_scores.values())
        total_score = self._compute_authenticity_score(dimension_scores, raw_weighted_score)

        # 4. 确定风险等级和建议
        risk_level = self._determine_risk_level(total_score)
        recommendations = self._generate_recommendations(total_score, dimension_scores, analyzer_results)

        # 5. 构建报告
        api_config = raw_results.get("config", {}).get("api", {})

        return ScoreReport(
            total_score=round(total_score, 2),
            dimensions=dimension_scores,
            config=raw_results.get("config", {}),
            timestamp=raw_results.get("timestamp", ""),
            model_name=api_config.get("model_name", "unknown"),
            api_base_url=api_config.get("base_url", ""),
            is_passing=total_score >= self.config.pass_threshold,
            risk_level=risk_level,
            recommendations=recommendations,
            analyzer_raw_results=analyzer_results,
        )

    def _run_analyzers(self, test_results: Dict) -> Dict[str, Any]:
        """运行所有分析器"""
        results = {}

        for category_val, analyzer_name in [
            ("self_identification", "self_identification"),
            ("knowledge_boundary", "knowledge_boundary"),
            ("capability_assessment", "capability_assessment"),
            ("style_consistency", "style_consistency"),
            ("token_distribution", "token_distribution"),
        ]:
            if category_val not in test_results:
                continue

            category_data = test_results[category_val]
            cases_data = category_data.get("cases", {})
            analyzer = self.analyzers.get(analyzer_name)
            if not analyzer:
                continue

            category_analyses = []
            all_scores = []

            # 通过测试用例ID获取TestCase对象
            from verifier.engine.test_cases import get_case_by_id

            for case_id, responses in cases_data.items():
                # case_id可能包含@t=温度后缀
                base_case_id = case_id.split("@")[0]
                case = get_case_by_id(base_case_id)

                if not case:
                    continue

                analysis = analyzer.analyze(case, responses)
                category_analyses.append(analysis)
                if analysis.get("average_score") is not None:
                    all_scores.append(analysis["average_score"])

            avg_score = sum(all_scores) / len(all_scores) if all_scores else 0
            summaries = [a.get("summary", "") for a in category_analyses if a.get("summary")]
            top_summary = summaries[0] if summaries else ""

            results[analyzer_name] = {
                "score": round(avg_score, 2),
                "analyses": category_analyses,
                "summary": top_summary,
            }

        return results

    def _compute_dimension_scores(self, analyzer_results: Dict) -> Dict[str, DimensionScore]:
        """计算各维度评分"""
        dimensions = {}

        for analyzer_name, display_name in self.DIMENSION_NAMES.items():
            weight = self.weights.get(analyzer_name, 0.20)
            result = analyzer_results.get(analyzer_name, {})

            if result:
                score = result.get("score", 0)
                summary = result.get("summary", "")
                analyses = result.get("analyses", [])
            else:
                score = 0
                summary = "未获取到分析结果"
                analyses = []

            dimensions[analyzer_name] = DimensionScore(
                name=analyzer_name,
                display_name=display_name,
                score=score,
                weight=weight,
                weighted_score=score * weight,
                details=analyses,
                summary=summary,
            )

        return dimensions

    def _determine_risk_level(self, total_score: float) -> str:
        """确定风险等级"""
        if total_score >= 85:
            return "低风险 - 模型真实性可信"
        elif total_score >= 70:
            return "低风险 - 模型基本可信"
        elif total_score >= 60:
            return "中风险 - 存在轻度异常，建议进一步验证"
        elif total_score >= 40:
            return "高风险 - 模型可能被替换/降级"
        else:
            return "极高风险 - 几乎确定模型与声明不符"

    def _generate_recommendations(
        self,
        total_score: float,
        dimension_scores: Dict[str, DimensionScore],
        analyzer_results: Dict,
    ) -> List[str]:
        """生成建议"""
        recommendations = []

        if total_score < 60:
            recommendations.append("强烈建议停止使用该API服务，模型真实性严重存疑。")

        if total_score < 40:
            recommendations.append("该API几乎可以确定使用了与声明不符的模型，建议向服务商投诉。")

        # 找出薄弱维度
        weak_dims = []
        for ds in dimension_scores.values():
            if ds.score < 60:
                weak_dims.append(ds.display_name)

        if weak_dims:
            recommendations.append(f"薄弱维度: {'、'.join(weak_dims)}，建议重点关注这些方面的表现。")

        # 检测是否有知识边界异常
        kb = analyzer_results.get("knowledge_boundary", {})
        if kb and kb.get("score", 100) < 50:
            recommendations.append("知识边界测试异常，AI声称的知识截止日期与实际表现不符。")

        # 安全建议
        cap = analyzer_results.get("capability_assessment", {})
        if cap and cap.get("score", 100) < 40:
            recommendations.append("能力验证测试严重不达标，模型在推理/编程等核心能力上远低于预期。")

        if total_score >= 85:
            recommendations.append("模型真实性验证通过，无明显异常。")

        if not recommendations:
            recommendations.append("未发现明显问题，建议定期重复测试以持续监控。")

        return recommendations

    def _compute_authenticity_score(
        self,
        dimension_scores: Dict[str, DimensionScore],
        raw_weighted_score: float,
    ) -> float:
        """
        计算面向“是否套皮/偷换”的可信度分。

        与传统平均分不同，这里采用反证扣分：
        - 75 分以上的维度表示未发现明显异常，只轻微扣分；
        - 60-75 表示有不确定性，但不足以证明造假，中度扣分；
        - 40-60 表示明显异常，重扣；
        - 40 以下视为强反证，严重扣分。

        同时保留原始加权平均作为下限，避免真实低质量结果被过度美化。
        """
        penalty = 0.0

        for dim in dimension_scores.values():
            score = dim.score
            weight = dim.weight

            if score >= 85:
                continue
            if score >= 75:
                penalty += (85 - score) * weight * 0.70
            elif score >= 60:
                penalty += 3.0 + (75 - score) * weight * 1.20
            elif score >= 40:
                penalty += 9.0 + (60 - score) * weight * 1.80
            else:
                penalty += 18.0 + (40 - score) * weight * 2.20

        authenticity_score = 100.0 - penalty
        return round(max(raw_weighted_score, min(100.0, authenticity_score)), 2)
