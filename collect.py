"""잡알리오 공공기관 채용공고 중 보건의료정보관리사·원무 관련 공고를 data.json으로 저장"""
import http.client, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://apis.data.go.kr/1051000/recruitment/list"
KEYWORDS = ["보건의료정보", "의무기록", "원무"]   # 찾고 싶은 단어는 여기에 추가
HOSPITAL = ["병원", "의료원", "암센터"]           # 병원 공고는 직종이 안 보여도 '확인 필요'로 표시
KST = timezone(timedelta(hours=9))


def get_json(url, tries=5):
    """연결이 끊기면 잠시 기다렸다가 다시 시도"""
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except (OSError, http.client.HTTPException, ValueError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise   # 인증키 오류 등은 다시 해도 같음
            if n == tries:
                raise
            print(f"연결 실패({n}/{tries}), 다시 시도합니다", file=sys.stderr)
            time.sleep(10 * n)


def fetch_page(key, page):
    q = urllib.parse.urlencode({"serviceKey": key, "resultType": "json",
                                "ongoingYn": "Y", "numOfRows": 100, "pageNo": page})
    body = get_json(f"{API}?{q}")
    if str(body.get("resultCode")) not in ("200", "00", "0"):
        raise RuntimeError(f"API 오류: {body.get('resultCode')} {body.get('resultMsg')}")
    return body.get("result") or [], int(body.get("totalCount") or 0)


def ymd(v):
    s = str(v or "").replace("-", "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else ""


def convert(x):
    """관련 없는 공고면 None"""
    title, org = x.get("recrutPbancTtl") or "", x.get("instNm") or ""
    text = " ".join(str(x.get(k) or "") for k in
                    ("recrutPbancTtl", "aplyQlfcCn", "prefCn", "prefCondCn", "scrnprcdrMthdExpln"))
    hits = [k for k in KEYWORDS if k in text]
    if not hits and not any(h in org for h in HOSPITAL):
        return None
    url = x.get("srcUrl") or ""
    return {"org": org, "title": title, "match": hits,
            "region": x.get("workRgnNmLst") or "", "type": x.get("hireTypeNmLst") or "",
            "career": x.get("recrutSeNm") or "",
            "start": ymd(x.get("pbancBgngYmd")), "end": ymd(x.get("pbancEndYmd")),
            "url": url if url.startswith("http") else "https://job.alio.go.kr"}


SARAMIN = "https://oapi.saramin.co.kr/job-search"
# 이름에 '병원·의료원'이 있어도 종합병원이 아닐 가능성이 큰 곳은 제외
EXCLUDE = ["요양", "한방", "한의", "치과", "동물", "의원"]


def fetch_saramin(key, word, start):
    q = urllib.parse.urlencode({"access-key": key, "keywords": word, "count": 110, "start": start})
    body = get_json(f"{SARAMIN}?{q}")
    if "jobs" not in body:
        raise RuntimeError(f"사람인 API 오류: {body.get('code')} {body.get('message')}")
    return body["jobs"].get("job") or [], int(body["jobs"].get("total") or 0)


def name(d, *path):
    for k in path:
        d = (d or {}).get(k)
    return d or ""


def saramin_jobs(key, fetch=fetch_saramin):
    found = {}
    for word in KEYWORDS:
        for start in range(10):   # 단어당 최대 1,100건
            items, total = fetch(key, word, start)
            for x in items:
                org = name(x, "company", "detail", "name")
                if not any(h in org for h in HOSPITAL) or any(e in org for e in EXCLUDE):
                    continue
                ts = x.get("expiration-timestamp")
                job = found.setdefault(x.get("id"), {
                    "org": org, "title": name(x, "position", "title"), "match": [],
                    "region": name(x, "position", "location", "name").replace("&gt;", ">"),
                    "type": name(x, "position", "job-type", "name"),
                    "career": name(x, "position", "experience-level", "name"),
                    "start": "",
                    "end": datetime.fromtimestamp(int(ts), KST).strftime("%Y-%m-%d") if ts else "",
                    "url": x.get("url") or "https://www.saramin.co.kr", "source": "사람인"})
                job["match"].append(word)
            if not items or (start + 1) * 110 >= total:
                break
    return list(found.values())


def main(fetch=fetch_page, sfetch=fetch_saramin):
    key = urllib.parse.unquote(os.environ.get("API_KEY", "").strip())
    if not key:
        sys.exit("API_KEY가 없습니다. GitHub Secrets에 등록하세요.")
    rows, page = [], 1
    while True:
        items, total = fetch(key, page)
        rows += items
        if not items or len(rows) >= total:
            break
        page += 1
    if rows and not any(r.get("recrutPbancTtl") and r.get("instNm") for r in rows):
        sys.exit("응답 항목 이름이 예상과 다릅니다. 첫 항목의 이름들: " + ", ".join(rows[0]))
    jobs = [j for j in map(convert, rows) if j]
    skey, warn = os.environ.get("SARAMIN_KEY", "").strip(), ""
    if skey:
        try:
            jobs += saramin_jobs(skey, sfetch)
        except Exception as e:   # 사람인이 실패해도 공공기관 공고는 저장
            warn = "사람인 수집 실패"
            print(warn, str(e).replace(skey, "***"), file=sys.stderr)
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
                   "scanned": len(rows), "warn": warn, "jobs": jobs}, f, ensure_ascii=False)
    print(f"전체 {len(rows)}건 중 {len(jobs)}건 저장")


if __name__ == "__main__":
    main()
