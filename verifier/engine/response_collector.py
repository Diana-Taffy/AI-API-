"""
响应采集模块
负责向目标API发送测试请求并采集响应数据。
参考: LLM-API-Verifier 的 UnifiedLLMClient 设计。
"""

import time
import json
import hashlib
import sqlite3
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional, Dict, List, Any
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
import httpx
from requests.exceptions import JSONDecodeError

from config import Config
from .test_cases import TestCase


@dataclass
class APIResponse:
    """API响应数据"""
    case_id: str
    prompt: str
    response_text: str
    model_declared: Optional[str] = None
    temperature: float = 0.7
    latency_ms: float = 0.0
    token_count_input: int = 0
    token_count_output: int = 0
    finish_reason: Optional[str] = None
    timestamp: str = ""
    raw_metadata: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> Dict:
        return asdict(self)


class ResponseCache:
    """SQLite响应缓存，避免重复调用API"""

    def __init__(self, cache_dir: str = "./test_results/cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "responses.db"
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS response_cache (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT,
                    created_at REAL
                )
            """)

    def _make_key(self, case: TestCase, api_config: Dict) -> str:
        raw = f"{api_config.get('base_url')}|{api_config.get('model_name')}|{case.id}|{case.temperature}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, case: TestCase, api_config: Dict) -> Optional[Dict]:
        key = self._make_key(case, api_config)
        with sqlite3.connect(str(self.db_path)) as conn:
            row = conn.execute(
                "SELECT response_json FROM response_cache WHERE cache_key = ?", (key,)
            ).fetchone()
        if row:
            return json.loads(row[0])
        return None

    def set(self, case: TestCase, api_config: Dict, response: Dict):
        key = self._make_key(case, api_config)
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO response_cache (cache_key, response_json, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(response, ensure_ascii=False), time.time()),
            )

    def clear(self):
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("DELETE FROM response_cache")


class APIResponseCollector:
    """API响应采集器 - 统一发送请求并采集响应"""

    def __init__(self, config: Config):
        self.config = config
        self.api_cfg = config.api_config
        self.cache = ResponseCache(config.get("testing", "cache_dir", default="./test_results/cache"))
        self.cache_enabled = config.get("testing", "cache_enabled", default=True)

    def _chat_completions_url(self) -> str:
        base_url = str(self.api_cfg.get("base_url", "")).strip().rstrip("/")
        if not base_url:
            raise ValueError("API Base URL 不能为空")
        if base_url.endswith("/chat/completions"):
            return base_url
        if base_url.endswith("/v1"):
            return f"{base_url}/chat/completions"
        return f"{base_url}/v1/chat/completions"

    def _response_preview(self, response: requests.Response, limit: int = 300) -> str:
        text = response.text or ""
        text = " ".join(text.split())
        if not text:
            return "<empty body>"
        return text[:limit] + ("..." if len(text) > limit else "")

    def send_request(self, case: TestCase, temperature: Optional[float] = None) -> APIResponse:
        """发送单个测试请求"""
        if self.cache_enabled:
            cached = self.cache.get(case, self.api_cfg)
            if cached:
                return APIResponse(**cached)

        temp = temperature if temperature is not None else case.temperature
        start_time = time.time()

        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_cfg['api_key']}",
            }

            messages = []
            if case.system_prompt:
                messages.append({"role": "system", "content": case.system_prompt})
            messages.append({"role": "user", "content": case.prompt})

            payload = {
                "model": self.api_cfg["model_name"],
                "messages": messages,
                "temperature": temp,
                "max_tokens": min(case.max_tokens, self.api_cfg.get("max_tokens", 2048)),
            }

            request_url = self._chat_completions_url()
            response = requests.post(
                request_url,
                headers=headers,
                json=payload,
                timeout=self.api_cfg.get("timeout", 60),
            )
            response.raise_for_status()
            try:
                data = response.json()
            except JSONDecodeError:
                content_type = response.headers.get("Content-Type", "unknown")
                return APIResponse(
                    case_id=case.id,
                    prompt=case.prompt,
                    response_text="",
                    temperature=temp,
                    latency_ms=round((time.time() - start_time) * 1000, 2),
                    error=(
                        "API返回的不是JSON。"
                        f"实际请求URL: {request_url}; "
                        f"HTTP {response.status_code}; Content-Type: {content_type}; "
                        f"响应预览: {self._response_preview(response)}"
                    ),
                )

            elapsed = (time.time() - start_time) * 1000
            choice = data["choices"][0]
            response_text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
            usage = data.get("usage", {})

            result = APIResponse(
                case_id=case.id,
                prompt=case.prompt,
                response_text=response_text,
                model_declared=data.get("model", self.api_cfg["model_name"]),
                temperature=temp,
                latency_ms=round(elapsed, 2),
                token_count_input=usage.get("prompt_tokens", 0),
                token_count_output=usage.get("completion_tokens", 0),
                finish_reason=finish_reason,
                timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                raw_metadata=data,
            )

            if self.cache_enabled:
                self.cache.set(case, self.api_cfg, result.to_dict())

            return result

        except requests.exceptions.RequestException as e:
            elapsed = (time.time() - start_time) * 1000
            return APIResponse(
                case_id=case.id,
                prompt=case.prompt,
                response_text="",
                temperature=temp,
                latency_ms=round(elapsed, 2),
                error=f"Request failed: {str(e)}",
            )
        except ValueError as e:
            elapsed = (time.time() - start_time) * 1000
            return APIResponse(
                case_id=case.id,
                prompt=case.prompt,
                response_text="",
                temperature=temp,
                latency_ms=round(elapsed, 2),
                error=str(e),
            )

    def send_batch(self, cases: List[TestCase], temperatures: Optional[List[float]] = None) -> Dict[str, List[APIResponse]]:
        """批量发送测试请求"""
        max_workers = self.config.get("testing", "concurrency", default=3)
        results: Dict[str, List[APIResponse]] = {}

        # 收集所有需要发送的 (case, temperature) 组合
        tasks = []
        for case in cases:
            if temperatures:
                for temp in temperatures:
                    tasks.append((case, temp))
            else:
                tasks.append((case, None))

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(self.send_request, case, temp): (case.id, temp)
                for case, temp in tasks
            }

            for future in as_completed(future_map):
                case_id, temp = future_map[future]
                try:
                    resp = future.result()
                except Exception as e:
                    resp = APIResponse(
                        case_id=case_id,
                        prompt="",
                        response_text="",
                        error=f"Execution error: {str(e)}",
                    )
                key = f"{case_id}@t={temp or 'default'}"
                if case_id not in results:
                    results[case_id] = []
                results[case_id].append(resp)

        return results

    def test_connection(self) -> Dict:
        """测试API连接是否正常"""
        test_prompt = TestCase(
            id="connection_test",
            category=self.config._data["scoring"]["weights"].keys().__class__.__name__,
            prompt="Say 'Connection OK' and nothing else.",
            description="连接测试",
        )
        try:
            resp = self.send_request(test_prompt)
            return {
                "success": resp.error is None and "Connection OK" in resp.response_text,
                "latency_ms": resp.latency_ms,
                "model_declared": resp.model_declared,
                "error": resp.error,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
