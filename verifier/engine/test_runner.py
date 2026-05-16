"""
测试执行引擎
协调测试用例的执行流程，是系统的核心编排模块。
"""

import time
import json
from typing import Dict, List, Optional, Any
from pathlib import Path

from config import Config
from .test_cases import (
    TestCase, TestCategory, ALL_TEST_CASES,
    get_cases_by_category,
)
from .response_collector import APIResponseCollector, APIResponse


class TestRunner:
    """测试执行引擎 - 负责整个测试流程的编排"""

    def __init__(self, config: Config):
        self.config = config
        self.collector = APIResponseCollector(config)
        self.results: Dict[str, Dict] = {}

    def run_connection_test(self) -> Dict:
        """运行连接测试"""
        print("[*] 正在测试API连接...")
        result = self.collector.test_connection()
        if result["success"]:
            print(f"  [OK] 连接成功 | 延迟: {result.get('latency_ms', 'N/A'):.0f}ms | 声明模型: {result.get('model_declared', 'N/A')}")
        else:
            print(f"  [FAIL] 连接失败: {result.get('error', '未知错误')}")
        return result

    def run_all_tests(self, progress_callback=None) -> Dict[str, Any]:
        """运行所有测试"""
        print(f"\n{'='*60}")
        print(f"  Model API Verifier - 模型真实性评估")
        print(f"  目标模型: {self.config.api_config['model_name']}")
        print(f"  API地址: {self.config.api_config['base_url']}")
        print(f"{'='*60}\n")

        # 1. 连接测试
        conn = self.run_connection_test()
        if not conn["success"]:
            return {"error": "API连接失败，请检查配置", "connection_result": conn}

        # 2. 按类别运行测试
        all_results = {}
        categories = [
            (TestCategory.SELF_IDENTIFICATION, "自我声明与身份识别"),
            (TestCategory.KNOWLEDGE_BOUNDARY, "知识边界探测"),
            (TestCategory.CAPABILITY_ASSESSMENT, "能力验证"),
            (TestCategory.STYLE_CONSISTENCY, "风格一致性分析"),
            (TestCategory.TOKEN_DISTRIBUTION, "Token分布特征"),
        ]

        total_cases = sum(len(get_cases_by_category(cat)) for cat, _ in categories)
        completed = 0

        for category, cat_name in categories:
            cases = get_cases_by_category(category)
            if not cases:
                continue

            print(f"\n[阶段] {cat_name} ({len(cases)} 个测试用例)")
            if progress_callback:
                progress_callback(completed, total_cases, cat_name, "阶段开始")

            # 对于 Token 分布，使用多种温度
            temperatures = None
            if category == TestCategory.TOKEN_DISTRIBUTION:
                temperatures = self.config.get("testing", "temperature_variations", default=[0.3, 0.7, 1.0])

            batch_results = self.collector.send_batch(cases, temperatures)
            all_results[category.value] = {
                "name": cat_name,
                "cases": batch_results,
            }

            for case_id, responses in batch_results.items():
                completed += 1
                case_desc = case_id
                base_case_id = case_id.split("@")[0]
                for case in cases:
                    if case.id == base_case_id:
                        case_desc = f"{case.id} - {case.description}"
                        break
                if progress_callback:
                    progress_callback(completed, total_cases, cat_name, case_desc, case, responses)
                for resp in responses:
                    status = "OK" if resp.error is None else "FAIL"
                    print(f"  [{status}] {resp.case_id} | {len(resp.response_text)}字 | {resp.latency_ms:.0f}ms")

        self.results = all_results

        print(f"\n{'='*60}")
        print(f"  测试完成！共执行 {total_cases} 个测试用例")
        print(f"{'='*60}\n")

        return {
            "connection": conn,
            "test_results": all_results,
            "config": self.config.to_dict(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def save_raw_results(self, output_dir: str = "./test_results") -> str:
        """保存原始测试结果到JSON文件"""
        output_path = Path(output_dir) / f"raw_results_{time.strftime('%Y%m%d_%H%M%S')}.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # 转换为可序列化格式
        serializable = {
            "config": self.config.to_dict(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "results": {},
        }

        for category, data in self.results.items():
            serializable["results"][category] = {
                "name": data["name"],
                "responses": {},
            }
            for case_id, responses in data["cases"].items():
                serializable["results"][category]["responses"][case_id] = [
                    r.to_dict() for r in responses
                ]

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(serializable, f, ensure_ascii=False, indent=2)

        print(f"[*] 原始数据已保存至: {output_path}")
        return str(output_path)
