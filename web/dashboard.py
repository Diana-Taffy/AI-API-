"""
Web Dashboard - 基于Flask的Web界面
提供美观的评估操作界面和报告查看功能。

注意: 使用 SSE (Server-Sent Events) 实现实时流式输出。
      Flask的Werkzeug开发服务器支持SSE，生产环境推荐使用Gunicorn + gevent。
"""

import os
import sys
import json
import time
import queue
import threading
import re
from pathlib import Path

# 确保项目根目录在sys.path中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import (
    Flask, render_template_string, request, jsonify, send_file,
    Response, stream_with_context,
)

from config import Config
from verifier.engine import TestRunner
from verifier.engine.test_cases import TestCategory, get_cases_by_category
from verifier.comparison import ScoreEngine
from verifier.report import ReportGenerator


# ============================================================
# HTML 仪表盘模板
# ============================================================
DASHBOARD_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Model API Verifier - Dashboard</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        :root {
            --bg: #f6f7f9;
            --surface: #ffffff;
            --surface-soft: #f9fafb;
            --text: #0f172a;
            --muted: #64748b;
            --line: #e2e8f0;
            --line-strong: #cbd5e1;
            --accent: #2563eb;
            --good: #059669;
            --warn: #d97706;
            --bad: #dc2626;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Noto Sans SC', sans-serif;
            background: var(--bg);
            color: var(--text);
        }
        .navbar {
            position: sticky;
            top: 0;
            z-index: 20;
            background: rgba(255,255,255,0.9);
            color: var(--text);
            padding: 14px 28px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 1px solid var(--line);
            backdrop-filter: blur(14px);
        }
        .brand { display: flex; align-items: center; gap: 10px; }
        .brand-mark { width: 28px; height: 28px; border-radius: 8px; background: #111827; color: #fff; display: inline-flex; align-items: center; justify-content: center; font-weight: 800; font-size: 13px; }
        .navbar h1 { font-size: 18px; letter-spacing: 0; }
        .navbar .subtitle { font-size: 12px; color: var(--muted); margin-top: 3px; }
        .notice { border-bottom: 1px solid #fde68a; background: #fffbeb; color: #92400e; font-size: 12px; text-align: center; padding: 8px 16px; }
        .container { max-width: 1280px; margin: 24px auto; padding: 0 20px; }
        .layout { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 18px; align-items: start; }
        .main-column { min-width: 0; }

        .card {
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 16px;
            padding: 18px;
            margin-bottom: 16px;
            box-shadow: 0 1px 2px rgba(15,23,42,0.04);
        }
        .card h3 { font-size: 14px; margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--line); letter-spacing: 0; }

        .form-group { margin-bottom: 16px; }
        .form-group label { display: block; font-weight: 650; font-size: 13px; margin-bottom: 6px; color: var(--text); }
        .form-group input, .form-group select {
            width: 100%;
            padding: 10px 12px;
            border: 1px solid var(--line-strong);
            border-radius: 10px;
            font-size: 14px;
            transition: border-color 0.2s;
            background: #fff;
            color: var(--text);
        }
        .form-group input:focus, .form-group select:focus {
            outline: none;
            border-color: var(--accent);
            box-shadow: 0 0 0 3px rgba(37,99,235,0.12);
        }
        .form-row { display: grid; grid-template-columns: 1fr; gap: 0; }

        .btn {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 10px 24px;
            border: 1px solid transparent;
            border-radius: 10px;
            font-weight: 600;
            font-size: 15px;
            cursor: pointer;
            transition: all 0.2s;
        }
        .btn-primary { background: #111827; color: white; }
        .btn-primary:hover { background: #0f172a; transform: translateY(-1px); }
        .btn-primary:disabled { background: #aaa; border-color: #aaa; cursor: not-allowed; }
        .btn-secondary { background:#f1f5f9; color:var(--text); border-color: var(--line); }

        .btn-group { display: flex; gap: 12px; margin-top: 8px; flex-wrap: wrap; }

        .status-bar {
            padding: 12px 14px;
            border-radius: 12px;
            margin-bottom: 12px;
            font-size: 14px;
            display: none;
        }
        .status-bar.running { display: block; background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; }
        .status-bar.success { display: block; background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
        .status-bar.error { display: block; background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }

        .log-area {
            background: #0f172a;
            color: #e2e8f0;
            padding: 14px;
            border-radius: 14px;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 13px;
            height: 220px;
            overflow-y: auto;
            display: none;
            line-height: 1.65;
            border: 1px solid #0f172a;
            margin-bottom: 16px;
        }
        .log-area .info { color: #93c5fd; }
        .log-area .success { color: #86efac; font-weight: 700; }
        .log-area .error { color: #fca5a5; }
        .log-area .progress { color: #fde68a; }
        .result-hero { background: linear-gradient(180deg, #ffffff, #f8fafc); border: 1px solid var(--line); border-radius: 20px; padding: 22px; margin-bottom: 16px; box-shadow: 0 10px 30px rgba(15,23,42,0.05); }
        .result-hero-inner { display: grid; grid-template-columns: 180px minmax(0,1fr); gap: 18px; align-items: center; }
        .score-ring { width: 150px; height: 150px; border-radius: 50%; border: 10px solid #111827; display: flex; flex-direction: column; align-items: center; justify-content: center; background: #fff; }
        .score-ring .num { font-size: 42px; font-weight: 850; line-height: 1; }
        .score-ring .unit { color: var(--muted); font-size: 12px; margin-top: 4px; }
        .hero-kicker { font-size: 12px; color: var(--muted); font-weight: 700; text-transform: uppercase; margin-bottom: 6px; }
        .hero-title { font-size: 26px; font-weight: 800; margin-bottom: 8px; }
        .hero-subtitle { color: var(--muted); line-height: 1.7; max-width: 720px; }
        .risk-list { display: grid; gap: 8px; margin-top: 14px; }
        .risk-item { border: 1px solid #fed7aa; background: #fff7ed; color: #9a3412; border-radius: 12px; padding: 10px 12px; font-size: 13px; line-height: 1.5; }
        .score-grid { display: none; grid-template-columns: repeat(3, minmax(180px, 1fr)); gap: 10px; margin-bottom: 16px; }
        .score-grid.show { display: grid; }
        .score-box { border: 1px solid var(--line); background: #fff; border-radius: 14px; padding: 12px; min-height: 94px; }
        .score-box .label { font-size: 12px; color: #555; margin-bottom: 8px; }
        .score-box .value { font-size: 22px; font-weight: 750; }
        .score-box .summary { color: var(--muted); font-size: 12px; line-height: 1.45; margin-top: 8px; }
        .response-list { display: grid; gap: 10px; }
        .response-item { border: 1px solid var(--line); background: #fff; border-radius: 14px; overflow: hidden; }
        .response-item summary { cursor: pointer; list-style: none; padding: 12px 14px; display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; }
        .response-item summary::-webkit-details-marker { display: none; }
        .response-item[open] summary { border-bottom: 1px solid var(--line); background: var(--surface-soft); }
        .response-title { font-weight: 700; font-size: 13px; }
        .response-meta { color: #666; font-size: 12px; margin-top: 4px; }
        .response-badge { border: 1px solid var(--line); border-radius: 999px; padding: 3px 8px; font-size: 12px; white-space: nowrap; background: #f8fafc; }
        .response-body { padding: 14px; display: grid; gap: 12px; }
        .qa-block { border-left: 3px solid var(--line-strong); padding-left: 10px; }
        .qa-label { font-size: 12px; font-weight: 700; color: #555; margin-bottom: 6px; text-transform: uppercase; }
        .qa-text { white-space: pre-wrap; line-height: 1.6; font-size: 13px; color: #111; overflow-wrap: anywhere; }

        .history-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 16px;
            border-bottom: 1px solid #ddd;
        }
        .history-item:last-child { border-bottom: none; }
        .history-item .score { font-weight: 700; font-size: 18px; }
        .history-item .meta { font-size: 13px; color: #555; }
        .history-item .actions { display: flex; gap: 8px; }
        .history-item .actions a {
            padding: 6px 12px;
            border-radius: 8px;
            font-size: 13px;
            text-decoration: none;
            font-weight: 500;
        }
        .history-item .view-link { background: #111827; color: #fff; }

        .empty-state { text-align: center; padding: 30px; color: #777; border: 1px dashed var(--line-strong); border-radius: 12px; background: #fafafa; }

        .footer { text-align: center; color: #777; font-size: 13px; padding: 20px; }

        .preset-btn {
            display: inline-block;
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 12px;
            border: 1px solid var(--line-strong);
            background: white;
            color: var(--text);
            cursor: pointer;
            margin: 2px;
        }
        .preset-btn:hover { background: #111827; color: #fff; }
        .presets { margin-top: 4px; display: flex; gap: 4px; flex-wrap: wrap; }

        @media (max-width: 980px) {
            .layout { grid-template-columns: 1fr; }
            .score-grid { grid-template-columns: repeat(2, minmax(120px, 1fr)); }
            .result-hero-inner { grid-template-columns: 1fr; }
            .score-ring { width: 130px; height: 130px; }
            .history-item { flex-direction: column; gap: 8px; text-align: center; }
        }
    </style>
</head>
<body>
    <nav class="navbar">
        <div class="brand">
            <span class="brand-mark">真</span>
            <div>
                <h1>Model API Verifier</h1>
                <div class="subtitle">AI 模型 API 真实性评估系统</div>
            </div>
        </div>
        <div style="font-size:14px;">v1.0.0</div>
    </nav>
    <div class="notice">检测结果仅供技术参考。建议使用临时 Key，避免主力密钥泄露风险。</div>

    <div class="container">
        <div class="layout">
            <aside>
                <div class="card">
                    <h3>评估配置</h3>
                    <div class="form-row">
                        <div class="form-group">
                            <label>API Key</label>
                            <input type="password" id="apiKey" placeholder="sk-..." value="">
                        </div>
                        <div class="form-group">
                            <label>声明模型名称</label>
                            <input type="text" id="modelName" placeholder="gpt-4o" value="gpt-4o">
                            <div class="presets">
                                <button class="preset-btn" onclick="setModel('gpt-4o')">GPT-4o</button>
                                <button class="preset-btn" onclick="setModel('gpt-5.5')">GPT-5.5</button>
                                <button class="preset-btn" onclick="setModel('gpt-5.4')">GPT-5.4</button>
                                <button class="preset-btn" onclick="setModel('gpt-4o-mini')">GPT-4o mini</button>
                                <button class="preset-btn" onclick="setModel('claude-3.5-sonnet')">Claude 3.5 Sonnet</button>
                                <button class="preset-btn" onclick="setModel('deepseek-chat')">DeepSeek V3</button>
                                <button class="preset-btn" onclick="setModel('qwen2.5-72b')">Qwen 2.5 72B</button>
                            </div>
                        </div>
                    </div>
                    <div class="form-group">
                        <label>API Base URL</label>
                        <input type="text" id="baseUrl" placeholder="https://api.openai.com/v1" value="https://api.openai.com/v1">
                    </div>
                    <div class="form-row">
                        <div class="form-group">
                            <label>并发数</label>
                            <input type="number" id="concurrency" value="3" min="1" max="10">
                        </div>
                        <div class="form-group">
                            <label>温度</label>
                            <input type="number" id="temperature" value="0.7" min="0" max="2" step="0.1">
                        </div>
                    </div>
                    <div class="btn-group">
                        <button class="btn btn-primary" onclick="runTest()" id="runBtn">运行评估</button>
                        <button class="btn btn-secondary" onclick="document.getElementById('apiKey').value=''">清空Key</button>
                    </div>
                </div>
            </aside>

            <main class="main-column">
                <section class="result-hero" id="resultHero">
                    <div class="result-hero-inner">
                        <div class="score-ring">
                            <div class="num" id="heroScore">--</div>
                            <div class="unit">/ 100</div>
                        </div>
                        <div>
                            <div class="hero-kicker">Verification Report</div>
                            <div class="hero-title" id="heroTitle">等待评估</div>
                            <div class="hero-subtitle" id="heroSubtitle">运行后将显示综合可信度、风险等级、关键告警和可复核证据。</div>
                            <div class="risk-list" id="riskList"></div>
                        </div>
                    </div>
                </section>
                <div class="status-bar" id="statusBar"></div>
                <div class="score-grid" id="scoreArea"></div>
                <div class="log-area" id="logArea"></div>

                <div class="card">
                    <h3>AI 回复明细</h3>
                    <div id="responseList" class="response-list">
                        <div class="empty-state">运行评估后，这里会显示每个探针的问题、AI原始回复和请求状态。</div>
                    </div>
                </div>

                <div class="card">
                    <h3>评估历史</h3>
                    <div id="historyList">
                        <div class="empty-state">暂无评估记录，点击"运行评估"开始第一次测试</div>
                    </div>
                </div>
            </main>
        </div>

        <div class="footer">
            Taffy API Verifier v1.0.0 | 数据支持: https://api.taffcloud.xyz
        </div>
    </div>

    <script src="/static/dashboard.js?v={{ asset_version }}"></script>
</body>
</html>"""


def _sse_event(data: dict) -> str:
    """构造 SSE 事件字符串"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _run_evaluation(cfg: Config, msg_queue: queue.Queue):
    """
    在后台线程中执行评估，通过 msg_queue 将进度消息发送给 SSE 流。
    """
    try:
        # 1. 连接测试
        msg_queue.put(_sse_event({"type": "log", "message": "[*] 正在进行连接测试...", "level": "info"}))
        runner = TestRunner(cfg)
        conn = runner.run_connection_test()

        if not conn.get("success"):
            msg_queue.put(_sse_event({
                "type": "error",
                "message": f"[!] 连接失败: {conn.get('error', '未知错误')}"
            }))
            return

        msg_queue.put(_sse_event({"type": "log", "message": "[OK] 连接成功!", "level": "success"}))

        # 2. 运行测试（带进度回调）
        total_cases = get_total_case_count()

        def progress_callback(completed, total, stage=None, case_desc=None, case=None, responses=None):
            detail = ""
            if stage and case_desc == "阶段开始":
                detail = f" | 当前阶段: {stage}"
            elif stage and case_desc:
                detail = f" | 当前阶段: {stage} | 正在检查: {case_desc}"
            progress_msg = {
                "type": "progress",
                "message": f"[进度] {completed}/{total} ({completed * 100 // total}%){detail}"
            }
            msg_queue.put(_sse_event(progress_msg))
            if case and responses:
                for resp in responses:
                    msg_queue.put(_sse_event({
                        "type": "response",
                        "stage": stage,
                        "case_id": case.id,
                        "description": case.description,
                        "prompt": case.prompt,
                        "status": "OK" if resp.error is None else "FAIL",
                        "model_declared": resp.model_declared or "",
                        "latency_ms": resp.latency_ms,
                        "response_text": resp.response_text,
                        "error": resp.error,
                    }))

        raw_results = runner.run_all_tests(progress_callback=progress_callback)
        if "error" in raw_results:
            msg_queue.put(_sse_event({"type": "error", "message": f"[!] {raw_results['error']}"}))
            return

        # 3. 评分
        msg_queue.put(_sse_event({"type": "log", "message": "[*] 正在进行多维度分析评分...", "level": "info"}))
        scorer = ScoreEngine(cfg)
        report = scorer.evaluate(raw_results)
        for dim in report.dimensions.values():
            msg_queue.put(_sse_event({
                "type": "score_detail",
                "name": dim.name,
                "display_name": dim.display_name,
                "score": round(dim.score, 1),
                "weight": dim.weight,
                "weighted_score": round(dim.weighted_score, 1),
                "summary": dim.summary,
            }))
            msg_queue.put(_sse_event({
                "type": "log",
                "message": (
                    f"[评分] {dim.display_name}: {dim.score:.1f}/100 "
                    f"x {dim.weight * 100:.0f}% = {dim.weighted_score:.1f}"
                ),
                "level": "info",
            }))
        for recommendation in report.recommendations[:3]:
            msg_queue.put(_sse_event({
                "type": "log",
                "message": f"[结论] {recommendation}",
                "level": "info",
            }))

        # 4. 生成报告
        timestamp = time.strftime('%Y%m%d_%H%M%S')
        report_file = f"report_{timestamp}.html"
        report_path = f"./test_results/{report_file}"

        generator = ReportGenerator()
        generator.generate(report, report_path)
        meta_path = Path(report_path).with_suffix(".json")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)

        # 保存原始数据
        runner.save_raw_results()

        # 5. 完成通知
        msg_queue.put(_sse_event({
            "type": "complete",
            "message": f"[OK] 评估完成! 总分: {report.total_score:.1f}",
            "score": f"{report.total_score:.1f}",
            "risk_level": report.risk_level,
            "recommendations": report.recommendations,
        }))
        msg_queue.put(_sse_event({
            "type": "report_url",
            "url": f"/report/{report_file}",
        }))

    except Exception as e:
        msg_queue.put(_sse_event({"type": "error", "message": f"[!] 评估出错: {str(e)}"}))

    finally:
        msg_queue.put(None)  # 哨兵，通知流结束


def get_total_case_count() -> int:
    """计算总测试用例数"""
    total = 0
    for cat in TestCategory:
        total += len(get_cases_by_category(cat))
    return total


def create_app():
    """创建Flask应用"""
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'model-api-verifier-secret'

    @app.route('/')
    def index():
        static_path = Path(app.root_path) / "static" / "dashboard.js"
        asset_version = int(static_path.stat().st_mtime) if static_path.exists() else int(time.time())
        return render_template_string(DASHBOARD_TEMPLATE, asset_version=asset_version)

    @app.route('/api/run', methods=['POST'])
    def api_run():
        """运行评估 - 通过SSE实时流式返回进度"""
        data = request.json
        if not data:
            return jsonify({"error": "缺少请求参数"}), 400

        cfg = Config()
        cfg._data["api"]["api_key"] = data.get("api_key", "")
        cfg._data["api"]["model_name"] = data.get("model_name", "gpt-4o")
        cfg._data["api"]["base_url"] = data.get("base_url", "https://api.openai.com/v1")
        cfg._data["api"]["temperature"] = data.get("temperature", 0.7)
        cfg._data["testing"]["concurrency"] = data.get("concurrency", 3)
        cfg._data["testing"]["cache_enabled"] = bool(data.get("cache_enabled", False))

        # 使用队列在线程间传递SSE事件
        msg_queue = queue.Queue()
        thread = threading.Thread(target=_run_evaluation, args=(cfg, msg_queue), daemon=True)
        thread.start()

        def generate():
            # 先yield一个初始事件，告知客户端连接已建立
            yield _sse_event({"type": "log", "message": "[*] SSE连接已建立，评估即将开始...", "level": "info"})
            while True:
                try:
                    event = msg_queue.get(timeout=15)
                except queue.Empty:
                    yield ": heartbeat\n\n"
                    continue
                if event is None:
                    break  # 哨兵，结束
                yield event

        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                'X-Accel-Buffering': 'no',
                'Connection': 'keep-alive',
            }
        )

    @app.route('/api/history')
    def api_history():
        """获取历史记录"""
        reports_dir = Path("./test_results")
        history = []

        if reports_dir.exists():
            for f in sorted(reports_dir.glob("report_*.html"), reverse=True)[:20]:
                try:
                    meta = _load_report_meta(f)
                    history.append({
                        "report_file": f.name,
                        "model_name": meta.get("model_name") or "API评估",
                        "timestamp": meta.get("timestamp") or time.ctime(f.stat().st_mtime),
                        "score": meta.get("total_score", "?"),
                        "risk_level": meta.get("risk_level") or "未知",
                        "base_url": meta.get("api_base_url") or "?",
                    })
                except Exception:
                    pass

        return jsonify({"history": history})

    @app.route('/report/<filename>')
    def view_report(filename):
        """查看报告"""
        report_path = Path(f"./test_results/{filename}")
        if report_path.exists():
            return send_file(str(report_path))
        return "报告未找到", 404

    return app


def _load_report_meta(report_file: Path) -> dict:
    """Load report summary metadata for history display."""
    meta_file = report_file.with_suffix(".json")
    if meta_file.exists():
        with open(meta_file, "r", encoding="utf-8") as f:
            return json.load(f)

    html = report_file.read_text(encoding="utf-8", errors="ignore")
    score_match = re.search(r'<div class="number">\s*([0-9]+(?:\.[0-9]+)?)\s*</div>', html)
    model_match = re.search(r"<h2>(.*?)</h2>", html, re.S)
    risk_match = re.search(r'<span class="risk-badge"[^>]*>\s*(.*?)\s*</span>', html, re.S)
    api_match = re.search(r"<span>🔗\s*(.*?)</span>", html, re.S)

    def clean(value):
        return re.sub(r"\s+", " ", value or "").strip()

    return {
        "total_score": score_match.group(1) if score_match else "?",
        "model_name": clean(model_match.group(1)) if model_match else "API评估",
        "risk_level": clean(risk_match.group(1)) if risk_match else "未知",
        "api_base_url": clean(api_match.group(1)) if api_match else "?",
        "timestamp": time.ctime(report_file.stat().st_mtime),
    }


def start_dashboard(host="127.0.0.1", port=5000, debug=False):
    """启动Dashboard"""
    app = create_app()
    print(f"[*] Web Dashboard启动: http://{host}:{port}")
    app.run(host=host, port=port, debug=debug, threaded=True)
