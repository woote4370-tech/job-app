"""잡알리오 공공기관 채용공고 중 보건의료정보관리사·원무 관련 공고를 data.json으로 저장"""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://apis.data.go.kr/1051000/recruitment/list"
KEYWORDS = ["보건의료정보", "의무기록", "원무"]   # 찾고 싶은 단어는 여기에 추가
HOSPITAL = ["병원", "의료원", "암센터"]           # 병원 공고는 직종이 안 보여도 '확인 필요'로 표시
KST = timezone(timedelta(hours=9))


def fetch_page(key, page):
    q = urllib.parse.urlencode({"serviceKey": key, "resultType": "json",
                                "ongoingYn": "Y", "numOfRows": 100, "pageNo": page})
    with urllib.request.urlopen(f"{API}?{q}", timeout=60) as r:
        body = json.load(r)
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


def main(fetch=fetch_page):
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
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
                   "scanned": len(rows), "jobs": jobs}, f, ensure_ascii=False)
    print(f"전체 {len(rows)}건 중 {len(jobs)}건 저장")


if __name__ == "__main__":
    main()
