"""Unit tests for the question-first streaming parser (offline, no network)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from interview_agent.audio.qa import QuestionFirstParser, clean_fragment, is_no_question


def run(text: str, chunks: int = 3, fallback: str = "原始转录内容"):
    """Feed `text` in `chunks`-sized pieces and collect all events."""
    parser = QuestionFirstParser(fallback_question=fallback)
    events = []
    step = max(1, len(text) // chunks)
    for i in range(0, len(text), step):
        events.extend(parser.feed(text[i:i + step]))
    events.extend(parser.finish())
    return events


def split(events):
    question = None
    answer = ""
    for kind, value, _meta in events:
        if kind == "question":
            question = value
        else:
            answer += value
    return question, answer


def test_normal_stream():
    events = run("问题：请介绍下你的项目\n回答：这个项目主要做的是实时面试辅助。")
    question, answer = split(events)
    assert question == "请介绍下你的项目"
    assert answer == "这个项目主要做的是实时面试辅助。"


def test_question_released_before_answer_arrives():
    """The question must be available as soon as its line completes."""
    parser = QuestionFirstParser(fallback_question="fallback")
    events = parser.feed("问题：什么是向量数据库？\n回答：")
    kinds = [e[0] for e in events]
    assert kinds[0] == "question"
    assert events[0][1] == "什么是向量数据库？"


def test_markdown_markers():
    events = run("**问题：** RAG 和微调怎么选？\n**回答：** 看数据量。")
    question, answer = split(events)
    assert question == "RAG 和微调怎么选？"
    assert answer == "看数据量。"


def test_no_question_skipped():
    parser = QuestionFirstParser(fallback_question="嗯嗯好的")
    events = parser.feed("问题：无\n")
    assert events[0][2]["skipped"] is True
    assert split(parser.finish())[1] == ""


def test_format_ignored_falls_back():
    events = run("这个问题问得好，我先说结论。")
    question, answer = split(events)
    assert question == "原始转录内容"
    assert "先说结论" in answer


def test_question_on_next_line():
    events = run("问题：\n请说说你遇到的最大挑战\n回答：当时我们在做...")
    question, answer = split(events)
    assert question == "请说说你遇到的最大挑战"
    assert answer == "当时我们在做..."


def test_same_line_markers():
    events = run("问题：讲讲缓存穿透 回答：可以用布隆过滤器。")
    question, answer = split(events)
    assert question == "讲讲缓存穿透"
    assert answer == "可以用布隆过滤器。"


def test_finish_without_trailing_newline():
    parser = QuestionFirstParser(fallback_question="fallback")
    assert parser.feed("问题：你平时怎么调优LLM延迟") == []
    events = parser.finish()
    assert events[0][0] == "question"
    assert events[0][1] == "你平时怎么调优LLM延迟"


def test_answer_marker_split_across_chunks():
    parser = QuestionFirstParser(fallback_question="fallback")
    events = parser.feed("问题：什么是 Agent？\n回")
    assert [e[0] for e in events] == ["question"]
    events = parser.feed("答：Agent 是能调用工具的模型。")
    assert "".join(e[1] for e in events if e[0] == "answer") == "Agent 是能调用工具的模型。"


def test_no_marker_at_all():
    parser = QuestionFirstParser(fallback_question="转录文本")
    events = parser.finish()
    assert events[0] == ("question", "转录文本", {"skipped": False, "fallback": True})


def test_clean_fragment_and_no_question():
    assert clean_fragment(' **"什么是RAG？"** ') == '什么是RAG？'
    assert is_no_question("无。")
    assert is_no_question("None")
    assert not is_no_question("无监督学习是什么")
