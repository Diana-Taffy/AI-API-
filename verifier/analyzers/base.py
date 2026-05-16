"""
分析器基类与工厂
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Any
from verifier.engine import TestCase, APIResponse


class BaseAnalyzer(ABC):
    """分析器基类 - 所有分析器需继承此类"""

    @abstractmethod
    def analyze(self, case: TestCase, responses: List[APIResponse]) -> Dict[str, Any]:
        """分析单个测试用例的响应，返回分析结果"""
        pass

    @abstractmethod
    def name(self) -> str:
        """分析器名称"""
        pass


class AnalyzerFactory:
    """分析器工厂 - 管理所有分析器的注册和获取"""

    _analyzers: Dict[str, type] = {}

    @classmethod
    def register(cls, analyzer_cls: type):
        instance = analyzer_cls()
        cls._analyzers[instance.name()] = analyzer_cls

    @classmethod
    def get_analyzer(cls, name: str) -> BaseAnalyzer:
        if name not in cls._analyzers:
            raise ValueError(f"未知的分析器: {name}")
        return cls._analyzers[name]()

    @classmethod
    def get_all_analyzers(cls) -> Dict[str, BaseAnalyzer]:
        return {name: cls() for name, cls in cls._analyzers.items()}
