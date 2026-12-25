import os, tempfile
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Keep automated tests isolated from the running demo database.
_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"]="sqlite:///"+str(Path(_tmp.name)/"test.db")
os.environ["DEMO_MODE"]="true"
os.environ["AI_API_KEY"]=""
os.environ["EMBEDDING_API_KEY"]=""

from fastapi.testclient import TestClient
from app.main import app
from app.ai import extract
import pytest
import httpx

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:yield c

def login(c,email="demo@jiaowosai.local"):
    r=c.post("/api/login",json={"email":email,"password":"Demo123456!"})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["token"]}

def call(c,method,path,h,**kw):
    r=c.request(method,"/api"+path,headers=h,**kw)
    assert r.status_code<300,r.text
    return r.json()

def test_auth_profile_and_search(client):
    assert client.get("/api/competitions").status_code==401
    r=client.post("/api/register",json={"email":"new@example.com","password":"Strong123!","name":"测试新人"})
    assert r.status_code==200,r.text
    h={"Authorization":"Bearer "+r.json()["token"]}
    profile=call(client,"GET","/me",h)["profile"]
    profile.update(skills=["Python"],interests=["人工智能"],major="计算机",public=False)
    assert call(client,"PUT","/profile",h,json=profile)["skills"]==["Python"]
    data=call(client,"GET","/competitions?category=Hackathon",h)
    assert len(data)>0 and all(x["category"]=="Hackathon" for x in data)
    assert client.get("/api/admin/overview",headers=h).status_code==403
    other=login(client)
    assert not any(p["name"]=="测试新人" for p in call(client,"GET","/people",other))

def test_recommendation_calendar_and_assistant(client):
    h=login(client)
    rows=call(client,"GET","/competitions",h)
    c=next(x for x in rows if x["category"]=="Hackathon")
    assert c["is_demo"] and c["score"]>0
    assert call(client,"POST",f"/favorites/competition/{c['id']}",h)["favorite"]
    assert any(x["id"]==c["id"] for x in call(client,"GET","/competitions?favorite=true",h))
    r=client.get("/api/calendar.ics",headers=h)
    assert r.status_code==200 and "BEGIN:VCALENDAR" in r.text and "VEVENT" in r.text
    response=call(client,"POST","/assistant",h,json={"message":"最近有哪些适合我的 AI 比赛？"})
    assert response["mode"]=="local_rules" and all(x["id"] in {c["id"] for c in rows} for x in response["results"])

def test_ai_search_and_listing_filters(client):
    h=login(client)
    rows=call(client,"GET","/competitions",h,params={"categories":"数学建模,机器人"})
    assert {x["category"] for x in rows}=={"数学建模","机器人"}
    result=call(client,"GET","/competitions/ai-search",h,params={"q":"帮我找3人组队、报名未截止的数学建模比赛"})
    assert result["mode"]=="local_rules" and result["items"]
    assert all(x["category"]=="数学建模" and x["min_size"]<=3<=x["max_size"] and x["registration_status"]=="报名中" for x in result["items"])
    chinese=call(client,"GET","/competitions/ai-search",h,params={"q":"三人组队的数模比赛"})
    assert chinese["items"] and all(x["min_size"]<=3<=x["max_size"] for x in chinese["items"])
    ai=call(client,"GET","/competitions/ai-search",h,params={"q":"AI比赛","categories":"医疗健康"})
    assert ai["items"] and all(x["category"]=="医疗健康" for x in ai["items"])
    empty=call(client,"GET","/competitions/ai-search",h,params={"q":"无关的虚构火星饲养比赛"})
    assert empty["items"]==[]
    teams=call(client,"GET","/teams",h,params={"category":"Hackathon","role":"前端开发","skill":"React"})
    assert len(teams)>=1 and all(t["category"]=="Hackathon" and "前端开发" in t["roles"] and "React" in t["skills"] for t in teams)
    assert all(t["competition_id"]==teams[0]["competition_id"] for t in call(client,"GET","/teams",h,params={"competition_id":teams[0]["competition_id"]}))
    people=call(client,"GET","/people",h,params={"skill":"React","role":"前端开发"})
    assert people and all("React" in p["skills"] and "前端开发" in p["roles"] for p in people)

def test_team_concurrent_accepts_and_permissions(client):
    leader=login(client);a=login(client,"chen@jiaowosai.local");b=login(client,"zhou@jiaowosai.local")
    cid=next(x["id"] for x in call(client,"GET","/competitions?category=Hackathon",leader))
    t=call(client,"POST","/teams",leader,json={"competition_id":cid,"name":"并发测试队","description":"测试","roles":["前端"],"skills":["React"],"capacity":2})
    tid=t["id"]
    a_id=call(client,"POST",f"/teams/{tid}/apply",a,json={"message":"A"})["id"]
    b_id=call(client,"POST",f"/teams/{tid}/apply",b,json={"message":"B"})["id"]
    assert client.post(f"/api/applications/{a_id}/accept",headers=a).status_code==403
    assert client.post(f"/api/teams/{tid}/close",headers=a).status_code==403
    with ThreadPoolExecutor(2) as pool:
        result=list(pool.map(lambda i:client.post(f"/api/applications/{i}/accept",headers=leader).status_code,[a_id,b_id]))
    assert sorted(result)==[200,409],result
    t=call(client,"GET",f"/teams/{tid}",leader)
    assert t["member_count"]==2 and t["status"]=="full"
    assert client.get(f"/api/teams/{tid}/matches",headers=b).status_code==403
    assert "candidates" in call(client,"GET",f"/teams/{tid}/matches",leader)

def test_invitation_and_messages(client):
    h=login(client);candidate=login(client,"li@jiaowosai.local");other=login(client,"wang@jiaowosai.local")
    uid=call(client,"GET","/me",candidate)["id"]
    cid=next(x["id"] for x in call(client,"GET","/competitions?category=Hackathon",h))
    t=call(client,"POST","/teams",h,json={"competition_id":cid,"name":"邀请测试队","description":"测试","capacity":3,"skills":["React"]})
    invitation=call(client,"POST",f"/teams/{t['id']}/invite",h,json={"user_id":uid,"message":"诚邀"})
    assert call(client,"POST",f"/applications/{invitation['id']}/accept",candidate)["status"]=="accepted"
    call(client,"POST",f"/messages/{uid}",h,json={"message":"私密测试消息"})
    assert any(x["body"]=="私密测试消息" for x in call(client,"GET","/messages",candidate))
    assert not any(x["body"]=="私密测试消息" for x in call(client,"GET","/messages",other))

def test_ingestion_review_dedup_and_evidence(client):
    h=login(client);admin=login(client,"admin@jiaowosai.local")
    future=(date.today()+timedelta(days=15)).isoformat()
    text=f"测试校园创新竞赛\n报名截止：{future}\n欢迎组队参与。"
    r=call(client,"POST","/import",h,json={"content":text})
    assert r["extraction"]["deadline"]==future and r["status"]=="review"
    assert call(client,"POST","/import",h,json={"content":text})["duplicate"]
    assert not any(c["title"]=="测试校园创新竞赛" for c in call(client,"GET","/competitions",h))
    assert client.post(f"/api/admin/documents/{r['id']}/publish",headers=h,json={}).status_code==403
    c=call(client,"POST",f"/admin/documents/{r['id']}/publish",admin,json={"title":"测试校园创新竞赛","category":"创新创业"})
    assert c["deadline"]==future and not c["is_demo"]
    assert any(x["id"]==c["id"] for x in call(client,"GET","/competitions",h))
    no_date=extract("校园创客竞赛\n请等待后续通知")
    assert no_date["deadline"] is None
    assert no_date["min_size"] is None

def test_pdf_and_source_constraints(client):
    h=login(client)
    assert client.post("/api/import",headers=h,json={"url":"https://example.invalid/"}).status_code==400
    r=client.post("/api/import/file",headers=h,files={"file":("notice.txt","导入文本竞赛\n报名日期待确认".encode(),"text/plain")})
    assert r.status_code==200,r.text
    assert r.json()["extraction"]["deadline"] is None

def test_contact_consent_follow_and_account_delete(client):
    h=login(client);b=login(client,"wang@jiaowosai.local")
    p=call(client,"GET","/me",b)["profile"]
    p["extra"]["contact"]="private-test-contact"
    call(client,"PUT","/profile",b,json=p)
    assert all("contact" not in x["extra"] for x in call(client,"GET","/people",h))
    uid=call(client,"GET","/me",h)["id"];bid=call(client,"GET","/me",b)["id"]
    assert call(client,"POST",f"/contact/{bid}",h)["contact"]==""
    call(client,"POST",f"/contact/{uid}",b)
    assert call(client,"GET",f"/contact/{bid}",h)["contact"]=="private-test-contact"
    call(client,"POST",f"/blocks/{bid}",h)
    assert call(client,"GET",f"/contact/{bid}",h)["contact"]==""
    r=client.post("/api/register",json={"email":"delete@example.com","password":"Strong123!","name":"删除测试"})
    assert r.status_code==200
    dh={"Authorization":"Bearer "+r.json()["token"]}
    assert call(client,"POST","/follows",dh,json={"kind":"category","target":"人工智能"})["followed"]
    assert call(client,"DELETE","/me",dh,json={"email":"delete@example.com","password":"Strong123!"})["ok"]
    assert client.get("/api/me",headers=dh).status_code==401


def test_wechat_sources_sync_review_publish_and_deduplicate(client, monkeypatch):
    from collections import defaultdict, deque
    from app import wechat
    from app import main

    monkeypatch.setattr(main, "hits", defaultdict(deque))
    admin = login(client, "admin@jiaowosai.local")
    student = login(client)
    overview = call(client, "GET", "/admin/overview", admin)
    sources = {s["name"]: s["id"] for s in overview["sources"] if s["kind"] == "wechat"}
    assert sources.keys() == {"上海交通大学学生创新中心", "SJTU双创"}
    monkeypatch.setenv("CIMIDATA_APP_ID", "test-app")
    monkeypatch.setenv("CIMIDATA_APP_SECRET", "test-secret")
    monkeypatch.setattr(wechat, "_cached_token", None)
    requests = []
    title = "赛事报名｜百校造百岛测试赛"
    deadline = (date.today() + timedelta(days=15)).isoformat()
    original_url = "https://mp.weixin.qq.com/s/WeChatTestArticle"
    provider_url = original_url + "?scene=126#rd"

    def cimi_post(url, *, json, params, **kwargs):
        path = httpx.URL(url).path
        requests.append((path, json))
        if path == "/api/v2/token":
            assert json == {"app_id": "test-app", "app_secret": "test-secret"}
            assert params is None
            data = {"access_token": "test-token"}
        else:
            assert params == {"access_token": "test-token"}
            if path == "/api/v2/articles/history":
                assert json["wxid"] in ("gh_c016a610c84d", "gh_e469ba665ec6")
                data = {"items": [
                    {"title": title, "content_url": provider_url, "published_at": "2026-12-06T18:00:00"},
                    {"title": "大学生创新大赛获奖名单", "content_url": "https://mp.weixin.qq.com/s/Results"},
                    {"title": "赛车队斩获方程式汽车大赛总成绩季军", "content_url": "https://mp.weixin.qq.com/s/RaceResults"},
                    {"title": "校园分享会", "content_url": "https://mp.weixin.qq.com/s/Workshop"},
                ]}
            else:
                assert path == "/api/v3/articles/detail"
                assert json == {"url": provider_url, "need_text": True}
                data = {"html": f"<section>扫码立即报名本场比赛</section><p>报名截止：{deadline}</p>",
                        "plain_text": "扫码立即报名本场比赛\n报名截止：--"}
        return httpx.Response(200, json={"code": 200, "data": data}, request=httpx.Request("POST", url))

    monkeypatch.setattr(wechat.httpx, "post", cimi_post)
    assert client.post("/api/import", headers=student, json={"url": original_url}).status_code == 403
    main.sync_wechat_sources()
    count = len(requests)
    main.sync_wechat_sources()
    assert len(requests) == count
    overview = call(client, "GET", "/admin/overview", admin)
    assert [s["url"] for s in overview["sources"] if s["name"] == "SJTU双创"] == ["gh_c016a610c84d"]
    jobs = [j for j in overview["jobs"] if j["source_id"] in sources.values()]
    assert len(jobs) == 2 and all(j["status"] == "success" for j in jobs)
    docs = [d for d in overview["documents"] if d["url"] == original_url]
    assert len(docs) == 1 and docs[0]["status"] == "review"
    assert docs[0]["extraction"]["deadline"] == deadline
    assert docs[0]["extraction"]["article_published_at"] == "2026-12-06T18:00:00"
    assert not any(c["title"] == title for c in call(client, "GET", "/competitions", student))
    result = call(client, "POST", f"/admin/documents/{docs[0]['id']}/publish", admin, json={})
    result = call(client, "GET", f"/competitions/{result['id']}", student)
    assert result["source_url"] == original_url and not result["is_demo"] and not result["source_verified"]
    job = call(client, "POST", f"/admin/sources/{sources['SJTU双创']}/run", admin)
    assert job["status"] == "success" and "1 条重复" in job["detail"]
    paths = [path for path, _ in requests]
    assert paths.count("/api/v3/articles/detail") == 1


def test_wechat_formatted_registration_period_and_final_date():
    text = "报名与审核 | 首期2026.11.17—12.08\n开发与提交 | 具体时间以赛事通知为准\n决赛与颁奖 | 首期2027.01.28"
    values = extract(text)
    assert (values["start"], values["deadline"], values["event_date"]) == ("2026-11-17", "2026-12-08", "2027-01-28")
    assert values["evidence"]["deadline"] == text.splitlines()[0]
    assert values["evidence"]["event_date"] == text.splitlines()[-1]
    assert extract("报名时间：2026.12.17—01.08")["deadline"] is None


def test_reextract_incomplete_wechat_article_keeps_published_dates_until_review(client, monkeypatch):
    from collections import defaultdict, deque
    monkeypatch.setattr("app.main.hits", defaultdict(deque))
    student = login(client)
    operator = login(client, "admin@jiaowosai.local")
    incomplete = "测试创业大赛\n参赛报名（年月—月日）\n人工智能是其中一个赛道。"
    source = "https://mp.weixin.qq.com/s?__biz=test&mid=123&idx=1&sn=abc"
    imported = call(client, "POST", "/import", operator, json={"content": incomplete, "url": source})
    assert imported["extraction"]["warnings"]
    assert imported["extraction"]["deadline"] is None
    assert imported["extraction"]["category"] == "创新创业"
    competition = call(client, "POST", f"/admin/documents/{imported['id']}/publish", operator, json=imported["extraction"])
    assert competition["organizer"] == "待确认"
    route = f"/admin/documents/{imported['id']}/reextract"
    assert client.post("/api" + route, headers=student, json={}).status_code == 403
    from app import wechat

    monkeypatch.setenv("CIMIDATA_APP_ID", "test-app")
    monkeypatch.setenv("CIMIDATA_APP_SECRET", "test-secret")
    monkeypatch.setattr(wechat, "_cached_token", None)
    short_url = "https://mp.weixin.qq.com/s/test-missing-dates"
    requests = []

    def cimi_post(url, *, json, params, **kwargs):
        path = httpx.URL(url).path
        request = httpx.Request("POST", url)
        requests.append(path)
        if path == "/api/v2/token":
            return httpx.Response(200, json={"code": 200, "data": {"access_token": "test-token"}}, request=request)
        assert params == {"access_token": "test-token"}
        if path == "/api/v2/articles/long2short":
            assert json == {"url": source}
            return httpx.Response(200, json={"code": 200, "data": {"url": short_url}}, request=request)
        assert path == "/api/v3/articles/detail"
        if json == {"url": source, "need_text": True}:
            return httpx.Response(400, json={"code": 1002, "msg": "请先将长链转换为短链"}, request=request)
        assert json == {"url": short_url, "need_text": True}
        html = "<p>参赛报名（2026 年 9 月－12 月 31 日）</p><p>现场决赛（2027 年 5 月上旬）</p>"
        return httpx.Response(200, json={"code": 200, "data": {"html": html}}, request=request)

    monkeypatch.setattr(wechat.httpx, "post", cimi_post)
    review = call(client, "POST", route, operator, json={"refresh_wechat": True})
    assert requests == ["/api/v2/token", "/api/v3/articles/detail", "/api/v2/articles/long2short", "/api/v3/articles/detail"]
    assert review["url"] == source
    assert review["status"] == "review"
    assert review["extraction"]["deadline"] == "2026-12-31"
    assert review["extraction"]["start"] is None
    assert review["extraction"]["event_date"] is None
    assert review["extraction"]["evidence"]["deadline"] in review["content"]
    assert call(client, "GET", f"/competitions/{competition['id']}", student)["deadline"] is None
    updated = call(client, "POST", f"/admin/documents/{imported['id']}/publish", operator, json=review["extraction"])
    assert updated["id"] == competition["id"] and updated["deadline"] == "2026-12-31"


def test_empty_deepseek_json_falls_back_to_date_evidence(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setattr("app.ai.llm", lambda *args, **kwargs: "  ")
    parsed = extract("校园创业大赛\n报名截止时间为2026年12月31日")
    assert parsed["deadline"] == "2026-12-31"
    assert parsed["mode"] == "local_rules" and parsed["warnings"]

    text = "校园创业大赛\n文章发布于2026年12月1日\n报名时间待定"
    monkeypatch.setattr("app.ai.llm", lambda *args, **kwargs: '{"deadline":"2026-12-01","evidence":{"deadline":"文章发布于2026年12月1日"}}')
    assert extract(text)["deadline"] is None
