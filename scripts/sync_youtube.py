#!/usr/bin/env python3
"""
광주선한목자교회(@선한목자교회광주) 유튜브 RSS에서 새 주일 설교를 자동 수집하고,
유튜브 설명란에 설교 구간 타임스탬프가 있으면 설교 부분만 재생되도록 sermons.json에 반영합니다.

설명란 타임스탬프 인식 예시 (유튜브 업로드 시 설명란에 한 줄만 적으면 자동 인식):
  - 설교 24:30~1:02:15
  - 설교 24:30 - 1:02:15
  - 설교시작 24:30 / 설교종료 1:02:15
  - 24:30 설교  (유튜브 챕터 형식: 다음 챕터 시간이 있으면 자동 종료 시간으로 설정)
"""
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

CHANNEL_ID = "UCgLa8nL3j1K3LDeeuuzVsNQ"
RSS_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
SERMONS_PATH = "sermons.json"
MAX_SERMONS = 20

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def parse_timestamps(description: str):
    if not description:
        return "", ""

    # 1) "설교 24:30~1:02:15" 또는 "설교 24:30 - 1:02:15"
    m = re.search(
        r"설교[^\n\d]{0,10}(\d{1,2}:\d{2}(?::\d{2})?)\s*[~\-–—]\s*(\d{1,2}:\d{2}(?::\d{2})?)",
        description,
    )
    if m:
        return m.group(1), m.group(2)

    # 2) "설교시작 24:30", "설교종료 1:02:15"
    m_start = re.search(r"설교\s*시작[^\n\d]{0,6}(\d{1,2}:\d{2}(?::\d{2})?)", description)
    m_end = re.search(r"설교\s*(?:종료|끝)[^\n\d]{0,6}(\d{1,2}:\d{2}(?::\d{2})?)", description)
    if m_start:
        return m_start.group(1), (m_end.group(1) if m_end else "")

    # 3) 유튜브 챕터 목록 ("24:30 설교" 또는 "24:30 말씀")
    chapters = re.findall(r"(?m)^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s+(.+)$", description)
    for idx, (ts, label) in enumerate(chapters):
        if any(k in label for k in ("설교", "말씀")):
            end_ts = chapters[idx + 1][0] if idx + 1 < len(chapters) else ""
            return ts, end_ts

    return "", ""


def parse_passage(description: str):
    if not description:
        return "주일 공동체 예배"
    m = re.search(r"본문\s*[:：]\s*([^\n]+)", description)
    return m.group(1).strip() if m else "주일 공동체 예배"


def parse_title_and_date(raw_title: str, published: str):
    # 예: "우리를 향한 사랑의 편지 | 선한목자교회 | 정요한목사 | 26-12-13"
    parts = [p.strip() for p in re.split(r"[|ㅣ/]", raw_title) if p.strip()]
    clean_title = parts[0] if parts else raw_title.strip()

    m_date4 = re.search(r"(20\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})", raw_title)
    m_date2 = re.search(r"(?<!\d)(\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})(?!\d)", raw_title)
    if m_date4:
        yyyy, mm, dd = m_date4.groups()
        date_str = f"{yyyy}.{int(mm):02d}.{int(dd):02d}"
    elif m_date2:
        yy, mm, dd = m_date2.groups()
        date_str = f"20{yy}.{int(mm):02d}.{int(dd):02d}"
    else:
        date_str = published[:10].replace("-", ".") if published else ""

    return clean_title, date_str


def main():
    existing = []
    if os.path.exists(SERMONS_PATH):
        with open(SERMONS_PATH, encoding="utf-8") as f:
            existing = json.load(f)

    existing_by_yt = {item.get("youtubeId"): item for item in existing if item.get("youtubeId")}

    req = urllib.request.Request(RSS_URL, headers={"User-Agent": "gschurch-sync/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_data = resp.read()

    root = ET.fromstring(xml_data)
    new_items = []

    for entry in root.findall("atom:entry", NS):
        yt_id_el = entry.find("yt:videoId", NS)
        title_el = entry.find("atom:title", NS)
        pub_el = entry.find("atom:published", NS)
        desc_el = entry.find("media:group/media:description", NS)

        if yt_id_el is None or title_el is None:
            continue

        yt_id = yt_id_el.text.strip()
        raw_title = title_el.text.strip()
        published = pub_el.text.strip() if pub_el is not None else ""
        description = desc_el.text.strip() if (desc_el is not None and desc_el.text) else ""

        # 수요기도회·새벽기도회는 제외하고 주일 설교 중심으로 수집
        if any(skip in raw_title for skip in ("수요", "새벽", "기도회", "묵상")):
            continue

        start_ts, end_ts = parse_timestamps(description)
        clean_title, date_str = parse_title_and_date(raw_title, published)
        passage = parse_passage(description)

        if yt_id in existing_by_yt:
            # 이미 등록된 영상이라도 설명란에 새로 타임스탬프가 추가되었으면 자동 업데이트
            cur = existing_by_yt[yt_id]
            if start_ts and not cur.get("startTime"):
                cur["startTime"] = start_ts
            if end_ts and not cur.get("endTime"):
                cur["endTime"] = end_ts
            continue

        new_items.append({
            "id": f"yt-{yt_id}",
            "cat": "sunday",
            "badge": "주일 예배",
            "date": date_str,
            "title": clean_title,
            "passage": passage,
            "preacher": "정요한 목사",
            "youtubeId": yt_id,
            "startTime": start_ts,
            "endTime": end_ts,
            "summary": f"{passage} 본문으로 나눈 주일 공동체 예배 말씀입니다.",
            "question": "오늘 말씀을 통해 이번 한 주간 삶에서 적용해 보고 싶은 한 가지는 무엇인가요?"
        })

    def date_sort_key(item):
        nums = re.findall(r"\d+", str(item.get("date", "")))
        if len(nums) >= 3:
            y = int(nums[0])
            if y < 100:
                y += 2000
            return f"{y:04d}{int(nums[1]):02d}{int(nums[2]):02d}"
        return "00000000"

    merged = new_items + existing
    merged.sort(key=date_sort_key, reverse=True)
    merged = merged[:MAX_SERMONS]
    with open(SERMONS_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(f"Synced OK: added {len(new_items)} new sermon(s), total {len(merged)}")


if __name__ == "__main__":
    main()
