#!/usr/bin/env python3
"""
Model API Verifier 主入口
支持CLI模式和Web Dashboard模式。

用法:
  # CLI 模式
  python main.py run --api-key sk-xxx --model gpt-4o --base-url https://api.openai.com/v1
  
  # Web Dashboard 模式
  python main.py web --port 5000
  
  # 查看配置
  python main.py config show
"""

import sys
import os
import json
import time
from pathlib import Path

# 确保项目根目录在sys.path中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import click
from config import Config
from verifier.engine import TestRunner
from verifier.comparison import ScoreEngine, ScoreReport
from verifier.report import ReportGenerator, generate_summary_text


@click.group()
@click.version_option(version="1.0.0", prog_name="Model API Verifier")
def cli():
    """Model API Verifier - AI模型API真实性评估系统"""
    pass


@cli.command()
@click.option("--api-key", envvar="API_KEY", required=True, help="API密钥")
@click.option("--model", envvar="MODEL_NAME", default="gpt-4o", help="声明模型名称")
@click.option("--base-url", envvar="API_BASE_URL", default="https://api.openai.com/v1", help="API基础URL")
@click.option("--temperature", default=0.7, type=float, help="采样温度")
@click.option("--config", "config_path", default=None, help="配置文件路径")
@click.option("--output", default=None, help="报告输出路径")
@click.option("--no-cache", is_flag=True, help="禁用缓存")
@click.option("--concurrency", default=3, type=int, help="并发数")
@click.option("--skip-connection-test", is_flag=True, help="跳过连接测试")
def run(api_key, model, base_url, temperature, config_path, output, no_cache, concurrency, skip_connection_test):
    """运行模型真实性评估"""
    # 加载配置
    cfg = Config(config_path)
    # 覆盖配置
    cfg._data["api"]["api_key"] = api_key
    cfg._data["api"]["model_name"] = model
    cfg._data["api"]["base_url"] = base_url
    cfg._data["api"]["temperature"] = temperature
    if no_cache:
        cfg._data["testing"]["cache_enabled"] = False
    if concurrency:
        cfg._data["testing"]["concurrency"] = concurrency

    print(f"""
╔══════════════════════════════════════════════════════════╗
║           Model API Verifier - 模型真实性评估             ║
╠══════════════════════════════════════════════════════════╣
║  目标模型: {model:<40}  ║
║  API服务: {base_url:<40}  ║
║  并发数  : {concurrency:<40}  ║
║  缓存    : {'启用' if not no_cache else '禁用':<40}  ║
╚══════════════════════════════════════════════════════════╝
""")

    # 1. 运行测试
    runner = TestRunner(cfg)

    if not skip_connection_test:
        conn = runner.run_connection_test()
        if not conn.get("success"):
            click.secho(f"[✗] API连接失败: {conn.get('error', '未知错误')}", fg="red")
            sys.exit(1)

    print("\n[*] 开始执行测试用例...")
    raw_results = runner.run_all_tests()

    if "error" in raw_results:
        click.secho(f"[✗] {raw_results['error']}", fg="red")
        sys.exit(1)

    # 2. 评分
    print("[*] 正在进行多维度分析评分...")
    scorer = ScoreEngine(cfg)
    report = scorer.evaluate(raw_results)

    # 3. 生成报告
    output_dir = output or f"./test_results/report_{time.strftime('%Y%m%d_%H%M%S')}.html"
    generator = ReportGenerator()
    generator.generate(report, output_dir)

    # 4. 保存原始数据
    runner.save_raw_results()

    # 5. 打印摘要
    print(generate_summary_text(report))

    # 6. 返回退出码
    if not report.is_passing:
        click.secho("\n⚠️  评分低于通过阈值，模型真实性存疑！", fg="yellow")
        sys.exit(1)
    else:
        click.secho("\n✓ 模型真实性验证通过！", fg="green")


@cli.command()
def config():
    """显示当前配置"""
    cfg = Config()
    import yaml
    print(yaml.dump(cfg.to_dict(), default_flow_style=False, allow_unicode=True))


@cli.command()
@click.option("--port", default=5000, type=int, help="Web Dashboard端口")
@click.option("--host", default="127.0.0.1", help="绑定地址")
@click.option("--debug", is_flag=True, help="调试模式")
def web(port, host, debug):
    """启动Web Dashboard"""
    try:
        from web.dashboard import start_dashboard
        click.echo(f"[*] 启动Web Dashboard: http://{host}:{port}")
        start_dashboard(host=host, port=port, debug=debug)
    except ImportError as e:
        click.secho(f"[✗] Web Dashboard依赖缺失: {e}", fg="red")
        click.echo("请安装依赖: pip install flask")
        sys.exit(1)


@cli.command()
def list_models():
    """列出支持的参考模型"""
    cfg = Config()
    print("\n支持的参考模型:")
    print("-" * 70)
    print(f"{'模型名称':<20} {'提供商':<15} {'知识截止':<15} {'上下文':<10}")
    print("-" * 70)
    for name, info in cfg.reference_models.items():
        print(f"{name:<20} {info.get('provider', '-'):<15} "
              f"{info.get('knowledge_cutoff', '-'):<15} {info.get('context_window', '?'):<10}")
    print("-" * 70)


if __name__ == "__main__":
    cli()
