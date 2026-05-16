"""
可视化评分报告生成器
生成包含图表、评分雷达图、维度分析表格的HTML报告。
使用Plotly生成交互式图表 + Jinja2模板渲染。
"""

import json
import time
import base64
from pathlib import Path
from typing import Dict, Any, List, Optional
from io import BytesIO

import plotly.graph_objects as go
import plotly.express as px
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from jinja2 import Template

from verifier.comparison.scorer import ScoreReport, DimensionScore


# ============================================================
# HTML 报告模板
# ============================================================
REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Model API Verifier - 模型真实性评估报告</title>
    <script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
    <style>
        :root {
            --primary: #2563eb;
            --success: #10b981;
            --warning: #f59e0b;
            --danger: #ef4444;
            --bg: #f8fafc;
            --card: #ffffff;
            --text: #1e293b;
            --text-secondary: #64748b;
            --border: #e2e8f0;
        }
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Noto Sans SC', sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
        }
        .container { max-width: 1200px; margin: 0 auto; padding: 20px; }
        
        /* Header */
        .header {
            background: linear-gradient(135deg, #1e40af, #3b82f6);
            color: white;
            padding: 40px 0;
            margin-bottom: 30px;
        }
        .header h1 { font-size: 28px; margin-bottom: 8px; }
        .header .subtitle { opacity: 0.9; font-size: 16px; }
        
        /* Score Banner */
        .score-banner {
            display: flex;
            align-items: center;
            gap: 30px;
            background: var(--card);
            border-radius: 16px;
            padding: 30px;
            margin-bottom: 24px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .score-circle {
            width: 140px;
            height: 140px;
            border-radius: 50%;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            flex-shrink: 0;
        }
        .score-circle .number { font-size: 48px; line-height: 1; }
        .score-circle .label { font-size: 14px; opacity: 0.9; margin-top: 4px; }
        .score-info { flex: 1; }
        .score-info h2 { font-size: 22px; margin-bottom: 8px; }
        .score-info p { color: var(--text-secondary); margin-bottom: 12px; }
        .score-info .meta { font-size: 14px; color: var(--text-secondary); }
        .score-info .meta span { margin-right: 20px; }
        
        /* Risk Badge */
        .risk-badge {
            display: inline-block;
            padding: 6px 16px;
            border-radius: 20px;
            font-weight: 600;
            font-size: 14px;
        }
        
        /* Cards */
        .card {
            background: var(--card);
            border-radius: 12px;
            padding: 24px;
            margin-bottom: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .card h3 {
            font-size: 18px;
            margin-bottom: 16px;
            color: var(--text);
            padding-bottom: 8px;
            border-bottom: 2px solid var(--border);
        }
        
        /* Grid */
        .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
        .grid-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; }
        
        /* Dimension Cards */
        .dim-card {
            background: var(--card);
            border-radius: 12px;
            padding: 20px;
            border-left: 4px solid var(--primary);
            margin-bottom: 16px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .dim-card .dim-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 8px;
        }
        .dim-card .dim-name { font-weight: 600; font-size: 16px; }
        .dim-card .dim-score { font-weight: 700; font-size: 20px; }
        .dim-card .dim-weight { font-size: 13px; color: var(--text-secondary); }
        .dim-card .dim-summary { font-size: 14px; color: var(--text-secondary); }
        
        /* Recommendations */
        .rec-list { list-style: none; }
        .rec-list li {
            padding: 10px 16px;
            margin-bottom: 8px;
            background: #f1f5f9;
            border-radius: 8px;
            border-left: 3px solid var(--primary);
            font-size: 14px;
        }
        .rec-list li.danger { border-left-color: var(--danger); background: #fef2f2; }
        .rec-list li.warning { border-left-color: var(--warning); background: #fffbeb; }
        .rec-list li.success { border-left-color: var(--success); background: #f0fdf4; }
        
        /* Tables */
        table { width: 100%; border-collapse: collapse; font-size: 14px; }
        th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }
        th { background: #f8fafc; font-weight: 600; color: var(--text-secondary); font-size: 13px; }
        
        /* Progress bar */
        .progress {
            height: 8px;
            background: #e2e8f0;
            border-radius: 4px;
            overflow: hidden;
            margin: 8px 0;
        }
        .progress-bar {
            height: 100%;
            border-radius: 4px;
            transition: width 0.6s ease;
        }
        
        /* Charts container */
        .chart-container { width: 100%; height: 400px; margin: 16px 0; }
        
        /* Responsive */
        @media (max-width: 768px) {
            .grid-2, .grid-3 { grid-template-columns: 1fr; }
            .score-banner { flex-direction: column; text-align: center; }
        }

        /* Footer */
        .footer {
            text-align: center;
            color: var(--text-secondary);
            font-size: 13px;
            padding: 20px 0;
            border-top: 1px solid var(--border);
            margin-top: 30px;
        }
    </style>
</head>
<body>
    <div class="header">
        <div class="container">
            <h1>🔍 Model API Verifier</h1>
            <div class="subtitle">AI模型API真实性评估报告</div>
        </div>
    </div>

    <div class="container">
        <!-- 总分 Banner -->
        <div class="score-banner">
            <div class="score-circle" style="background: {{ score_gradient(total_score) }}">
                <div class="number">{{ "%.0f"|format(total_score) }}</div>
                <div class="label">总分</div>
            </div>
            <div class="score-info">
                <h2>{{ model_name }}</h2>
                <p>
                    <span class="risk-badge" style="background: {{ risk_color(risk_level) }}20; color: {{ risk_color(risk_level) }}">
                        {{ risk_level }}
                    </span>
                    &nbsp; {{ "✅ 通过" if is_passing else "❌ 未通过" }}阈值 ({{ pass_threshold }}分)
                </p>
                <div class="meta">
                    <span>🔗 {{ api_base_url }}</span>
                    <span>🕐 {{ timestamp }}</span>
                </div>
            </div>
        </div>

        <div class="grid-2">
            <!-- 雷达图 -->
            <div class="card">
                <h3>📊 五维评分雷达图</h3>
                <div class="chart-container">{{ radar_chart_html|safe }}</div>
            </div>

            <!-- 维度柱状图 -->
            <div class="card">
                <h3>📈 各维度得分对比</h3>
                <div class="chart-container">{{ bar_chart_html|safe }}</div>
            </div>
        </div>

        <!-- Token分布与风格分析 -->
        <div class="grid-2">
            {% if token_dist_chart_html %}
            <div class="card">
                <h3>📉 Token分布特征</h3>
                <div class="chart-container">{{ token_dist_chart_html|safe }}</div>
            </div>
            {% endif %}
            {% if style_chart_html %}
            <div class="card">
                <h3>🎨 风格特征分析</h3>
                <div class="chart-container">{{ style_chart_html|safe }}</div>
            </div>
            {% endif %}
        </div>

        <!-- 五维评分详情 -->
        <div class="card">
            <h3>📋 各维度评分详情</h3>
            {% for dim in dimensions %}
            <div class="dim-card" style="border-left-color: {{ dim.color }}">
                <div class="dim-header">
                    <div>
                        <div class="dim-name">{{ dim.display_name }}</div>
                        <div class="dim-weight">权重: {{ "%.0f"|format(dim.weight * 100) }}%</div>
                    </div>
                    <div class="dim-score" style="color: {{ dim.color }}">{{ "%.1f"|format(dim.score) }}</div>
                </div>
                <div class="progress">
                    <div class="progress-bar" style="width: {{ dim.score }}%; background: {{ dim.color }}"></div>
                </div>
                <div class="dim-summary">{{ dim.summary }}</div>
                {% if dim.detail_count > 0 %}
                <details style="margin-top: 10px;">
                    <summary style="cursor: pointer; font-size: 13px; color: var(--text-secondary);">
                        查看 {{ dim.detail_count }} 项详细分析
                    </summary>
                    <table style="margin-top: 8px;">
                        <thead>
                            <tr><th>测试用例</th><th>得分</th><th>说明</th></tr>
                        </thead>
                        <tbody>
                            {% for detail in dim.details %}
                            <tr>
                                <td>{{ detail.case_id or detail.id or 'N/A' }}</td>
                                <td>{{ "%.1f"|format(detail.average_score or detail.score or 0) }}</td>
                                <td>{{ detail.summary or (detail.details[0].detected_model_claims|join(',') if detail.details and detail.details[0].detected_model_claims else '') }}</td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </details>
                {% endif %}
            </div>
            {% endfor %}
        </div>

        <!-- 建议 -->
        <div class="card">
            <h3>💡 评估建议</h3>
            <ul class="rec-list">
                {% for rec in recommendations %}
                <li class="{{ 'danger' if '强烈' in rec or '投诉' in rec or '不符合' in rec else 'warning' if '薄弱' in rec or '异常' in rec else 'success' }}">
                    {{ rec }}
                </li>
                {% endfor %}
            </ul>
        </div>

        <div class="footer">
            <p>Generated by Model API Verifier v1.0.0</p>
            <p>数据支持: https://api.taffcloud.xyz</p>
        </div>
    </div>
</body>
</html>"""


class ReportGenerator:
    """报告生成器"""

    def __init__(self):
        self.template = Template(REPORT_TEMPLATE)

    def generate(self, score_report: ScoreReport, output_path: Optional[str] = None) -> str:
        """生成HTML报告"""
        # 生成图表
        radar_html = self._create_radar_chart(score_report)
        bar_html = self._create_bar_chart(score_report)
        token_html = self._create_token_dist_chart(score_report)
        style_html = self._create_style_chart(score_report)

        # 维度颜色
        colors = {
            "self_identification": "#3b82f6",
            "knowledge_boundary": "#10b981",
            "capability_assessment": "#f59e0b",
            "style_consistency": "#8b5cf6",
            "token_distribution": "#ef4444",
        }

        # 准备维度数据
        dims_data = []
        for name, dim in score_report.dimensions.items():
            dim_color = colors.get(name, "#64748b")
            detail_count = sum(
                1 for d in dim.details
                if isinstance(d, dict) and (d.get("details") or d.get("scores"))
            )
            dims_data.append({
                "display_name": dim.display_name,
                "score": dim.score,
                "weight": dim.weight,
                "summary": dim.summary,
                "color": dim_color,
                "details": dim.details,
                "detail_count": detail_count,
            })

        # 渲染HTML
        html = self.template.render(
            total_score=score_report.total_score,
            model_name=score_report.model_name,
            api_base_url=score_report.api_base_url,
            timestamp=score_report.timestamp,
            risk_level=score_report.risk_level,
            is_passing=score_report.is_passing,
            pass_threshold=score_report.config.get("scoring", {}).get("pass_threshold", 60),
            dimensions=dims_data,
            recommendations=score_report.recommendations,
            radar_chart_html=radar_html,
            bar_chart_html=bar_html,
            token_dist_chart_html=token_html,
            style_chart_html=style_html,
            score_gradient=self._score_gradient,
            risk_color=self._risk_color,
        )

        # 保存文件
        if output_path:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[OK] 报告已生成: {output_path}")
        else:
            default_path = f"./test_results/report_{time.strftime('%Y%m%d_%H%M%S')}.html"
            Path(default_path).parent.mkdir(parents=True, exist_ok=True)
            with open(default_path, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[OK] 报告已生成: {default_path}")

        return html

    def _create_radar_chart(self, report: ScoreReport) -> str:
        """创建雷达图 (Plotly)"""
        categories = []
        values = []
        for name, dim in report.dimensions.items():
            categories.append(dim.display_name[:6] + ".." if len(dim.display_name) > 6 else dim.display_name)
            values.append(dim.score)

        # 闭合雷达图
        categories += categories[:1]
        values += values[:1]

        fig = go.Figure()
        fig.add_trace(go.Scatterpolar(
            r=values,
            theta=categories,
            fill='toself',
            name=report.model_name,
            line_color='#3b82f6',
            fillcolor='rgba(59,130,246,0.2)',
        ))
        # 满分参考线
        fig.add_trace(go.Scatterpolar(
            r=[100] * len(categories),
            theta=categories,
            fill='none',
            name='满分线',
            line=dict(color='rgba(16,185,129,0.3)', dash='dash'),
        ))
        fig.update_layout(
            polar=dict(
                radialaxis=dict(visible=True, range=[0, 100]),
                bgcolor='rgba(248,250,252,0.8)',
            ),
            showlegend=True,
            margin=dict(l=80, r=80, t=20, b=20),
            paper_bgcolor='rgba(0,0,0,0)',
            font=dict(size=12),
        )
        return fig.to_html(full_html=False, include_plotlyjs=False)

    def _create_bar_chart(self, report: ScoreReport) -> str:
        """创建柱状图"""
        dims = list(report.dimensions.keys())
        scores = [report.dimensions[d].score for d in dims]
        labels = [report.dimensions[d].display_name[:8] for d in dims]
        weights = [report.dimensions[d].weighted_score for d in dims]

        colors_bar = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ef4444']

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=labels,
            y=scores,
            name='原始得分',
            marker_color=colors_bar[:len(labels)],
            text=[f"{s:.1f}" for s in scores],
            textposition='outside',
        ))
        fig.add_trace(go.Bar(
            x=labels,
            y=weights,
            name='加权得分',
            marker_color='rgba(100,116,139,0.6)',
            text=[f"{w:.1f}" for w in weights],
            textposition='outside',
        ))
        fig.update_layout(
            barmode='group',
            yaxis=dict(range=[0, 110], title="得分"),
            legend=dict(orientation='h', y=-0.2),
            margin=dict(l=40, r=20, t=20, b=50),
            paper_bgcolor='rgba(0,0,0,0)',
            plot_bgcolor='rgba(248,250,252,0.8)',
            font=dict(size=12),
        )
        return fig.to_html(full_html=False, include_plotlyjs=False)

    def _create_token_dist_chart(self, report: ScoreReport) -> str:
        """创建Token分布图"""
        dim = report.dimensions.get("token_distribution")
        if not dim or not dim.details:
            return ""

        # 提取TTR和熵值数据
        ttrs = []
        hapaxes = []
        entropies = []
        labels = []

        for analysis in dim.details:
            case_id = analysis.get("case_id", "?")
            labels.append(case_id)
            avg_score = analysis.get("average_score", 0)
            # Try to get detailed features
            details_list = analysis.get("details", [])
            if details_list:
                # Take first detail's features
                feat = details_list[0] if isinstance(details_list[0], dict) else {}
                ttrs.append(feat.get("type_token_ratio", avg_score / 100))
                hapaxes.append(feat.get("hapax_legomena_ratio", 0))
                entropies.append(feat.get("entropy", 0))

        if not ttrs:
            return ""

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=labels,
            y=ttrs,
            mode='lines+markers',
            name='TTR (词汇多样性)',
            line=dict(color='#3b82f6', width=2),
        ))
        fig.add_trace(go.Scatter(
            x=labels,
            y=hapaxes,
            mode='lines+markers',
            name='Hapax比率',
            line=dict(color='#10b981', width=2),
        ))
        fig.add_trace(go.Bar(
            x=labels,
            y=entropies,
            name='信息熵',
            marker_color='rgba(245,158,11,0.5)',
            yaxis='y2',
        ))
        fig.update_layout(
            yaxis=dict(title="比率", range=[0, 1]),
            yaxis2=dict(title="熵值", overlaying='y', side='right', range=[0, max(entropies + [1]) * 1.2]),
            legend=dict(orientation='h', y=-0.3),
            margin=dict(l=40, r=40, t=20, b=60),
            paper_bgcolor='rgba(0,0,0,0)',
            font=dict(size=11),
        )
        return fig.to_html(full_html=False, include_plotlyjs=False)

    def _create_style_chart(self, report: ScoreReport) -> str:
        """创建风格分析图"""
        dim = report.dimensions.get("style_consistency")
        if not dim or not dim.details:
            return ""

        styles_data = []
        for analysis in dim.details:
            details_list = analysis.get("details", [])
            for d in details_list[:5]:
                if isinstance(d, dict) and d.get("word_count"):
                    styles_data.append(d)

        if not styles_data:
            return ""

        labels = [f"用例{i+1}" for i in range(len(styles_data))]
        word_counts = [d.get("word_count", 0) for d in styles_data]
        sent_counts = [d.get("sentence_count", 0) for d in styles_data]

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=labels, y=word_counts,
            name='词数',
            marker_color='#8b5cf6',
        ))
        fig.add_trace(go.Scatter(
            x=labels, y=sent_counts,
            name='句数',
            mode='lines+markers',
            line=dict(color='#ef4444', width=2),
            yaxis='y2',
        ))
        fig.update_layout(
            yaxis=dict(title="词数"),
            yaxis2=dict(title="句数", overlaying='y', side='right'),
            legend=dict(orientation='h', y=-0.2),
            margin=dict(l=40, r=40, t=20, b=40),
            paper_bgcolor='rgba(0,0,0,0)',
            font=dict(size=11),
        )
        return fig.to_html(full_html=False, include_plotlyjs=False)

    @staticmethod
    def _score_gradient(score: float) -> str:
        """根据得分返回渐变色"""
        if score >= 80:
            return "linear-gradient(135deg, #059669, #10b981)"
        elif score >= 60:
            return "linear-gradient(135deg, #d97706, #f59e0b)"
        elif score >= 40:
            return "linear-gradient(135deg, #dc2626, #ef4444)"
        else:
            return "linear-gradient(135deg, #991b1b, #dc2626)"

    @staticmethod
    def _risk_color(risk: str) -> str:
        if "低" in risk:
            return "#10b981"
        elif "中" in risk:
            return "#f59e0b"
        elif "高" in risk:
            return "#ef4444"
        else:
            return "#dc2626"


def generate_summary_text(report: ScoreReport) -> str:
    """生成纯文本摘要"""
    lines = [
        "=" * 55,
        "  Model API Verifier - 模型真实性评估摘要",
        "=" * 55,
        f"  目标模型: {report.model_name}",
        f"  API地址: {report.api_base_url}",
        f"  总分: {report.total_score:.1f} / 100",
        f"  风险等级: {report.risk_level}",
        f"  评估结果: {'[通过]' if report.is_passing else '[未通过]'}",
        f"  评估时间: {report.timestamp}",
        "-" * 55,
        "  各维度评分:",
    ]

    for dim in report.dimensions.values():
        bar = "█" * int(dim.score / 5) + "░" * (20 - int(dim.score / 5))
        lines.append(f"    {dim.display_name:<12} {dim.score:>5.1f}分 |{bar}|")

    lines.append("-" * 55)
    lines.append("  评估建议:")
    for rec in report.recommendations:
        lines.append(f"    · {rec}")

    lines.append("=" * 55)
    return "\n".join(lines)
