"""Read public WeChat articles through the CimiData API."""

import os
import re
import time
from threading import Lock
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup


API_HOST = "https://api.cimidata.com"
WXID = re.compile(r"gh_[a-zA-Z0-9]+")
COMPETITION = re.compile(
    r"大赛|竞赛|比赛|赛事|赛道|挑战杯|挑战赛|选拔赛|校内赛|预选赛|邀请赛|锦标赛|精英赛|"
    r"创青春|蓝桥杯|黑客松|编程马拉松|Hackathon|RoboMaster|RoboCup|ICPC|CCPC", re.I
)
RESULTS = re.compile(
    r"获奖|捷报|喜报|圆满|回顾|风采|结果|名单|公示|赛况|复盘|斩获|夺冠|荣获|总成绩|落幕|闭幕|"
    r"报名(?:工作)?(?:已?结束|已截止|截止了)|参赛(?:人数|规模)|成功举办|顺利举行"
)
REGISTRATION = re.compile(r"报名通知|报名(?:启动|开启|延期|延长|通道|倒计时)|(?:开放|启动|开始|欢迎|立即)报名|征集(?:通知|作品)|参赛邀请")
SIDE_EVENT = re.compile(
    r"宣讲会|培训(?:会|班|营|讲座)|分享会|说明会|动员会|招募(?:志愿者|评委|观众)|(?:志愿者|评委|观众)(?:招募|报名)"
)
INCOMPLETE_DATE = re.compile(r"(?:报名|申报|决赛|比赛)[^\n。]{0,20}(?:年\s*月|月\s*日|[：:]\s*[-.]{2,})")
DATED_NOTICE = re.compile(r"(?:报名|申报|决赛|比赛)[^\n。]{0,20}20\d{2}\s*[年./-]\s*\d{1,2}\s*[月./-]\s*\d{1,2}")
TOKEN_LOCK = Lock()
_cached_token = None


class CimiDataError(ValueError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def configured():
    return all(os.getenv(key, "").strip() for key in ("CIMIDATA_APP_ID", "CIMIDATA_APP_SECRET"))


def article_url(value):
    """Keep the article identifier and discard tracking parameters for deduplication."""
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.netloc.lower() != "mp.weixin.qq.com":
        return None
    if re.fullmatch(r"/s/[a-zA-Z0-9_-]+/?", parts.path):
        return urlunsplit(("https", parts.netloc.lower(), parts.path.rstrip("/"), "", ""))
    if parts.path != "/s":
        return None
    params = dict(parse_qsl(parts.query.replace("&amp;", "&")))
    keys = ("__biz", "mid", "idx", "sn")
    if not all(params.get(key) for key in keys):
        return None
    return urlunsplit(("https", parts.netloc.lower(), "/s", urlencode([(key, params[key]) for key in keys]), ""))


def competition_post(title, summary):
    # A lecture or volunteer call can mention both the competition and “报名”.
    if SIDE_EVENT.search(title):
        return False
    if RESULTS.search(title) and not REGISTRATION.search(title):
        return False
    return bool(COMPETITION.search(title) or COMPETITION.search(summary)
                or ("杯" in title and REGISTRATION.search(title)))


def normalize_nickname(value):
    return "".join(value.split()).casefold()


class WeChatAdapter:
    def __init__(self):
        self.converted_links = {}

    def _post(self, path, body, token=None):
        try:
            response = httpx.post(
                API_HOST + path, json=body,
                params={"access_token": token} if token else None,
                timeout=25, follow_redirects=False,
            )
        except httpx.RequestError:
            raise CimiDataError("次幂数据暂时无法访问") from None
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            if not response.is_success:
                raise CimiDataError(f"次幂数据请求失败（HTTP {response.status_code}）")
            raise CimiDataError("次幂数据返回格式异常")
        code = str(payload.get("code", ""))
        if not response.is_success or code != "200":
            messages = {
                "1002": "次幂数据无法处理请求参数，请核对公众号或原文链接",
                "1004": "次幂数据未找到数据，请核对公众号或原文链接后重试",
                "2042": "次幂数据 AppID 已失效，请检查服务配置",
                "5022": "次幂数据无法读取文章正文，文章可能已删除或没有文字内容",
                "6020": "次幂数据账户余额不足",
            }
            if code != "200" and code.isascii() and code.isdigit():
                detail = f"（错误码 {code}）"
            elif not response.is_success:
                detail = f"（HTTP {response.status_code}）"
            else:
                detail = ""
            raise CimiDataError(messages.get(code, "次幂数据请求失败" + detail), code)
        return payload.get("data")

    def _token(self, expired=None):
        global _cached_token
        if not configured():
            raise CimiDataError("请在后端配置 CIMIDATA_APP_ID 和 CIMIDATA_APP_SECRET")
        with TOKEN_LOCK:
            if _cached_token:
                token, expires_at = _cached_token
                if token != expired and time.monotonic() < expires_at:
                    return token
            data = self._post("/api/v2/token", {
                "app_id": os.environ["CIMIDATA_APP_ID"].strip(),
                "app_secret": os.environ["CIMIDATA_APP_SECRET"].strip(),
            })
            token = data.get("access_token") if isinstance(data, dict) else None
            if not isinstance(token, str) or not token:
                raise CimiDataError("次幂数据未返回访问令牌")
            _cached_token = (token, time.monotonic() + 6 * 24 * 60 * 60)
            return token

    def _request(self, path, body):
        token = self._token()
        try:
            return self._post(path, body, token)
        except CimiDataError as exc:
            if exc.code not in ("2040", "2041"):
                raise
        return self._post(path, body, self._token(expired=token))

    def account_id(self, reference):
        if WXID.fullmatch(reference):
            return reference
        if article_url(reference):
            data = self._request("/api/v2/articles/info", {"url": reference.strip().replace("&amp;", "&")})
            account = data.get("account") if isinstance(data, dict) else None
        else:
            if "://" in reference:
                raise CimiDataError("请填写公众号原始 ID、公众号名称或微信文章原文链接")
            account = self._request("/api/v2/accounts/detail", {"nickname": reference})
            nickname = account.get("nickname") if isinstance(account, dict) else None
            if not isinstance(nickname, str) or normalize_nickname(nickname) != normalize_nickname(reference):
                raise CimiDataError("返回的公众号名称不匹配，请填写原始 ID 或该号的文章链接")
        wxid = account.get("wxid") if isinstance(account, dict) else None
        if not isinstance(wxid, str) or not WXID.fullmatch(wxid):
            raise CimiDataError("次幂数据未返回公众号原始 ID")
        return wxid

    def posts(self, wxid):
        data = self._request("/api/v2/articles/history", {"wxid": wxid})
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise CimiDataError("次幂数据未返回文章列表")
        return items

    def fetch(self, url):
        canonical = article_url(url)
        if not canonical:
            raise CimiDataError("请提供有效的微信文章原文链接")
        url = url.strip().replace("&amp;", "&")
        try:
            data = self._request("/api/v3/articles/detail", {"url": url, "need_text": True})
        except CimiDataError as exc:
            if exc.code != "1002" or urlsplit(canonical).path != "/s":
                raise
            converted = self._request("/api/v2/articles/long2short", {"url": url})
            short_url = article_url(converted.get("url")) if isinstance(converted, dict) else None
            if not short_url or not urlsplit(short_url).path.startswith("/s/"):
                raise CimiDataError("次幂数据未返回有效的微信文章短链接")
            self.converted_links[canonical] = short_url
            data = self._request("/api/v3/articles/detail", {"url": short_url, "need_text": True})
        if not isinstance(data, dict):
            raise CimiDataError("次幂数据未返回文章正文")
        html = data.get("html")
        plain = data.get("plain_text")
        plain = plain.strip()[:40000] if isinstance(plain, str) else ""
        if isinstance(html, str) and html.strip():
            soup = BeautifulSoup(html[:2_000_000], "html.parser")
            for element in soup(["script", "style"]):
                element.decompose()
            for element in soup(["br", "div", "section", "p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]):
                element.insert_after("\n")
            # Preserve adjacent inline spans while keeping date labels on their own lines.
            body = "\n".join(line.strip() for line in soup.get_text().splitlines() if line.strip())
            # Do not splice digits into an incomplete quote. Use one intact variant.
            if INCOMPLETE_DATE.search(body) and not DATED_NOTICE.search(body) and DATED_NOTICE.search(plain):
                return plain
            if body:
                return body[:40000]
        return plain
