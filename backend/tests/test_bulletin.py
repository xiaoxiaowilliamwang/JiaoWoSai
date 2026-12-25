"""Exercise public listings, admin review and the scheduler without any live feeds."""
from datetime import datetime, timedelta, timezone
from threading import Lock
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker


FEED = "/api/wechat/competitions"
SOURCES = "/api/admin/sources"
ARTICLE = "https://mp.weixin.qq.com/s/"


@pytest.fixture
def site(tmp_path, monkeypatch):
    # Import lazily so collecting this module cannot choose the workflow suite's DB.
    url = "sqlite:///" + str(tmp_path / "bulletin.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_API_KEY", "")
    monkeypatch.setenv("CIMIDATA_APP_ID", "")
    monkeypatch.setenv("CIMIDATA_APP_SECRET", "")
    from app import ai, main

    def offline(*args, **kwargs):
        pytest.fail("Unexpected request to a model or data provider")

    monkeypatch.setattr(ai, "llm", offline)
    monkeypatch.setattr(main, "llm", offline)
    monkeypatch.setattr(ai.httpx, "post", offline)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    main.Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main, "Session", sessions)
    monkeypatch.setattr(main, "WECHAT_SYNC_LOCK", Lock())

    def get_db():
        with sessions() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, main.get_db, get_db)
    with sessions.begin() as db:
        for ident, role in enumerate(("admin", "student"), 1):
            db.add(main.User(id=ident, role=role, email=role + "@example.invalid", password="disabled"))
            db.add(main.Profile(id=ident, name=role))

    # No lifespan context: the app must not seed a DB or launch a real scheduler.
    client = TestClient(main.app)
    try:
        yield SimpleNamespace(
            client=client, app=main, session=sessions,
            admin={"Authorization": "Bearer " + main.token(1)},
            student={"Authorization": "Bearer " + main.token(2)},
        )
    finally:
        client.close()
        engine.dispose()


def test_public_board_only_shows_reviewed_wechat_links(site):
    m = site.app
    with site.session.begin() as db:
        db.add_all([
            m.Source(id=1, name="竞赛社", kind="wechat", url="gh_123"),
            m.Source(id=2, name="校网", kind="website", url="https://example.invalid"),
            m.Competition(id=1, title="公开竞赛", category="其他", source_url=ARTICLE + "real?scene=1",
                          description="非公开正文", details={"evidence": "审核证据"}),
            m.Competition(id=2, title="演示", category="其他", is_demo=True, source_url=ARTICLE + "demo"),
            m.Competition(id=3, title="未发布", category="其他", status="draft", source_url=ARTICLE + "draft"),
            m.Competition(id=4, title="非公众号", category="其他", source_url="https://mp.weixin.qq.com.example.com/s/a"),
        ])
        db.flush()
        db.add_all([
            m.CompetitionSource(competition_id=1, url=ARTICLE + "real#rd"),
            m.CompetitionSource(competition_id=2, url=ARTICLE + "demo2"),
            m.CompetitionSource(competition_id=3, url=ARTICLE + "draft2"),
            m.Document(source_id=1, content="未审核正文", url=ARTICLE + "private", digest="pending"),
            m.Job(source_id=1, status="success", created_at="2026-01-01T10:00:00+00:00", detail="内部日志"),
            m.Job(source_id=1, status="failed", created_at="2026-01-02T10:00:00+00:00", detail="内部错误"),
            m.Job(source_id=2, status="success", created_at="2026-01-03T10:00:00+00:00"),
        ])
    response = site.client.get(FEED)
    assert response.status_code == 200
    board = response.json()
    assert board["synced_at"] == "2026-01-01T10:00:00+00:00"
    [item] = board["items"]
    assert item["id"] == 1 and item["status"] == "待确认"
    assert [a["url"] for a in item["articles"]] == [ARTICLE + "real"]
    assert all(text not in response.text for text in
               ("非公开正文", "审核证据", "未审核正文", "private", "内部日志", "内部错误", "gh_123"))
    assert site.client.get("/api/admin/overview").status_code == 401
    sources = site.client.get("/api/admin/overview", headers=site.admin).json()["sources"]
    assert {s["id"]: s["last_job"]["status"] for s in sources} == {1: "failed", 2: "success"}


def test_registration_window_uses_beijing_calendar_day(site, monkeypatch):
    from app import bulletin

    class Midnight(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(bulletin, "datetime", Midnight)
    assert bulletin.registration_status(None, "2026-12-31") == "已截止"
    assert bulletin.registration_status("2027-01-01", "2027-01-01") == "报名中"
    assert bulletin.registration_status("2027-01-02", None) == "未开始"
    assert bulletin.registration_status(None, None) == "待确认"


def test_source_identity_validation_toggle_and_permissions(site):
    def add(**fields):
        return site.client.post(SOURCES, headers=site.admin, json={"kind": "wechat", **fields})

    assert site.client.post(SOURCES, headers=site.student, json={}).status_code == 403
    source = add(name="  Test 学院  ", enabled=True).json()
    assert source["name"] == source["url"] == "Test 学院"
    assert add(name="test学院").status_code == 409
    assert add(name="其他名称", url="TEST学院").status_code == 409
    assert add(name="公众号甲", url=ARTICLE + "alpha?scene=123#rd").json()["url"] == ARTICLE + "alpha"
    assert add(name="公众号乙", url=ARTICLE + "alpha").status_code == 409
    assert add(name="公众号丙", url="gh_1234", enabled=True).status_code == 200
    assert add(name="公众号丁", url="gh_1234").status_code == 409
    for url in ("gh_bad_id", "https://example.com/s/alpha", "mp.weixin.qq.com/s/alpha"):
        assert add(name="无效", url=url).status_code == 422
    assert add(name="  ").status_code == 422
    assert add(name="无效", enabled="false").status_code == 422
    path = f"{SOURCES}/{source['id']}"
    assert site.client.post(path + "/run", headers=site.admin).status_code == 503
    assert site.client.post(path + "/toggle", headers=site.admin).json()["enabled"] is False
    # Historical aliases may have resolved to a previously enabled raw ID.
    with site.session.begin() as db:
        db.get(site.app.Source, source["id"]).url = "gh_1234"
    assert site.client.post(path + "/toggle", headers=site.admin).status_code == 409


def test_scheduler_rolls_back_only_broken_account_and_does_not_log_provider_error(site, monkeypatch):
    m = site.app
    with site.session.begin() as db:
        for i in range(1, 6):
            db.add(m.Source(id=i, name=str(i), url=f"gh_{i}", kind="website" if i == 4 else "wechat",
                            enabled=i != 3))
        db.flush()
        old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        db.add(m.Job(source_id=2, status="success", created_at=old))
        db.add(m.Job(source_id=5, status="failed"))
    calls = []

    def run(db, source):
        calls.append(source.id)
        db.add(m.Job(source_id=source.id, status="success"))
        if source.id == 1:
            source.name = "不应保存"
            db.flush()
            raise RuntimeError("private-provider-detail")

    monkeypatch.setattr(m, "run_source", run)
    m.sync_wechat_sources()
    assert not calls  # Provider unconfigured
    monkeypatch.setattr(m, "wechat_configured", lambda: True)
    m.sync_wechat_sources()
    m.sync_wechat_sources()
    assert sorted(calls) == [1, 2] and not m.WECHAT_SYNC_LOCK.locked()
    with site.session() as db:
        assert db.get(m.Source, 1).name == "1"
        [failure] = db.scalars(select(m.Job).where(m.Job.source_id == 1))
        assert failure.status == "failed" and "private-provider-detail" not in failure.detail
        assert len(list(db.scalars(select(m.Job).where(m.Job.source_id == 2)))) == 2


def test_explicit_merge_retains_verified_website_and_all_approved_articles(site):
    m = site.app
    school = "https://www.si.sjtu.edu.cn/content/news-detail?params=test"
    with site.session.begin() as db:
        db.add(m.Competition(id=1, title="创新大赛", category="其他", start="2026-12-01", source_url=school,
                             details={"official_verified": True}))
        for i in (1, 2, 3):
            db.add(m.Source(id=i, name=f"创新中心{i}", kind="wechat", url=f"gh_{i}"))
            db.flush()
            db.add(m.Document(id=i, source_id=i, content="创新大赛", digest=str(i), url=ARTICLE + str(i),
                              extraction={"title": "创新大赛", "article_published_at": f"2026-11-0{i}T10:30:00"}))

    def publish(i, **fields):
        return site.client.post(f"/api/admin/documents/{i}/publish", headers=site.admin, json=fields)

    assert site.client.get(FEED).json()["items"] == []
    assert publish(1, merge_id=True).status_code == 422
    assert publish(1, merge_id=1, deadline="2026-11-30").status_code == 422
    for ident in (1, 2):
        merged = publish(ident, merge_id=1).json()
        assert merged["id"] == 1 and merged["source_url"] == school
        assert merged["details"]["official_verified"]
        assert publish(ident).status_code == 409
    [item] = site.client.get(FEED).json()["items"]
    assert item["articles"] == [
        {"url": ARTICLE + str(i), "name": f"创新中心{i}", "posted": f"2026-11-0{i}"} for i in (2, 1)
    ]
    assert publish(3, start="2027-01-02", deadline="2027-01-01").status_code == 422
    assert publish(3).json()["id"] != 1  # Same title alone cannot authorize a merge.
    assert len(site.client.get(FEED).json()["items"]) == 2


def test_stale_reanalysis_cannot_overwrite_an_unrelated_announcement(site):
    m = site.app
    with site.session.begin() as db:
        db.add(m.Competition(id=1, title="已审核赛事", category="其他", source_url=ARTICLE + "original",
                             details={"raw_document_id": 2}))
        db.add(m.Document(id=1, content="更新", digest="stale", url=ARTICLE + "changed",
                          extraction={"title": "新标题", "reanalysis_target_id": 1}))
    assert site.client.post("/api/admin/documents/1/publish", headers=site.admin, json={}).status_code == 409
    [item] = site.client.get(FEED).json()["items"]
    assert item["title"] == "已审核赛事" and item["articles"][0]["url"] == ARTICLE + "original"
    assert site.client.get("/api/me/saved-competitions").status_code == 401
    assert site.client.post("/api/favorites/competition/1", headers=site.student).json()["favorite"]
    assert site.client.get("/api/me/saved-competitions", headers=site.student).json() == [1]
    assert site.client.get("/api/me/saved-competitions", headers=site.admin).json() == []
