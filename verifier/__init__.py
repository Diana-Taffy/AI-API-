"""
Model API Verifier - AI模型API真实性评估系统

用于检测API模型是否存在偷换底层模型的行为，基于多维度的行为指纹分析
和输出特征对比，生成可视化的评分报告。

参考开源项目:
  - CCFingerprint (HoneyMeta): 四阶段自问答身份指纹识别
  - LLM-API-Verifier (qiyongzheng): 模块化LLM API验证框架
  - LLMmap (USENIX Security '25): 基于行为探针的LLM指纹识别
"""

__version__ = "1.0.0"
__author__ = "Model API Verifier Team"
