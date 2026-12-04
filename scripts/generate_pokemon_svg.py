import json
import os
import sys
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "Koczi11")
TOKEN = os.environ.get("GITHUB_TOKEN")

TILE = 16
COLS = 53
ROWS = 7

MARGIN = 16
GRID_X = MARGIN
GRID_Y = MARGIN
SVG_W = MARGIN * 2 + COLS * TILE
SVG_H = MARGIN * 2 + ROWS * TILE


def fetch_contributions(username: str, token: str) -> dict:
    if not token:
        sys.exit("Brak zmiennej GITHUB_TOKEN.")

    query = """
    query($userName: String!) {
      user(login: $userName) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
                weekday
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({
        "query": query,
        "variables": {"userName": username},
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "PokemonFireRed-Commits-Action",
        },
        method="POST",
    )

    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        sys.exit(f"Błąd GitHub GraphQL API: {data['errors']}")

    user_data = data.get("data", {}).get("user")
    if not user_data:
        sys.exit(f"Nie znaleziono użytkownika: {username}")

    return user_data["contributionsCollection"]["contributionCalendar"]


def get_ball_type(commits: int) -> str | None:
    """Mapowanie liczby commitów na typ Poké Balla."""
    if commits <= 0:
        return None
    if commits <= 3:
        return "pokeball"
    if commits <= 5:
        return "greatball"
    if commits <= 11:
        return "ultraball"
    return "masterball"


def build_grid(calendar: dict) -> dict[tuple[int, int], tuple[str, int]]:
    """Zwraca słownik {(col, row): (ball_type, count)}."""
    weeks = calendar["weeks"][-COLS:]
    balls = {}
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            count = day["contributionCount"]
            row = day["weekday"]
            ball = get_ball_type(count)
            if ball:
                balls[(col, row)] = (ball, count)
    return balls


def build_walk_path(balls: dict[tuple[int, int], tuple[str, int]]):
    """
    Generuje ścieżkę Reda kratka po kratce (ruchy wyłącznie pionowe i poziome),
    zbierając wszystkie balle w kolejności wężowej (kolumna po kolumnie).
    """
    if not balls:
        patrol = [(c, 3) for c in range(0, 16)] + [(c, 3) for c in range(14, -1, -1)]
        return patrol, {}

    targets = sorted(
        balls.keys(),
        key=lambda p: (p[0], p[1] if p[0] % 2 == 0 else (ROWS - 1 - p[1])),
    )

    start_pos = (0, targets[0][1])
    path = [start_pos]
    collected_at: dict[tuple[int, int], int] = {}

    if start_pos in balls:
        collected_at[start_pos] = 0

    cx, cy = start_pos
    for tx, ty in targets:
        if (tx, ty) in collected_at:
            continue

        while cx != tx:
            cx += 1 if tx > cx else -1
            path.append((cx, cy))
            if (cx, cy) in balls and (cx, cy) not in collected_at:
                collected_at[(cx, cy)] = len(path) - 1

        while cy != ty:
            cy += 1 if ty > cy else -1
            path.append((cx, cy))
            if (cx, cy) in balls and (cx, cy) not in collected_at:
                collected_at[(cx, cy)] = len(path) - 1

    if len(path) == 1:
        nx = 1 if cx == 0 else cx - 1
        path.append((nx, cy))
        path.append((cx, cy))

    return path, collected_at


def build_direction_css(path: list[tuple[int, int]], step_time: float, total_duration: float) -> str:
    """Generuje zoptymalizowane reguły CSS przełączające kierunek sprite'a Reda."""
    raw_events: list[tuple[float, str]] = []

    for idx in range(len(path) - 1):
        x1, y1 = path[idx]
        x2, y2 = path[idx + 1]
        if x2 > x1:
            direction = "right"
        elif x2 < x1:
            direction = "left"
        elif y2 > y1:
            direction = "down"
        else:
            direction = "up"
        pct = (idx * step_time / total_duration) * 100.0
        raw_events.append((pct, direction))

    # Po zakończeniu trasy Red odwraca się przodem (w dół) na czas krótkiej pauzy
    end_pct = ((len(path) - 1) * step_time / total_duration) * 100.0
    raw_events.append((end_pct, "down"))

    # Redukcja sąsiednich identycznych kierunków
    timeline: list[tuple[float, str]] = []
    for pct, direction in raw_events:
        if not timeline or timeline[-1][1] != direction:
            timeline.append((pct, direction))

    css_blocks = []
    for target in ("down", "up", "left", "right"):
        if not any(d == target for _, d in timeline):
            css_blocks.append(f".dir-{target} {{ opacity: 0; }}")
            continue

        cur = 1 if timeline[0][1] == target else 0
        frames = [f"0% {{ opacity: {cur}; }}"]
        for pct, direction in timeline[1:]:
            nxt = 1 if direction == target else 0
            if nxt != cur:
                frames.append(f"{pct:.4f}% {{ opacity: {nxt}; }}")
                cur = nxt
        frames.append(f"100% {{ opacity: {cur}; }}")

        css_blocks.append(
            f"@keyframes dir-{target} {{ {' '.join(frames)} }}\n"
            f".dir-{target} {{ animation: dir-{target} {total_duration:.2f}s steps(1, end) infinite; }}"
        )

    return "\n".join(css_blocks)


def svg_defs() -> str:
    return """
  <defs>
    <!-- Tło: wzór trawy w stylu Pokemon FireRed -->
    <pattern id="grass-tile" width="16" height="16" patternUnits="userSpaceOnUse">
      <rect width="16" height="16" fill="#70c850"/>
      <rect x="0" y="0" width="16" height="1" fill="#78d058"/>
      <rect x="3" y="4" width="1" height="2" fill="#58b038"/>
      <rect x="4" y="5" width="1" height="1" fill="#58b038"/>
      <rect x="11" y="10" width="1" height="2" fill="#58b038"/>
      <rect x="12" y="11" width="1" height="1" fill="#58b038"/>
      <rect x="10" y="3" width="2" height="1" fill="#88dc68"/>
    </pattern>

    <!-- Wzór pikselowych drzew Kanto na ramkę -->
    <pattern id="tree-tile" width="16" height="16" patternUnits="userSpaceOnUse">
      <rect width="16" height="16" fill="#205828"/>
      <rect x="1" y="1" width="14" height="12" fill="#308038"/>
      <rect x="2" y="2" width="12" height="8" fill="#48a040"/>
      <rect x="4" y="2" width="8" height="4" fill="#68c048"/>
      <rect x="3" y="10" width="10" height="3" fill="#286830"/>
      <rect x="6" y="13" width="4" height="3" fill="#584028"/>
    </pattern>

    <!-- Pokeball (1-3 commity) -->
    <g id="pokeball">
      <rect x="4" y="12" width="8" height="2" fill="#387828" opacity="0.55"/>
      <rect x="5" y="2" width="6" height="1" fill="#181818"/>
      <rect x="3" y="3" width="2" height="1" fill="#181818"/>
      <rect x="11" y="3" width="2" height="1" fill="#181818"/>
      <rect x="5" y="3" width="6" height="1" fill="#e83030"/>
      <rect x="2" y="4" width="1" height="7" fill="#181818"/>
      <rect x="13" y="4" width="1" height="7" fill="#181818"/>
      <rect x="3" y="4" width="10" height="3" fill="#e83030"/>
      <rect x="4" y="4" width="2" height="1" fill="#ff8080"/>
      <rect x="3" y="7" width="10" height="1" fill="#181818"/>
      <rect x="3" y="8" width="10" height="3" fill="#f8f8f8"/>
      <rect x="3" y="10" width="10" height="1" fill="#d0d8e0"/>
      <rect x="6" y="6" width="4" height="3" fill="#181818"/>
      <rect x="7" y="7" width="2" height="1" fill="#f8f8f8"/>
      <rect x="3" y="11" width="2" height="1" fill="#181818"/>
      <rect x="11" y="11" width="2" height="1" fill="#181818"/>
      <rect x="5" y="11" width="6" height="1" fill="#d0d8e0"/>
      <rect x="5" y="12" width="6" height="1" fill="#181818"/>
    </g>

    <!-- Greatball (4-5 commitów) -->
    <g id="greatball">
      <rect x="4" y="12" width="8" height="2" fill="#387828" opacity="0.55"/>
      <rect x="5" y="2" width="6" height="1" fill="#181818"/>
      <rect x="3" y="3" width="2" height="1" fill="#181818"/>
      <rect x="11" y="3" width="2" height="1" fill="#181818"/>
      <rect x="5" y="3" width="6" height="1" fill="#2878e0"/>
      <rect x="2" y="4" width="1" height="7" fill="#181818"/>
      <rect x="13" y="4" width="1" height="7" fill="#181818"/>
      <rect x="3" y="4" width="10" height="3" fill="#2878e0"/>
      <rect x="3" y="4" width="2" height="2" fill="#e83030"/>
      <rect x="11" y="4" width="2" height="2" fill="#e83030"/>
      <rect x="6" y="4" width="2" height="1" fill="#68b0ff"/>
      <rect x="3" y="7" width="10" height="1" fill="#181818"/>
      <rect x="3" y="8" width="10" height="3" fill="#f8f8f8"/>
      <rect x="3" y="10" width="10" height="1" fill="#d0d8e0"/>
      <rect x="6" y="6" width="4" height="3" fill="#181818"/>
      <rect x="7" y="7" width="2" height="1" fill="#f8f8f8"/>
      <rect x="3" y="11" width="2" height="1" fill="#181818"/>
      <rect x="11" y="11" width="2" height="1" fill="#181818"/>
      <rect x="5" y="11" width="6" height="1" fill="#d0d8e0"/>
      <rect x="5" y="12" width="6" height="1" fill="#181818"/>
    </g>

    <!-- Ultraball (6-11 commitów) -->
    <g id="ultraball">
      <rect x="4" y="12" width="8" height="2" fill="#387828" opacity="0.55"/>
      <rect x="5" y="2" width="6" height="1" fill="#181818"/>
      <rect x="3" y="3" width="2" height="1" fill="#181818"/>
      <rect x="11" y="3" width="2" height="1" fill="#181818"/>
      <rect x="5" y="3" width="6" height="1" fill="#f8d030"/>
      <rect x="2" y="4" width="1" height="7" fill="#181818"/>
      <rect x="13" y="4" width="1" height="7" fill="#181818"/>
      <rect x="3" y="4" width="10" height="3" fill="#383840"/>
      <rect x="4" y="4" width="2" height="3" fill="#f8d030"/>
      <rect x="10" y="4" width="2" height="3" fill="#f8d030"/>
      <rect x="3" y="7" width="10" height="1" fill="#181818"/>
      <rect x="3" y="8" width="10" height="3" fill="#f8f8f8"/>
      <rect x="3" y="10" width="10" height="1" fill="#d0d8e0"/>
      <rect x="6" y="6" width="4" height="3" fill="#181818"/>
      <rect x="7" y="7" width="2" height="1" fill="#f8f8f8"/>
      <rect x="3" y="11" width="2" height="1" fill="#181818"/>
      <rect x="11" y="11" width="2" height="1" fill="#181818"/>
      <rect x="5" y="11" width="6" height="1" fill="#d0d8e0"/>
      <rect x="5" y="12" width="6" height="1" fill="#181818"/>
    </g>

    <!-- Masterball (12+ commitów) -->
    <g id="masterball">
      <rect x="4" y="12" width="8" height="2" fill="#387828" opacity="0.55"/>
      <rect x="5" y="2" width="6" height="1" fill="#181818"/>
      <rect x="3" y="3" width="2" height="1" fill="#181818"/>
      <rect x="11" y="3" width="2" height="1" fill="#181818"/>
      <rect x="5" y="3" width="6" height="1" fill="#7838b8"/>
      <rect x="2" y="4" width="1" height="7" fill="#181818"/>
      <rect x="13" y="4" width="1" height="7" fill="#181818"/>
      <rect x="3" y="4" width="10" height="3" fill="#7838b8"/>
      <rect x="3" y="4" width="2" height="2" fill="#e84898"/>
      <rect x="11" y="4" width="2" height="2" fill="#e84898"/>
      <rect x="6" y="4" width="1" height="2" fill="#f8f8f8"/>
      <rect x="9" y="4" width="1" height="2" fill="#f8f8f8"/>
      <rect x="7" y="4" width="2" height="1" fill="#f8f8f8"/>
      <rect x="3" y="7" width="10" height="1" fill="#181818"/>
      <rect x="3" y="8" width="10" height="3" fill="#f8f8f8"/>
      <rect x="3" y="10" width="10" height="1" fill="#d0d8e0"/>
      <rect x="6" y="6" width="4" height="3" fill="#181818"/>
      <rect x="7" y="7" width="2" height="1" fill="#f8f8f8"/>
      <rect x="3" y="11" width="2" height="1" fill="#181818"/>
      <rect x="11" y="11" width="2" height="1" fill="#181818"/>
      <rect x="5" y="11" width="6" height="1" fill="#d0d8e0"/>
      <rect x="5" y="12" width="6" height="1" fill="#181818"/>
    </g>

    <!-- ================= SPRITE'Y KIERUNKOWE REDA (POKEMON FIRERED) ================= -->

    <!-- 1. RED - PRZÓD (ruch w dół) -->
    <g id="red-down-body">
      <rect x="3" y="13" width="10" height="2" fill="#204818" opacity="0.45"/>
      <!-- Czapka FireRed -->
      <rect x="4" y="-2" width="8" height="1" fill="#181818"/>
      <rect x="3" y="-1" width="1" height="3" fill="#181818"/>
      <rect x="12" y="-1" width="1" height="3" fill="#181818"/>
      <rect x="4" y="-1" width="8" height="3" fill="#e02828"/>
      <rect x="5" y="0" width="6" height="1" fill="#f8f8f8"/>
      <rect x="6" y="-1" width="4" height="1" fill="#f8f8f8"/>
      <rect x="3" y="2" width="10" height="1" fill="#b01818"/>
      <!-- Włosy i twarz -->
      <rect x="3" y="3" width="2" height="3" fill="#282830"/>
      <rect x="11" y="3" width="2" height="3" fill="#282830"/>
      <rect x="5" y="3" width="6" height="4" fill="#f8c898"/>
      <rect x="6" y="4" width="1" height="2" fill="#181818"/>
      <rect x="9" y="4" width="1" height="2" fill="#181818"/>
      <!-- Kurtka -->
      <rect x="4" y="7" width="8" height="4" fill="#e02828"/>
      <rect x="6" y="7" width="1" height="3" fill="#f8f8f8"/>
      <rect x="9" y="7" width="1" height="3" fill="#f8f8f8"/>
      <rect x="7" y="7" width="2" height="3" fill="#282830"/>
      <rect x="4" y="10" width="8" height="1" fill="#f8f8f8"/>
    </g>

    <!-- 2. RED - TYŁ (ruch w górę) -->
    <g id="red-up-body">
      <rect x="3" y="13" width="10" height="2" fill="#204818" opacity="0.45"/>
      <!-- Tył czapki -->
      <rect x="4" y="-2" width="8" height="1" fill="#181818"/>
      <rect x="3" y="-1" width="1" height="4" fill="#181818"/>
      <rect x="12" y="-1" width="1" height="4" fill="#181818"/>
      <rect x="4" y="-1" width="8" height="4" fill="#e02828"/>
      <rect x="4" y="2" width="8" height="1" fill="#b01818"/>
      <!-- Włosy z tyłu -->
      <rect x="3" y="3" width="10" height="3" fill="#282830"/>
      <rect x="4" y="6" width="8" height="1" fill="#181818"/>
      <!-- Kurtka i żółty plecak FireRed -->
      <rect x="3" y="7" width="10" height="4" fill="#e02828"/>
      <rect x="4" y="6" width="8" height="5" fill="#c89828"/>
      <rect x="5" y="7" width="6" height="3" fill="#f0c848"/>
      <rect x="5" y="7" width="6" height="1" fill="#f8e078"/>
    </g>

    <!-- 3. RED - PROFIL W PRAWO (lewo to odbicie lustrzane) -->
    <g id="red-right-body">
      <rect x="3" y="13" width="10" height="2" fill="#204818" opacity="0.45"/>
      <!-- Czapka z daszkiem w prawo -->
      <rect x="4" y="-2" width="7" height="1" fill="#181818"/>
      <rect x="3" y="-1" width="1" height="3" fill="#181818"/>
      <rect x="11" y="-1" width="1" height="3" fill="#181818"/>
      <rect x="4" y="-1" width="7" height="3" fill="#e02828"/>
      <rect x="9" y="0" width="2" height="1" fill="#f8f8f8"/>
      <rect x="4" y="2" width="5" height="1" fill="#e02828"/>
      <rect x="9" y="2" width="5" height="1" fill="#b01818"/>
      <!-- Włosy z tyłu i profil twarzy -->
      <rect x="3" y="2" width="4" height="5" fill="#282830"/>
      <rect x="7" y="3" width="1" height="2" fill="#282830"/>
      <rect x="7" y="3" width="5" height="4" fill="#f8c898"/>
      <rect x="10" y="4" width="1" height="2" fill="#181818"/>
      <!-- Plecak wystający z tyłu + kurtka -->
      <rect x="2" y="7" width="3" height="4" fill="#c89828"/>
      <rect x="3" y="7" width="2" height="3" fill="#f0c848"/>
      <rect x="5" y="7" width="6" height="4" fill="#e02828"/>
      <rect x="10" y="7" width="1" height="3" fill="#f8f8f8"/>
      <rect x="5" y="10" width="6" height="1" fill="#f8f8f8"/>
    </g>

    <!-- Klatki ruchu rąk i nóg (przód / tył) -->
    <g id="limbs-vert-a">
      <rect x="2" y="7" width="2" height="3" fill="#c01818"/>
      <rect x="2" y="10" width="2" height="1" fill="#f8c898"/>
      <rect x="12" y="8" width="2" height="2" fill="#c01818"/>
      <rect x="12" y="10" width="2" height="1" fill="#f8c898"/>
      <rect x="4" y="11" width="3" height="2" fill="#3068c8"/>
      <rect x="4" y="13" width="3" height="2" fill="#e02828"/>
      <rect x="9" y="11" width="3" height="2" fill="#204890"/>
      <rect x="9" y="13" width="3" height="1" fill="#b01818"/>
    </g>
    <g id="limbs-vert-b">
      <rect x="2" y="8" width="2" height="2" fill="#c01818"/>
      <rect x="2" y="10" width="2" height="1" fill="#f8c898"/>
      <rect x="12" y="7" width="2" height="3" fill="#c01818"/>
      <rect x="12" y="10" width="2" height="1" fill="#f8c898"/>
      <rect x="4" y="11" width="3" height="2" fill="#204890"/>
      <rect x="4" y="13" width="3" height="1" fill="#b01818"/>
      <rect x="9" y="11" width="3" height="2" fill="#3068c8"/>
      <rect x="9" y="13" width="3" height="2" fill="#e02828"/>
    </g>

    <!-- Klatki ruchu rąk i nóg (profil w prawo / lewo) -->
    <g id="limbs-side-a">
      <rect x="7" y="8" width="3" height="2" fill="#c01818"/>
      <rect x="10" y="9" width="2" height="1" fill="#f8c898"/>
      <rect x="4" y="11" width="3" height="2" fill="#204890"/>
      <rect x="3" y="13" width="3" height="2" fill="#b01818"/>
      <rect x="8" y="11" width="3" height="2" fill="#3068c8"/>
      <rect x="9" y="13" width="4" height="2" fill="#e02828"/>
    </g>
    <g id="limbs-side-b">
      <rect x="5" y="8" width="3" height="2" fill="#c01818"/>
      <rect x="5" y="10" width="2" height="1" fill="#f8c898"/>
      <rect x="6" y="11" width="4" height="2" fill="#3068c8"/>
      <rect x="6" y="13" width="5" height="2" fill="#e02828"/>
    </g>
  </defs>"""


def generate_svg(calendar: dict) -> str:
    balls = build_grid(calendar)
    path, collected_at = build_walk_path(balls)

    total_steps = max(1, len(path) - 1)
    step_time = min(0.18, max(0.08, 42.0 / total_steps))
    walk_duration = total_steps * step_time
    pause_duration = 1.8
    total_duration = walk_duration + pause_duration

    # Keyframes ruchu Reda (kratka po kratce)
    red_frames = []
    for idx, (col, row) in enumerate(path):
        pct = (idx * step_time / total_duration) * 100.0
        px = GRID_X + col * TILE
        py = GRID_Y + row * TILE
        red_frames.append(f"  {pct:.4f}% {{ transform: translate({px}px, {py}px); }}")
    last_x = GRID_X + path[-1][0] * TILE
    last_y = GRID_Y + path[-1][1] * TILE
    red_frames.append(f"  100% {{ transform: translate({last_x}px, {last_y}px); }}")

    # Keyframes znikania zebranych Poké Balli
    ball_css = []
    ball_elements = []

    for i, ((col, row), (ball_type, _count)) in enumerate(sorted(balls.items())):
        step_idx = collected_at.get((col, row), 0)
        if step_idx == 0:
            collect_pct = (0.35 * step_time / total_duration) * 100.0
        else:
            collect_pct = (step_idx * step_time / total_duration) * 100.0

        ball_css.append(
            f"@keyframes b{i} {{ 0% {{ opacity: 1; }} {collect_pct:.4f}% {{ opacity: 0; }} 100% {{ opacity: 0; }} }}\n"
            f".b{i} {{ animation: b{i} {total_duration:.2f}s steps(1, end) infinite; }}"
        )

        bx = GRID_X + col * TILE
        by = GRID_Y + row * TILE
        ball_elements.append(
            f'    <use href="#{ball_type}" x="{bx}" y="{by}" class="b{i}"/>'
        )

    # Delikatne podświetlenie kratek z commitami
    tile_highlights = []
    for col, row in sorted(balls.keys()):
        tx = GRID_X + col * TILE
        ty = GRID_Y + row * TILE
        tile_highlights.append(
            f'    <rect x="{tx + 1}" y="{ty + 1}" width="14" height="14" '
            f'fill="#88d860" opacity="0.55"/>'
        )

    direction_css = build_direction_css(path, step_time, total_duration)
    walk_cycle = max(0.22, step_time * 2.0)

    css = f"""
    .red-walker {{
      animation: red-move {total_duration:.2f}s linear infinite;
      will-change: transform;
    }}
    @keyframes red-move {{
{chr(10).join(red_frames)}
    }}
    @keyframes step-a {{ 0% {{ opacity: 1; }} 50% {{ opacity: 0; }} 100% {{ opacity: 1; }} }}
    @keyframes step-b {{ 0% {{ opacity: 0; }} 50% {{ opacity: 1; }} 100% {{ opacity: 0; }} }}
    .leg-a {{ animation: step-a {walk_cycle:.2f}s steps(1, end) infinite; }}
    .leg-b {{ animation: step-b {walk_cycle:.2f}s steps(1, end) infinite; }}
    {direction_css}
    {chr(10).join(ball_css)}
    """

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_W} {SVG_H}" width="{SVG_W}" height="{SVG_H}" shape-rendering="crispEdges">
  <style>{css}</style>
{svg_defs()}

  <!-- Ramka drzew Kanto -->
  <rect x="0" y="0" width="{SVG_W}" height="{SVG_H}" fill="url(#tree-tile)"/>

  <!-- Plansza trawy (53x7 dni) -->
  <rect x="{GRID_X - 2}" y="{GRID_Y - 2}" width="{COLS * TILE + 4}" height="{ROWS * TILE + 4}" fill="#c8b068"/>
  <rect x="{GRID_X}" y="{GRID_Y}" width="{COLS * TILE}" height="{ROWS * TILE}" fill="url(#grass-tile)"/>

  <!-- Podświetlenie kratek z Poké Ballami -->
  <g id="active-tiles">
{chr(10).join(tile_highlights)}
  </g>

  <!-- Wszystkie Poké Balle -->
  <g id="balls">
{chr(10).join(ball_elements)}
  </g>

  <!-- Animowany Red z kierunkowymi sprite'ami -->
  <g class="red-walker">
    <!-- Przód (dół) -->
    <g class="dir-down">
      <use href="#red-down-body"/>
      <use href="#limbs-vert-a" class="leg-a"/>
      <use href="#limbs-vert-b" class="leg-b"/>
    </g>

    <!-- Tył (góra) -->
    <g class="dir-up">
      <use href="#red-up-body"/>
      <use href="#limbs-vert-a" class="leg-a"/>
      <use href="#limbs-vert-b" class="leg-b"/>
    </g>

    <!-- Prawo -->
    <g class="dir-right">
      <use href="#red-right-body"/>
      <use href="#limbs-side-a" class="leg-a"/>
      <use href="#limbs-side-b" class="leg-b"/>
    </g>

    <!-- Lewo (odbicie lustrzane profilu prawego) -->
    <g class="dir-left">
      <g transform="translate(16, 0) scale(-1, 1)">
        <use href="#red-right-body"/>
        <use href="#limbs-side-a" class="leg-a"/>
        <use href="#limbs-side-b" class="leg-b"/>
      </g>
    </g>
  </g>
</svg>
"""
    return svg


def main():
    calendar = fetch_contributions(USERNAME, TOKEN)
    svg_content = generate_svg(calendar)

    os.makedirs("dist", exist_ok=True)
    output_path = os.path.join("dist", "pokemon-contributions.svg")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(svg_content)

    print(f"Wygenerowano {output_path} (commity: {calendar['totalContributions']}).")


if __name__ == "__main__":
    main()
