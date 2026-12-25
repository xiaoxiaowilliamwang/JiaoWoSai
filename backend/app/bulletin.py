"""Public projection of reviewed notices. Never expose raw documents or job details."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta

from sqlalchemy import func, select

from .db import Competition, CompetitionSource, Document, Job, Source
from .wechat import article_url


def registration_status(start, deadline):
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    if start and start > today:
        return "未开始"
    if not deadline:
        return "待确认"
    return "已截止" if deadline < today else "报名中"


def wechat_bulletin(db):
    published = (Competition.status == "published", Competition.is_demo.is_(False))
    # Only approved source links are eligible. Re-extraction may have put the
    # document itself back into review, without changing the published record.
    by_competition = defaultdict(dict)
    secondary = select(CompetitionSource.competition_id, CompetitionSource.url).join(
        Competition, Competition.id == CompetitionSource.competition_id
    ).where(*published).order_by(CompetitionSource.id.desc())
    for ident, raw in db.execute(secondary):
        url = article_url(raw)
        if url:
            by_competition[ident][url] = None

    # Keep the official website as the primary link on a merged record, but
    # surface its original WeChat article(s) on the bulletin.
    metadata = {}
    articles = select(
        Document.url, Source.name, Document.extraction["article_published_at"].as_string()
    ).join(Source).where(Source.kind == "wechat").order_by(Document.id)
    for raw, name, posted in db.execute(articles):
        url = article_url(raw)
        if url:
            metadata[url] = (name, (posted or "")[:10] or None)

    rows = select(
        Competition.id, Competition.title, Competition.category, Competition.source_url,
        Competition.start, Competition.deadline, Competition.verified_at
    ).where(*published).order_by(Competition.id.desc())
    items = []
    for ident, title, category, primary, start, deadline, verified_at in db.execute(rows):
        urls = by_competition[ident]
        if url := article_url(primary):
            urls[url] = None
        if not urls:
            continue
        links = []
        for url in urls:
            name, posted = metadata.get(url, ("微信公众号", None))
            links.append({"name": name, "url": url, "posted": posted})
        links.sort(key=lambda a: a["posted"] or "", reverse=True)
        items.append({
            "id": ident, "title": title, "category": category, "articles": links,
            "start": start, "deadline": deadline, "verified_at": verified_at,
            "status": registration_status(start, deadline),
        })
    synced = db.scalar(select(func.max(Job.created_at)).join(Source).where(
        Source.kind == "wechat", Job.status == "success"))
    return {"items": items, "synced_at": synced}


def sources_with_last_job(db):
    last = select(func.max(Job.id)).group_by(Job.source_id)
    jobs = {j.source_id: j for j in db.scalars(select(Job).where(Job.id.in_(last)))}
    for source in db.scalars(select(Source).order_by(Source.id)):
        j = jobs.get(source.id)
        yield {
            "id": source.id, "kind": source.kind, "enabled": source.enabled,
            "name": source.name, "url": source.url,
            "last_job": {"detail": j.detail, "status": j.status, "created_at": j.created_at} if j else None,
        }
