#!/usr/bin/env python3
"""Generate unified dark/light GitHub stats & streak SVGs from GitHub GraphQL API.

Runs in the same GitHub Actions job as Platane/snk so the snake animation,
overview stats, language breakdown, and streak card are 100% synchronized.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "aisaniya")
EXTRA_ORGS = [o.strip() for o in os.environ.get("EXTRA_ORGS", "Wmimo").split(",") if o.strip()]
EXTRA_REPOS = [r.strip() for r in os.environ.get("EXTRA_REPOS", "KaringX/karing,KaringX/clashmi").split(",") if r.strip()]
OUT_DIR = Path(os.environ.get("OUT_DIR", "dist"))
TZ_CN = dt.timezone(dt.timedelta(hours=8))

LANG_COLORS_FALLBACK = {
    "Rust": "#dea584",
    "Dart": "#00B4AB",
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "CSS": "#663399",
    "HTML": "#e34c26",
    "Python": "#3572A5",
    "Shell": "#89e051",
    "C++": "#f34b7d",
    "C": "#555555",
    "Go": "#00ADD8",
}


def graphql(query: str, variables: dict, token: str) -> dict:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "aisaniya-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def rest_get(url: str, token: str | None = None) -> dict | list:
    headers = {"User-Agent": "aisaniya-profile-stats"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compute_streaks(days: list[tuple[str, int]], today_str: str) -> dict:
    """Compute total contributions, current streak, and longest streak from sorted (YYYY-MM-DD, count) pairs."""
    if not days:
        return {
            "total": 0,
            "current": 0,
            "current_start": "",
            "current_end": "",
            "longest": 0,
            "longest_start": "",
            "longest_end": "",
        }

    # Deduplicate by date (keep max count if overlapping year boundaries)
    by_date: dict[str, int] = {}
    for d, c in days:
        if d <= today_str:
            by_date[d] = max(by_date.get(d, 0), int(c))

    sorted_dates = sorted(by_date.keys())
    total = sum(by_date.values())

    longest = 0
    longest_start = ""
    longest_end = ""
    cur = 0
    cur_start = ""
    prev_date: dt.date | None = None

    for d_str in sorted_dates:
        count = by_date[d_str]
        d_obj = dt.date.fromisoformat(d_str)
        if count > 0:
            if cur == 0 or (prev_date is not None and (d_obj - prev_date).days != 1):
                cur = 1
                cur_start = d_str
            else:
                cur += 1
            if cur >= longest:
                longest = cur
                longest_start = cur_start
                longest_end = d_str
        else:
            cur = 0
            cur_start = ""
        prev_date = d_obj

    # Current streak: active if today > 0, or if today == 0 and yesterday > 0
    today_date = dt.date.fromisoformat(today_str)
    yesterday_str = (today_date - dt.timedelta(days=1)).isoformat()

    anchor: dt.date | None = None
    if by_date.get(today_str, 0) > 0:
        anchor = today_date
    elif by_date.get(yesterday_str, 0) > 0:
        anchor = today_date - dt.timedelta(days=1)

    current = 0
    current_start = ""
    current_end = ""
    if anchor is not None:
        current_end = anchor.isoformat()
        cursor = anchor
        while by_date.get(cursor.isoformat(), 0) > 0:
            current += 1
            current_start = cursor.isoformat()
            cursor -= dt.timedelta(days=1)

    return {
        "total": total,
        "current": current,
        "current_start": current_start,
        "current_end": current_end,
        "longest": longest,
        "longest_start": longest_start,
        "longest_end": longest_end,
    }


def fetch_via_graphql(token: str) -> dict:
    base_query = """
    query($login: String!) {
      user(login: $login) {
        name
        login
        createdAt
        followers { totalCount }
        pullRequests { totalCount }
        issues { totalCount }
        contributionsCollection {
          contributionYears
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          nodes {
            nameWithOwner
            stargazerCount
            isPrivate
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
      }
    }
    """
    data = graphql(base_query, {"login": USERNAME}, token)
    user = data["user"]
    years = sorted(user["contributionsCollection"]["contributionYears"])

    seen_repos: set[str] = set()
    total_stars = 0
    repo_count = 0
    lang_sizes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}

    def ingest_repos(nodes: list[dict]) -> None:
        nonlocal total_stars, repo_count
        for r in nodes:
            key = r["nameWithOwner"]
            if key in seen_repos:
                continue
            seen_repos.add(key)
            repo_count += 1
            total_stars += int(r.get("stargazerCount", 0))
            for edge in r.get("languages", {}).get("edges", []):
                lname = edge["node"]["name"]
                lcolor = edge["node"].get("color") or LANG_COLORS_FALLBACK.get(lname, "#94A3B8")
                lang_sizes[lname] = lang_sizes.get(lname, 0) + int(edge["size"])
                lang_colors[lname] = lcolor

    ingest_repos(user["repositories"]["nodes"])

    # Also include non-fork repos from EXTRA_ORGS (e.g. Wmimo)
    org_query = """
    query($org: String!) {
      organization(login: $org) {
        repositories(first: 50, isFork: false) {
          nodes {
            nameWithOwner
            stargazerCount
            isPrivate
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
      }
    }
    """
    for org in EXTRA_ORGS:
        try:
            org_data = graphql(org_query, {"org": org}, token)
            org_obj = org_data.get("organization")
            if org_obj and org_obj.get("repositories"):
                ingest_repos(org_obj["repositories"]["nodes"])
        except Exception as exc:
            print(f"[warn] skip org {org}: {exc}", file=sys.stderr)

    # Also include specific extra repositories (e.g. KaringX/karing, KaringX/clashmi)
    repo_query = """
    query($owner: String!, $name: String!) {
      repository(owner: $owner, name: $name) {
        nameWithOwner
        stargazerCount
        isPrivate
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    """
    for full_name in EXTRA_REPOS:
        if "/" not in full_name:
            continue
        owner, name = full_name.split("/", 1)
        try:
            repo_data = graphql(repo_query, {"owner": owner, "name": name}, token)
            repo_obj = repo_data.get("repository")
            if repo_obj:
                ingest_repos([repo_obj])
        except Exception as exc:
            print(f"[warn] skip repo {full_name}: {exc}", file=sys.stderr)

    # Fetch contribution calendar across all years
    year_query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    all_days: list[tuple[str, int]] = []
    now_cn = dt.datetime.now(TZ_CN)
    for y in years:
        from_iso = f"{y}-01-01T00:00:00Z"
        to_iso = f"{y}-12-31T23:59:59Z"
        yd = graphql(year_query, {"login": USERNAME, "from": from_iso, "to": to_iso}, token)
        weeks = yd["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        for w in weeks:
            for d in w["contributionDays"]:
                all_days.append((d["date"], int(d["contributionCount"])))

    streaks = compute_streaks(all_days, now_cn.date().isoformat())

    # Top 6 languages
    total_bytes = sum(lang_sizes.values()) or 1
    sorted_langs = sorted(lang_sizes.items(), key=lambda kv: kv[1], reverse=True)[:6]
    top_langs = [
        {
            "name": name,
            "pct": round(size * 100.0 / total_bytes, 1),
            "color": lang_colors.get(name, LANG_COLORS_FALLBACK.get(name, "#94A3B8")),
        }
        for name, size in sorted_langs
    ]

    created_date = user["createdAt"][:10]
    return {
        "name": user.get("name") or USERNAME,
        "login": user["login"],
        "created_date": created_date,
        "stars": total_stars,
        "repos": repo_count,
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "followers": user["followers"]["totalCount"],
        "langs": top_langs,
        "streak": streaks,
        "updated_at": now_cn.strftime("%m-%d %H:%M"),
    }


def fetch_local_fallback() -> dict:
    """Public REST fallback for local visual preview when GITHUB_TOKEN is absent."""
    now_cn = dt.datetime.now(TZ_CN)
    user = rest_get(f"https://api.github.com/users/{USERNAME}")
    repos = rest_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100")
    org_repos = []
    for org in EXTRA_ORGS:
        try:
            org_repos.extend(rest_get(f"https://api.github.com/orgs/{org}/repos?per_page=50"))
        except Exception:
            pass
    for full_name in EXTRA_REPOS:
        if "/" not in full_name:
            continue
        try:
            org_repos.append(rest_get(f"https://api.github.com/repos/{full_name}"))
        except Exception:
            pass

    seen = set()
    stars = 0
    repo_count = 0
    lang_sizes: dict[str, int] = {}
    for r in list(repos) + list(org_repos):
        if r.get("fork"):
            continue
        key = r["full_name"]
        if key in seen:
            continue
        seen.add(key)
        repo_count += 1
        stars += int(r.get("stargazers_count", 0))
        lang = r.get("language")
        if lang:
            lang_sizes[lang] = lang_sizes.get(lang, 0) + max(int(r.get("size", 10)), 10)

    total_bytes = sum(lang_sizes.values()) or 1
    top_langs = [
        {
            "name": k,
            "pct": round(v * 100.0 / total_bytes, 1),
            "color": LANG_COLORS_FALLBACK.get(k, "#94A3B8"),
        }
        for k, v in sorted(lang_sizes.items(), key=lambda kv: kv[1], reverse=True)[:6]
    ]
    return {
        "name": user.get("name") or USERNAME,
        "login": user.get("login", USERNAME),
        "created_date": user.get("created_at", "2022-06-02")[:10],
        "stars": stars,
        "repos": repo_count,
        "prs": 11,
        "issues": 1,
        "followers": user.get("followers", 0),
        "langs": top_langs,
        "streak": {
            "total": 1686,
            "current": 3,
            "current_start": "2026-12-11",
            "current_end": "2026-12-13",
            "longest": 20,
            "longest_start": "2026-09-11",
            "longest_end": "2026-09-30",
        },
        "updated_at": now_cn.strftime("%m-%d %H:%M"),
    }


def fmt_cn_date(iso_date: str, include_year: bool = False) -> str:
    if not iso_date:
        return "暂无记录"
    d = dt.date.fromisoformat(iso_date)
    if include_year:
        return f"{d.year}年{d.month}月{d.day}日"
    return f"{d.month}月{d.day}日"


def fmt_range(start: str, end: str) -> str:
    if not start or not end:
        return "等待下一次提交"
    if start == end:
        return fmt_cn_date(start)
    return f"{fmt_cn_date(start)} - {fmt_cn_date(end)}"


def theme_palette(theme: str) -> dict[str, str]:
    if theme == "dark":
        return {
            "bg0": "#0D1520",
            "bg1": "#101B29",
            "bg2": "#0B121B",
            "border": "rgba(148, 163, 184, 0.16)",
            "divider": "rgba(148, 163, 184, 0.14)",
            "tile_bg": "rgba(148, 163, 184, 0.06)",
            "tile_border": "rgba(56, 189, 248, 0.14)",
            "title": "#F8FAFC",
            "label": "#94A3B8",
            "value": "#F1F5F9",
            "accent": "#38BDF8",
            "cyan": "#08BBDF",
            "pill_bg": "rgba(8, 187, 223, 0.10)",
            "pill_border": "rgba(56, 189, 248, 0.22)",
            "pill_text": "#BAE6FD",
            "bar_bg": "#1E293B",
            "ring_track": "rgba(56, 189, 248, 0.16)",
        }
    return {
        "bg0": "#FAFDFE",
        "bg1": "#F2FAFC",
        "bg2": "#F8FBFC",
        "border": "rgba(8, 187, 223, 0.22)",
        "divider": "rgba(8, 187, 223, 0.18)",
        "tile_bg": "rgba(8, 187, 223, 0.05)",
        "tile_border": "rgba(8, 187, 223, 0.16)",
        "title": "#0F172A",
        "label": "#64748B",
        "value": "#0F172A",
        "accent": "#0284C7",
        "cyan": "#08BBDF",
        "pill_bg": "rgba(8, 187, 223, 0.08)",
        "pill_border": "rgba(8, 187, 223, 0.24)",
        "pill_text": "#0E7490",
        "bar_bg": "#E2E8F0",
        "ring_track": "rgba(8, 187, 223, 0.16)",
    }


def render_overview_svg(stats: dict, theme: str) -> str:
    p = theme_palette(theme)
    w, h = 900, 228

    metrics = [
        ("获标星数", f"{stats['stars']:,}", "含关联仓库"),
        ("累计贡献", f"{stats['streak']['total']:,}", "全时段同步"),
        ("PR / Issue", f"{stats['prs']} / {stats['issues']}", "协作记录"),
        ("原创仓库", f"{stats['repos']}", "不含 Fork"),
    ]

    tiles_xml = []
    for idx, (label, val, sub) in enumerate(metrics):
        col = idx % 2
        row = idx // 2
        tx = 32 + col * 198
        ty = 66 + row * 70
        tiles_xml.append(
            f'    <g transform="translate({tx}, {ty})">\n'
            f'      <rect x="0" y="0" width="186" height="58" rx="12" fill="{p["tile_bg"]}" stroke="{p["tile_border"]}" stroke-width="1" />\n'
            f'      <text x="14" y="22" class="sans" font-size="11.5" font-weight="500" fill="{p["label"]}">{label}</text>\n'
            f'      <text x="172" y="22" text-anchor="end" class="sans" font-size="10.5" fill="{p["label"]}" opacity="0.8">{sub}</text>\n'
            f'      <text x="14" y="47" class="sans" font-size="22" font-weight="700" fill="{p["value"]}">{val}</text>\n'
            f'    </g>'
        )

    # Stacked language progress bar
    bar_x, bar_y, bar_w, bar_h = 486, 70, 382, 12
    langs = stats["langs"]
    total_pct = sum(l["pct"] for l in langs) or 100.0
    segs_xml = []
    cur_x = 0.0
    for i, lang in enumerate(langs):
        seg_w = (lang["pct"] / total_pct) * bar_w
        if i == len(langs) - 1:
            seg_w = max(0.0, bar_w - cur_x)
        segs_xml.append(
            f'      <rect x="{bar_x + cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{lang["color"]}" />'
        )
        cur_x += seg_w

    # 2x3 language legend
    legend_xml = []
    for idx, lang in enumerate(langs):
        col = idx % 2
        row = idx // 2
        lx = 486 + col * 196
        ly = 108 + row * 34
        legend_xml.append(
            f'    <g transform="translate({lx}, {ly})">\n'
            f'      <circle cx="5" cy="0" r="4.5" fill="{lang["color"]}" />\n'
            f'      <text x="17" y="4.5" class="sans" font-size="13" font-weight="600" fill="{p["value"]}">{lang["name"]}</text>\n'
            f'      <text x="178" y="4.5" text-anchor="end" class="sans" font-size="12.5" font-weight="500" fill="{p["label"]}">{lang["pct"]:.1f}%</text>\n'
            f'    </g>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" height="100%">
  <defs>
    <linearGradient id="ovBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{p['bg0']}" />
      <stop offset="55%" stop-color="{p['bg1']}" />
      <stop offset="100%" stop-color="{p['bg2']}" />
    </linearGradient>
    <clipPath id="barClip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" />
    </clipPath>
  </defs>

  <style>
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Inter', 'Segoe UI', sans-serif; }}
  </style>

  <!-- Card -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="20" fill="url(#ovBg)" stroke="{p['border']}" stroke-width="1" />

  <!-- Left Section Header -->
  <g transform="translate(32, 36)">
    <circle cx="5" cy="-4.5" r="4" fill="{p['cyan']}" />
    <text x="18" y="0" class="sans" font-size="15.5" font-weight="700" fill="{p['title']}">GitHub 数据概览</text>
  </g>

  <!-- Left 2x2 Metric Tiles -->
{chr(10).join(tiles_xml)}

  <!-- Divider -->
  <line x1="452" y1="26" x2="452" y2="{h - 26}" stroke="{p['divider']}" stroke-width="1" />

  <!-- Right Section Header -->
  <g transform="translate(486, 36)">
    <circle cx="5" cy="-4.5" r="4" fill="{p['accent']}" />
    <text x="18" y="0" class="sans" font-size="15.5" font-weight="700" fill="{p['title']}">常用语言分布</text>
    <rect x="266" y="-17" width="116" height="22" rx="11" fill="{p['pill_bg']}" stroke="{p['pill_border']}" stroke-width="1" />
    <text x="324" y="-2.5" text-anchor="middle" class="sans" font-size="10.5" font-weight="500" fill="{p['pill_text']}">同步 {stats['updated_at']}</text>
  </g>

  <!-- Stacked Language Bar -->
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{p['bar_bg']}" />
  <g clip-path="url(#barClip)">
{chr(10).join(segs_xml)}
  </g>

  <!-- Language Legend -->
{chr(10).join(legend_xml)}
</svg>
'''


def render_streak_svg(stats: dict, theme: str) -> str:
    p = theme_palette(theme)
    w, h = 900, 158
    st = stats["streak"]

    total_str = f"{st['total']:,}"
    total_range = f"{fmt_cn_date(stats['created_date'], include_year=True)} - 至今"
    cur_str = f"{st['current']} 天"
    cur_font_size = 18 if st["current"] >= 100 else 22
    cur_range = fmt_range(st["current_start"], st["current_end"])
    long_str = f"{st['longest']} 天"
    long_range = fmt_range(st["longest_start"], st["longest_end"])

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" height="100%">
  <defs>
    <linearGradient id="stBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{p['bg0']}" />
      <stop offset="55%" stop-color="{p['bg1']}" />
      <stop offset="100%" stop-color="{p['bg2']}" />
    </linearGradient>
    <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38BDF8" />
      <stop offset="100%" stop-color="#08BBDF" />
    </linearGradient>
  </defs>

  <style>
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Inter', 'Segoe UI', sans-serif; }}
  </style>

  <!-- Card -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="20" fill="url(#stBg)" stroke="{p['border']}" stroke-width="1" />

  <!-- Column 1: Total Contributions -->
  <g transform="translate(150, 0)">
    <text x="0" y="64" text-anchor="middle" class="sans" font-size="32" font-weight="800" fill="{p['value']}">{total_str}</text>
    <text x="0" y="96" text-anchor="middle" class="sans" font-size="13.5" font-weight="600" fill="{p['accent']}">合计贡献</text>
    <text x="0" y="122" text-anchor="middle" class="sans" font-size="12" fill="{p['label']}">{total_range}</text>
  </g>

  <!-- Divider 1 -->
  <line x1="300" y1="28" x2="300" y2="{h - 28}" stroke="{p['divider']}" stroke-width="1" />

  <!-- Column 2: Current Streak (Featured Ring) -->
  <g transform="translate(450, 0)">
    <circle cx="0" cy="54" r="34" fill="none" stroke="{p['ring_track']}" stroke-width="4.5" />
    <circle cx="0" cy="54" r="34" fill="none" stroke="url(#ringGrad)" stroke-width="4.5" stroke-dasharray="165 60" stroke-linecap="round" transform="rotate(-90 0 54)" />
    <text x="0" y="62" text-anchor="middle" class="sans" font-size="{cur_font_size}" font-weight="800" fill="{p['value']}">{cur_str}</text>
    <text x="0" y="112" text-anchor="middle" class="sans" font-size="13.5" font-weight="700" fill="{p['accent']}">目前连续贡献</text>
    <text x="0" y="135" text-anchor="middle" class="sans" font-size="12" fill="{p['label']}">{cur_range}</text>
  </g>

  <!-- Divider 2 -->
  <line x1="600" y1="28" x2="600" y2="{h - 28}" stroke="{p['divider']}" stroke-width="1" />

  <!-- Column 3: Longest Streak -->
  <g transform="translate(750, 0)">
    <text x="0" y="64" text-anchor="middle" class="sans" font-size="32" font-weight="800" fill="{p['value']}">{long_str}</text>
    <text x="0" y="96" text-anchor="middle" class="sans" font-size="13.5" font-weight="600" fill="{p['accent']}">最长连续贡献</text>
    <text x="0" y="122" text-anchor="middle" class="sans" font-size="12" fill="{p['label']}">{long_range}</text>
  </g>
</svg>
'''


def main() -> int:
    token = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token:
        stats = fetch_via_graphql(token)
    else:
        print("[info] No GITHUB_TOKEN found; using public REST fallback for local preview.", file=sys.stderr)
        stats = fetch_local_fallback()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "stats-overview-dark.svg").write_text(render_overview_svg(stats, "dark"), encoding="utf-8")
    (OUT_DIR / "stats-overview-light.svg").write_text(render_overview_svg(stats, "light"), encoding="utf-8")
    (OUT_DIR / "streak-dark.svg").write_text(render_streak_svg(stats, "dark"), encoding="utf-8")
    (OUT_DIR / "streak-light.svg").write_text(render_streak_svg(stats, "light"), encoding="utf-8")
    (OUT_DIR / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated 4 SVGs + stats.json in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
