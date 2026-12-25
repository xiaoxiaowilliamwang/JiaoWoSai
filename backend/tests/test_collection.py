"""Offline coverage for a single-account WeChat sync and date evidence."""
import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    from app import ai

    monkeypatch.setenv("AI_API_KEY", "")
    monkeypatch.setattr(ai, "llm", lambda *args, **kwargs: pytest.fail("unexpected model request"))
    monkeypatch.setattr(ai.httpx, "post", lambda *args, **kwargs: pytest.fail("unexpected HTTP request"))


@pytest.fixture
def db():
    from app.db import Base

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.mark.parametrize(("title", "summary", "expected"), [
    ("报名通知｜编程马拉松", "", True),
    ("校内赛报名延期", "", True),
    ("作品征集启动", "本次机器人挑战赛面向本科生", True),
    ("全国大学生数学建模竞赛参赛队获奖喜报", "参赛报名", False),
    ("创业大赛推荐项目公示", "", False),
    ("机器人挑战赛报名已截止", "", False),
    ("机器人竞赛志愿者招募", "报名中", False),
    ("创业大赛宣讲会报名通知", "欢迎报名", False),
    ("校园黑客松顺利举行", "", False),
    ("往届获奖回顾暨本届大赛报名启动", "", True),
])
def test_filter_before_paid_read(title, summary, expected):
    from app.wechat import competition_post

    assert competition_post(title, summary) is expected


@pytest.mark.parametrize(("line", "start", "end"), [
    ("报名时间：即日起至2027年3月8日", None, "2027-03-08"),
    ("报名截止时间延长至2027年2月28日", None, "2027-02-28"),
    ("报名截止日：2027年1月1日", None, "2027-01-01"),
    ("报名起止时间：2026年12月20日（周日）09:30 至 2027年1月2日", "2026-12-20", "2027-01-02"),
    ("报名时间：2026.12.30—1.08", None, None),
    ("报名时间：2026年12月20日至2027年2月29日", None, None),
    ("报名时间：即日起至3月8日", None, None),
    ("比赛时间：2027年3月8日", None, None),
])
def test_registration_evidence(line, start, end):
    from app.ai import extract

    result = extract("黑客松\n" + line)
    assert result["category"] == "Hackathon"
    assert (result["start"], result["deadline"]) == (start, end)
    if end:
        assert result["evidence"]["deadline"] == line
    else:
        assert "deadline" not in result["evidence"]


def test_model_cannot_control_merge_or_choose_between_batches(monkeypatch):
    from app import ai

    monkeypatch.setenv("AI_API_KEY", "mock")
    response = {
        "title": "创新大赛", "article_title": "伪造标题", "merge_id": 7,
        "reanalysis_target_id": 8, "tags": {}, "description": [],
        "deadline": "2027-02-12", "evidence": {"deadline": "报名截止：2027年2月12日"},
    }
    monkeypatch.setattr(ai, "llm", lambda *args, **kwargs: json.dumps(response))
    result = ai.extract("创新大赛\nA组报名截止：2027年2月12日\nB组报名截止：2027年3月18日")
    assert result["deadline"] is None and "deadline" not in result["evidence"]
    assert result["warnings"] and result["tags"] == [] and isinstance(result["description"], str)
    assert not {"merge_id", "reanalysis_target_id", "article_title"}.intersection(result)
    wrong_date = "文章发布于2027年2月12日，报名截止时间见海报。"
    response["evidence"]["deadline"] = wrong_date
    assert ai.extract(wrong_date)["deadline"] is None


def test_plain_text_is_used_intact_if_html_loses_numbers(monkeypatch):
    from app.wechat import WeChatAdapter

    adapter = WeChatAdapter()
    plain = "机器人挑战赛\n报名截止：2027年1月18日"
    monkeypatch.setattr(adapter, "_request", lambda *args: {
        "html": "<p>机器人挑战赛</p><p>报名截止：年月日</p>", "plain_text": plain,
    })
    assert adapter.fetch("https://mp.weixin.qq.com/s/Example") == plain


def test_alias_does_not_request_same_enabled_account_twice(db, monkeypatch):
    from app.ai import run_source
    from app.db import Source
    from app.wechat import WeChatAdapter

    first = Source(kind="wechat", name="已有公众号", url="gh_ABC", enabled=True)
    other = Source(kind="wechat", name="别名", url="https://mp.weixin.qq.com/s/Article", enabled=True)
    db.add_all([first, other])
    db.flush()
    monkeypatch.setattr(WeChatAdapter, "account_id", lambda self, ref: "gh_ABC")
    monkeypatch.setattr(WeChatAdapter, "posts", lambda *args: pytest.fail("duplicate history request"))
    job = run_source(db, other)
    assert job.status == "failed" and first.name in job.detail and other.url == first.url


def test_bad_article_does_not_block_later_notices_or_duplicate_short_links(db, monkeypatch):
    from app.ai import run_source
    from app.db import Document, Source
    from app.wechat import CimiDataError, WeChatAdapter

    source = Source(kind="wechat", name="测试公众号", url="gh_Test", enabled=True)
    db.add(source)
    db.flush()
    base = "https://mp.weixin.qq.com/s"
    long_url = base + "?__biz=test&mid=123&idx=1&sn=abc"
    title = "大赛报名通知"
    posts = [
        {"title": title, "content_url": base + "/missing"},
        {"title": title, "content_url": long_url.replace("&", "&amp;"), "published_at": "2026-12-08"},
        {"title": title, "content_url": base + "/short?scene=12"},
        {"title": "机器人挑战赛", "content_url": base + "/poster"},
    ]
    calls = []

    def request(self, path, body):
        if path.endswith("/history"):
            return {"items": posts}
        if path.endswith("/long2short"):
            return {"url": base + "/short"}
        url = body["url"]
        calls.append(url)
        if url.endswith("/missing"):
            raise CimiDataError("文章不存在", "1004")
        if url.endswith("/poster"):
            raise CimiDataError("无正文", "5022")
        if "__biz" in url:
            assert url == long_url
            raise CimiDataError("链接需转换", "1002")
        return {"html": "<p>报名截止：<span>2027</span>年<span>3</span>月8日</p>"}

    monkeypatch.setattr(WeChatAdapter, "_request", request)
    job = run_source(db, source)
    assert job.status == "partial" and "文章不存在" in job.detail
    entries = {row.url: row for row in db.scalars(select(Document))}
    assert set(entries) == {long_url, base + "/poster"}
    assert entries[long_url].status == "review"
    info = entries[long_url].extraction
    assert info["article_title"] == title and info["article_published_at"] == "2026-12-08"
    assert info["article_short_url"] == base + "/short"
    assert info["deadline"] == "2027-03-08"
    assert entries[base + "/poster"].extraction["warnings"]
    posts.pop(0)
    calls.clear()
    job = run_source(db, source)
    assert job.status == "success" and "3 条重复" in job.detail and not calls
