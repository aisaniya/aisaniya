#!/usr/bin/env python3
"""GitHub Issue-driven turn-based Snake game for aisaniya/aisaniya profile README."""

from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path
from urllib.parse import quote

REPO = "aisaniya/aisaniya"
GRID_W = 16
GRID_H = 9

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "assets" / "snake-game.json"
SVG_DARK_PATH = ROOT / "assets" / "snake-game.svg"
SVG_LIGHT_PATH = ROOT / "assets" / "snake-game-light.svg"
README_PATH = ROOT / "README.md"

DIRS = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}
DIR_LABELS = {
    "up": "上 ↑",
    "down": "下 ↓",
    "left": "左 ←",
    "right": "右 →",
}
OPPOSITE = {
    "up": "down",
    "down": "up",
    "left": "right",
    "right": "left",
}


def spawn_food(snake: list[list[int]]) -> list[int] | None:
    occupied = {(x, y) for x, y in snake}
    empty = [(x, y) for x in range(GRID_W) for y in range(GRID_H) if (x, y) not in occupied]
    if not empty:
        return None
    x, y = random.choice(empty)
    return [x, y]


def new_game_state(best_score: int = 0, total_moves: int = 0, player: str = "") -> dict:
    snake = [[6, 4], [5, 4], [4, 4]]
    food = [11, 4]
    if food in snake:
        food = spawn_food(snake) or [11, 4]
    return {
        "width": GRID_W,
        "height": GRID_H,
        "snake": snake,
        "direction": "right",
        "food": food,
        "score": 0,
        "best_score": best_score,
        "moves": 0,
        "total_moves": total_moves,
        "status": "playing",  # playing | game_over | won
        "last_player": player,
        "last_action": "reset" if player else "",
    }


def load_state() -> dict:
    if not STATE_PATH.exists():
        return new_game_state()
    with STATE_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def apply_command(state: dict, command: str, player: str) -> tuple[dict, str, bool]:
    """Return (new_state, reply_message, changed)."""
    cmd = command.strip().lower()
    if cmd == "reset":
        next_state = new_game_state(
            best_score=state.get("best_score", 0),
            total_moves=state.get("total_moves", 0) + 1,
            player=player,
        )
        msg = (
            f"🔄 @{player} 开启了一局新的贪吃蛇！\n\n"
            f"主页棋盘已刷新，返回 [主页](https://github.com/{REPO.split('/')[0]}) 继续接力吧~"
        )
        return next_state, msg, True

    if cmd not in DIRS:
        msg = (
            f"❓ 无法识别的指令 `{command}`。\n\n"
            "请从主页点击方向按钮，或使用标题 `snake:up` / `snake:down` / `snake:left` / `snake:right` / `snake:reset`。"
        )
        return state, msg, False

    if state["status"] != "playing":
        msg = (
            f"🏁 当前对局已结束（得分：{state['score']}，历史最高：{state['best_score']}）。\n\n"
            f"请先点击主页上的 **重新开始** 按钮开启新对局！"
        )
        return state, msg, False

    cur_dir = state["direction"]
    if len(state["snake"]) > 1 and OPPOSITE[cur_dir] == cmd:
        msg = (
            f"↩️ @{player}，贪吃蛇不能直接 180° 掉头（当前朝向：{DIR_LABELS[cur_dir]}）。\n\n"
            f"本步未移动，请返回 [主页](https://github.com/{REPO.split('/')[0]}) 换个方向试试~"
        )
        return state, msg, False

    dx, dy = DIRS[cmd]
    head_x, head_y = state["snake"][0]
    nx, ny = head_x + dx, head_y + dy
    ate = state["food"] is not None and [nx, ny] == state["food"]

    # Check wall collision
    hit_wall = not (0 <= nx < GRID_W and 0 <= ny < GRID_H)
    # Tail vacates unless eating food
    body_to_check = state["snake"] if ate else state["snake"][:-1]
    hit_self = [nx, ny] in body_to_check

    state["direction"] = cmd
    state["moves"] += 1
    state["total_moves"] = state.get("total_moves", 0) + 1
    state["last_player"] = player
    state["last_action"] = cmd

    if hit_wall or hit_self:
        state["status"] = "game_over"
        state["best_score"] = max(state["best_score"], state["score"])
        reason = "撞墙了" if hit_wall else "撞到自己了"
        msg = (
            f"💥 @{player} 向 **{DIR_LABELS[cmd]}** 走了一步，不小心{reason}！游戏结束。\n\n"
            f"本局得分：**{state['score']}** ｜ 历史最高：**{state['best_score']}**\n"
            f"返回 [主页](https://github.com/{REPO.split('/')[0]}) 点击「重新开始」再来一局吧~"
        )
        return state, msg, True

    new_snake = [[nx, ny]] + state["snake"]
    if ate:
        state["score"] += 1
        state["best_score"] = max(state["best_score"], state["score"])
        next_food = spawn_food(new_snake)
        state["food"] = next_food
        if next_food is None:
            state["status"] = "won"
    else:
        new_snake.pop()

    state["snake"] = new_snake

    if state["status"] == "won":
        msg = (
            f"🏆 太强了！@{player} 吃掉最后一颗果子通关了！\n\n"
            f"最终得分：**{state['score']}** ｜ 返回 [主页](https://github.com/{REPO.split('/')[0]}) 见证高光时刻~"
        )
    elif ate:
        msg = (
            f"🍎 @{player} 向 **{DIR_LABELS[cmd]}** 走了一步，成功吃到果子！\n\n"
            f"当前得分：**{state['score']}** ｜ 历史最高：**{state['best_score']}**\n"
            f"主页棋盘已刷新，返回 [主页](https://github.com/{REPO.split('/')[0]}) 查看吧~"
        )
    else:
        msg = (
            f"✅ @{player} 向 **{DIR_LABELS[cmd]}** 走了一步！\n\n"
            f"当前得分：**{state['score']}** ｜ 历史最高：**{state['best_score']}**\n"
            f"主页棋盘已刷新，返回 [主页](https://github.com/{REPO.split('/')[0]}) 继续接力吧~"
        )
    return state, msg, True


def escape_xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_svg(state: dict, theme: str) -> str:
    if theme == "dark":
        bg0, bg1 = "#0D1520", "#0B121B"
        border = "rgba(148, 163, 184, 0.16)"
        cell_bg = "#132030"
        cell_stroke = "rgba(56, 189, 248, 0.08)"
        title_color = "#F8FAFC"
        sub_color = "#94A3B8"
        accent = "#38BDF8"
        head_color = "#22D3EE"
        eye_color = "#082F49"
        food_color = "#FB7185"
        food_glow = "rgba(251, 113, 133, 0.35)"
        pill_bg = "rgba(8, 187, 223, 0.10)"
        pill_stroke = "rgba(56, 189, 248, 0.22)"
        pill_text = "#E0F2FE"
        overlay_bg = "rgba(11, 18, 27, 0.78)"
    else:
        bg0, bg1 = "#FAFDFE", "#F2FAFC"
        border = "rgba(8, 187, 223, 0.22)"
        cell_bg = "#E6F4F8"
        cell_stroke = "rgba(8, 187, 223, 0.14)"
        title_color = "#0F172A"
        sub_color = "#64748B"
        accent = "#0284C7"
        head_color = "#08BBDF"
        eye_color = "#FFFFFF"
        food_color = "#F43F5E"
        food_glow = "rgba(244, 63, 94, 0.25)"
        pill_bg = "rgba(8, 187, 223, 0.08)"
        pill_stroke = "rgba(8, 187, 223, 0.24)"
        pill_text = "#0E7490"
        overlay_bg = "rgba(248, 252, 254, 0.84)"

    svg_w = 900
    pad_x = 32
    header_h = 68
    cell = 44
    gap = 8
    grid_px_w = GRID_W * cell + (GRID_W - 1) * gap  # 16*44 + 15*8 = 824
    grid_px_h = GRID_H * cell + (GRID_H - 1) * gap  # 9*44 + 8*8 = 460
    grid_x = (svg_w - grid_px_w) // 2  # 38
    grid_y = header_h + 8
    svg_h = grid_y + grid_px_h + 28  # 564

    cells_xml = []
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            x = grid_x + gx * (cell + gap)
            y = grid_y + gy * (cell + gap)
            cells_xml.append(
                f'    <rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="9" '
                f'fill="{cell_bg}" stroke="{cell_stroke}" stroke-width="1" />'
            )

    # Food
    food_xml = ""
    if state.get("food") is not None:
        fx, fy = state["food"]
        cx = grid_x + fx * (cell + gap) + cell / 2
        cy = grid_y + fy * (cell + gap) + cell / 2
        food_xml = (
            f'    <circle cx="{cx}" cy="{cy}" r="16" fill="{food_glow}" />\n'
            f'    <circle cx="{cx}" cy="{cy}" r="10.5" fill="{food_color}" />\n'
            f'    <circle cx="{cx - 3}" cy="{cy - 3}" r="2.8" fill="rgba(255,255,255,0.65)" />'
        )

    # Snake segments (draw tail to head so head sits on top)
    snake = state["snake"]
    n = len(snake)
    snake_xml = []
    for idx in range(n - 1, -1, -1):
        sx, sy = snake[idx]
        x = grid_x + sx * (cell + gap)
        y = grid_y + sy * (cell + gap)
        if idx == 0:
            snake_xml.append(
                f'    <rect x="{x + 1}" y="{y + 1}" width="{cell - 2}" height="{cell - 2}" rx="12" fill="{head_color}" />'
            )
            # Eyes based on direction
            d = state["direction"]
            if d == "right":
                eyes = [(x + 30, y + 15), (x + 30, y + 29)]
            elif d == "left":
                eyes = [(x + 14, y + 15), (x + 14, y + 29)]
            elif d == "up":
                eyes = [(x + 15, y + 14), (x + 29, y + 14)]
            else:
                eyes = [(x + 15, y + 30), (x + 29, y + 30)]
            for ex, ey in eyes:
                snake_xml.append(f'    <circle cx="{ex}" cy="{ey}" r="3.4" fill="{eye_color}" />')
        else:
            t = idx / max(n, 1)
            opacity = round(max(0.38, 0.92 - t * 0.48), 2)
            inset = 3 if idx < n - 1 else 5
            size = cell - inset * 2
            rx = 10 if idx < n - 1 else 12
            snake_xml.append(
                f'    <rect x="{x + inset}" y="{y + inset}" width="{size}" height="{size}" rx="{rx}" '
                f'fill="#08BBDF" opacity="{opacity}" />'
            )

    status = state["status"]
    if status == "playing":
        status_label = "接力进行中"
        status_dot = "#08BBDF"
    elif status == "won":
        status_label = "全图通关！"
        status_dot = "#10B981"
    else:
        status_label = "游戏结束"
        status_dot = "#FB7185"

    last_player = state.get("last_player") or "等待开局"
    last_player_text = f"@{last_player}" if state.get("last_player") else last_player
    score_text = f"得分 {state['score']}"
    best_text = f"最高 {state['best_score']}"
    moves_text = f"步数 {state['moves']}"

    overlay_xml = ""
    if status in ("game_over", "won"):
        ov_title = "游戏结束" if status == "game_over" else "恭喜通关！"
        ov_sub = f"本局得分 {state['score']} · 点击下方「重新开始」开启新一局"
        overlay_xml = f'''  <g>
    <rect x="{grid_x}" y="{grid_y}" width="{grid_px_w}" height="{grid_px_h}" rx="12" fill="{overlay_bg}" />
    <text x="{svg_w // 2}" y="{grid_y + grid_px_h // 2 - 8}" text-anchor="middle" class="sans" font-size="30" font-weight="700" fill="{title_color}">{ov_title}</text>
    <text x="{svg_w // 2}" y="{grid_y + grid_px_h // 2 + 26}" text-anchor="middle" class="sans" font-size="15" fill="{sub_color}">{ov_sub}</text>
  </g>'''

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w} {svg_h}" width="100%" height="100%">
  <defs>
    <linearGradient id="boardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg0}" />
      <stop offset="100%" stop-color="{bg1}" />
    </linearGradient>
  </defs>

  <style>
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Inter', 'Segoe UI', sans-serif; }}
  </style>

  <!-- Outer Card -->
  <rect x="1" y="1" width="{svg_w - 2}" height="{svg_h - 2}" rx="20" fill="url(#boardBg)" stroke="{border}" stroke-width="1" />

  <!-- Top Bar -->
  <g transform="translate({grid_x}, 24)">
    <circle cx="6" cy="14" r="4.5" fill="{status_dot}" />
    <text x="19" y="19" class="sans" font-size="16" font-weight="700" fill="{title_color}">站内接力贪吃蛇</text>
    <text x="145" y="19" class="sans" font-size="13" font-weight="500" fill="{sub_color}">· {status_label} · 上一步：{escape_xml(last_player_text)}</text>

    <!-- Stat Pills (right-aligned) -->
    <g transform="translate({grid_px_w - 278}, 0)">
      <rect x="0" y="0" width="86" height="28" rx="14" fill="{pill_bg}" stroke="{pill_stroke}" stroke-width="1" />
      <text x="43" y="18.5" text-anchor="middle" class="sans" font-size="12.5" font-weight="600" fill="{pill_text}">{score_text}</text>

      <rect x="96" y="0" width="86" height="28" rx="14" fill="{pill_bg}" stroke="{pill_stroke}" stroke-width="1" />
      <text x="139" y="18.5" text-anchor="middle" class="sans" font-size="12.5" font-weight="600" fill="{pill_text}">{best_text}</text>

      <rect x="192" y="0" width="86" height="28" rx="14" fill="{pill_bg}" stroke="{pill_stroke}" stroke-width="1" />
      <text x="235" y="18.5" text-anchor="middle" class="sans" font-size="12.5" font-weight="600" fill="{pill_text}">{moves_text}</text>
    </g>
  </g>

  <!-- Grid -->
  <g>
{chr(10).join(cells_xml)}
  </g>

  <!-- Food & Snake -->
  <g>
{food_xml}
{chr(10).join(snake_xml)}
  </g>
{overlay_xml}
</svg>
'''


def issue_url(cmd: str, label: str) -> str:
    title = quote(f"snake:{cmd}")
    body = quote(
        f"直接点击下方 **Create** 即可执行「{label}」。\n"
        "提交后 GitHub Actions 会自动更新主页棋盘并关闭本 Issue（约 10–20 秒）。"
    )
    return f"https://github.com/{REPO}/issues/new?title={title}&body={body}"


def update_readme(state: dict) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")
    ver = state.get("total_moves", 0)
    up_u = issue_url("up", "向上走一步")
    down_u = issue_url("down", "向下走一步")
    left_u = issue_url("left", "向左走一步")
    right_u = issue_url("right", "向右走一步")
    reset_u = issue_url("reset", "重新开始一局")

    last_player = f"@{state['last_player']}" if state.get("last_player") else "等待第一位玩家"
    status_note = (
        f"当前得分：<b>{state['score']}</b> · 历史最高：<b>{state['best_score']}</b> · "
        f"最近一步：<code>{last_player}</code>"
    )

    block = f'''<!-- SNAKE_GAME:START -->
<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/snake-game.svg?v={ver}" />
    <source media="(prefers-color-scheme: light)" srcset="./assets/snake-game-light.svg?v={ver}" />
    <img src="./assets/snake-game.svg?v={ver}" width="100%" alt="站内接力贪吃蛇棋盘" />
  </picture>
</div>

<div align="center">
  <p>
    <a href="{up_u}"><b>⬆️ 向上</b></a>
    &nbsp;&nbsp;·&nbsp;&nbsp;
    <a href="{down_u}"><b>⬇️ 向下</b></a>
    &nbsp;&nbsp;·&nbsp;&nbsp;
    <a href="{left_u}"><b>⬅️ 向左</b></a>
    &nbsp;&nbsp;·&nbsp;&nbsp;
    <a href="{right_u}"><b>➡️ 向右</b></a>
    &nbsp;&nbsp;｜&nbsp;&nbsp;
    <a href="{reset_u}"><b>🔄 重新开始</b></a>
  </p>
  <sub>{status_note}（点击方向提交 Issue 即可接力走一步，约 10–20 秒自动刷新）</sub>
</div>
<!-- SNAKE_GAME:END -->'''

    pattern = re.compile(r"<!-- SNAKE_GAME:START -->.*?<!-- SNAKE_GAME:END -->", re.DOTALL)
    if pattern.search(content):
        new_content = pattern.sub(block, content)
        README_PATH.write_text(new_content, encoding="utf-8")


def main() -> int:
    action = os.environ.get("SNAKE_ACTION", "").strip()
    player = os.environ.get("SNAKE_PLAYER", "").strip()
    output_file = os.environ.get("GITHUB_OUTPUT", "")

    state = load_state()
    changed = False
    reply = ""

    if action:
        # Accept "snake:up" or "up"
        if action.lower().startswith("snake:"):
            cmd = action.split(":", 1)[1].strip()
        else:
            cmd = action.strip()
        state, reply, changed = apply_command(state, cmd, player or "guest")
    else:
        # Initial render / re-render mode
        changed = True

    save_state(state)
    SVG_DARK_PATH.write_text(render_svg(state, "dark"), encoding="utf-8")
    SVG_LIGHT_PATH.write_text(render_svg(state, "light"), encoding="utf-8")
    update_readme(state)

    if output_file:
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")
            f.write("reply<<EOF\n")
            f.write(reply + "\n")
            f.write("EOF\n")
    else:
        if reply:
            print(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
