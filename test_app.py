"""
项目核心逻辑自动化测试。

运行方式：
    .venv/bin/python -m pytest -q

说明：
- 测试不会调用真实大模型，也不会消耗 API 额度；
- 在导入 app 之前设置一个假的 LLM_API_KEY，保证 CI 环境没有 .env 时也能导入；
- 重点覆盖 CSV BOM、Prompt 拼接、知识库未命中兜底判断。
"""

import os
import sys
from pathlib import Path

# 在导入 app 之前提供最小可用的环境变量，避免 app.py 因缺少 API Key 而停止
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ.setdefault("LLM_BASE_URL", "https://example.com")
os.environ.setdefault("LLM_MODEL", "test-model")

# 保证从项目根目录以外的位置运行 pytest 时也能找到 app.py
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import pandas as pd
import pytest

import app


def test_load_knowledge_handles_bom(tmp_path):
    """CSV 带 BOM 头时，应能正确读取，且列名/内容不残留 \\ufeff。"""
    csv_path = tmp_path / "kb_bom.csv"
    pd.DataFrame(
        {
            "序号": [1],
            "中文标题": ["测试标题"],
            "中文正文": ["测试正文"],
        }
    ).to_csv(csv_path, index=False, encoding="utf-8-sig")

    # 确认测试文件确实带有 UTF-8 BOM
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")

    entries = app.load_knowledge(str(csv_path))

    assert entries == [{"title": "测试标题", "body": "测试正文"}]
    assert not entries[0]["title"].startswith("\ufeff")


def test_load_real_csv():
    """项目真实知识库应能被正常读取，并返回 title/body 结构。"""
    csv_path = BASE_DIR / app.CSV_PATH
    entries = app.load_knowledge(str(csv_path))

    assert isinstance(entries, list)
    assert entries, "知识库不应为空"

    for entry in entries:
        assert set(entry.keys()) == {"title", "body"}
        assert not entry["title"].startswith("\ufeff")
        assert not entry["body"].startswith("\ufeff")


def test_load_knowledge_missing_columns(tmp_path):
    """缺少「中文标题」或「中文正文」时，应抛出明确的中文错误。"""
    csv_path = tmp_path / "bad.csv"
    pd.DataFrame({"序号": [1], "标题": ["x"]}).to_csv(
        csv_path,
        index=False,
        encoding="utf-8-sig",
    )

    with pytest.raises(ValueError, match="缺少必需的列"):
        app.load_knowledge(str(csv_path))


def test_build_chat_messages_contains_knowledge_and_question():
    """System Prompt 应包含知识库，历史消息应包含用户问题且不携带前端字段。"""
    knowledge = "## 兑换码怎么用？\nAndroid 在游戏内兑换，iOS 在官网兑换。"
    history = [
        {"role": "user", "content": "兑换码怎么用？", "id": "user-1"},
        {
            "role": "assistant",
            "content": "Android 请在游戏内兑换。",
            "id": "assistant-1",
            "sources": [{"title": "兑换码怎么用？", "body": "..."}],
        },
    ]

    messages = app.build_chat_messages(knowledge, history)

    # 第一条必须是包含知识库的 System Prompt
    assert messages[0]["role"] == "system"
    assert "Android 在游戏内兑换" in messages[0]["content"]

    # 用户问题必须原样进入消息列表
    assert messages[1] == {"role": "user", "content": "兑换码怎么用？"}

    # 前端字段 id / sources 不应传给大模型
    assert messages[2] == {"role": "assistant", "content": "Android 请在游戏内兑换。"}
    assert all(set(message.keys()) == {"role", "content"} for message in messages)


def test_system_prompt_contains_strict_rules_and_fallback():
    """System Prompt 必须包含严格约束和固定的未命中兜底文案。"""
    prompt = app.build_system_prompt("测试知识")

    assert "严格且仅根据" in prompt
    assert "严禁利用你自己的先验知识" in prompt
    assert "抱歉，知识库中未找到相关信息，建议您联系人工客服。" in prompt


def test_knowledge_miss_detection():
    """命中兜底文案时应触发转人工，正常回答不应触发。"""
    fallback_answer = "抱歉，知识库中未找到相关信息，建议您联系人工客服。"
    normal_answer = "iOS 请前往官方兑换网站 hsr.hoyoverse.com/gift 操作。"

    assert app.is_knowledge_miss(fallback_answer) is True
    assert app.is_knowledge_miss(normal_answer) is False
