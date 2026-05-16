"""analyzers 包初始化"""
from .base import BaseAnalyzer, AnalyzerFactory

# 导入并注册所有分析器
from . import self_id_analyzer
from . import knowledge_boundary
from . import capability_analyzer
from . import style_analyzer
from . import distribution_analyzer

__all__ = ["BaseAnalyzer", "AnalyzerFactory"]
