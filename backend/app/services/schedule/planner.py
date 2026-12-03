"""学習計画のアルゴリズム（LLM は使わない）。

「いつ・どの教科の・どの単元を・何分やるか」はここで決める。
AI は計算が苦手で、日数や合計時間を守れないことが多いので、
骨組みは必ずプログラムで作り、AI には具体的な学習内容の文章だけを書かせる（content_writer.py）。

DB に依存しない純粋な関数にしてあるので、日付と入力を与えるだけでテストできる。

手順（docs/design.md 6-2）
  1. 各日の上限 = 1日の時間 × 0.85（15% は余裕。テスト前日はさらに軽め）
  2. 単元ごとの必要時間 = 60分 × 重み（苦手1.5 / 普通1.0 / 得意0.7）× 理解度による補正 ＋ 苦手分野の分
  3. 最後の約20%（1〜3日）は直前復習期、それより前は学習期
  4. 学習期：遅れている教科から順に、1日3教科まで、25〜50分の区切りで交互に並べる
  5. 単元を学び終えた2〜3日後に、10〜15分の短い復習を入れる
  6. 直前復習期：苦手分野がある単元 → 苦手教科 → やり残した単元 → その他 の順
  7. 時間が足りなければ、得意な教科から削る。それでも足りなければ不足時間を警告する
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

RATING_WEIGHT = {"weak": 1.5, "normal": 1.0, "strong": 0.7}
RATING_LABEL = {"weak": "苦手", "normal": "普通", "strong": "得意"}
BASE_MINUTES = 60  # 「普通」の単元1つに必要な時間の目安
BUFFER_RATIO = 0.85  # 1日の時間のうち、計画に使う割合
LAST_DAY_RATIO = 0.6  # テスト前日は軽めにする
MIN_BLOCK = 25
MAX_BLOCK = 50
MAX_SUBJECTS_PER_DAY = 3
REVIEW_MINUTES = {"weak": 15, "normal": 15, "strong": 10}
REVIEW_GAP_DAYS = {"weak": 2, "normal": 3, "strong": 3}
FINAL_MINUTES = {"weak": 30, "normal": 25, "strong": 20}
# 時間が足りないとき、どこまで短くしてよいか（元の時間に対する割合）。得意な教科から削る
CUT_FLOOR = [("strong", 0.6), ("normal", 0.75), ("weak", 0.85)]


def floor5(minutes: float) -> int:
    """5分単位に切り下げる（「37分」より「35分」の方が予定として扱いやすい）。"""
    return int(minutes // 5 * 5)


def round5(minutes: float) -> int:
    return int(round(minutes / 5) * 5)


def fmt_minutes(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h}時間{m}分"
    return f"{h}時間" if h else f"{m}分"


# ---------------- 入力と出力の型 ----------------


@dataclass
class PlanItem:
    """計画する単元（範囲の1行）。"""

    key: int  # scope_items.id
    subject_id: int
    title: str
    rating: str  # 単元の自己評価（「普通」なら教科の評価）
    mastery: float | None = None  # AI家庭教師で測った理解度
    weak_points: int = 0  # 未解決の苦手分野の数
    done_minutes: int = 0  # すでに勉強した時間（再計画のとき）
    reviewed: bool = False  # 間隔をあけた復習を済ませたか
    final_done: bool = False  # 直前復習を済ませたか


@dataclass
class PlanSubject:
    subject_id: int
    name: str
    rating: str
    items: list[PlanItem]


@dataclass
class DraftTask:
    date: date
    subject_id: int
    item_key: int | None
    kind: str  # learn / practice / review / final
    title: str
    minutes: int


@dataclass
class PlanResult:
    tasks: list[DraftTask]
    warnings: list[str] = field(default_factory=list)
    shortage_minutes: int = 0
    dropped: list[str] = field(default_factory=list)


@dataclass
class _Chunk:
    item: PlanItem
    minutes: int
    kind: str
    last: bool  # この単元の最後の区切りか


@dataclass
class _Review:
    item: PlanItem
    learned: date  # 学び終えた日
    due: date
    minutes: int


# ---------------- 部品 ----------------


def item_need(item: PlanItem) -> int:
    """単元を学ぶのに必要な時間（分）。"""
    minutes = BASE_MINUTES * RATING_WEIGHT[item.rating]
    # AI家庭教師で測った理解度が低ければ上乗せ、高ければ減らす
    if item.mastery is not None:
        if item.mastery < 40:
            minutes *= 1.25
        elif item.mastery >= 75:
            minutes *= 0.7
    minutes += 10 * min(item.weak_points, 2)
    return round5(minutes)


def day_capacity(daily_minutes: int, is_last_day: bool) -> int:
    cap = daily_minutes * BUFFER_RATIO
    if is_last_day:
        cap *= LAST_DAY_RATIO
    return floor5(cap)


def final_day_count(n_days: int) -> int:
    """直前復習にあてる日数。期間の約20%、最低1日・最大3日。"""
    if n_days <= 1:
        return 0  # 1日しかなければ学習だけ
    if n_days <= 4:
        return 1
    return min(3, max(1, round(n_days * 0.2)))


def split_blocks(minutes: int) -> list[int]:
    """必要時間を 25〜50分の区切りに分ける。"""
    if minutes <= MAX_BLOCK:
        return [minutes]
    n = math.ceil(minutes / MAX_BLOCK)
    size = round5(minutes / n)
    blocks = [size] * (n - 1)
    blocks.append(max(5, minutes - size * (n - 1)))
    return blocks


def _cut_to_fit(remaining: dict[int, int], items: dict[int, PlanItem], available: int) -> list[str]:
    """合計が使える時間を超えるなら、得意 → 普通 → 苦手 の順に短くする。"""
    notes = []
    original = dict(remaining)
    for rating, floor_ratio in CUT_FLOOR:
        excess = sum(remaining.values()) - available
        if excess <= 0:
            break
        keys = [k for k, v in remaining.items() if v > 0 and items[k].rating == rating]
        room = {k: remaining[k] - max(15, round5(original[k] * floor_ratio)) for k in keys}
        reducible = sum(v for v in room.values() if v > 0)
        if reducible <= 0:
            continue
        ratio = min(1.0, excess / reducible)
        for k in keys:
            if room[k] > 0:
                remaining[k] -= round5(room[k] * ratio)
        notes.append(RATING_LABEL[rating])
    if notes:
        return [f"時間が足りないため、{'・'.join(notes)}の単元の学習時間を短めにしています。"]
    return []


# ---------------- 本体 ----------------


def make_plan(
    subjects: list[PlanSubject],
    *,
    today: date,
    exam_date: date,
    daily_minutes: int,
    used_minutes: dict[date, int] | None = None,
) -> PlanResult:
    """今日からテスト前日までの予定を作る。

    used_minutes：その日にすでに使った（残しておく予定の）時間。再計画のときに渡す。
    """
    used_minutes = used_minutes or {}
    days = [today + timedelta(days=i) for i in range((exam_date - today).days)]
    if not days:
        return PlanResult(tasks=[], warnings=["テスト日が今日以前のため、計画を作れません。"])

    capacity = {
        d: max(0, day_capacity(daily_minutes, d == days[-1] and len(days) > 1) - used_minutes.get(d, 0))
        for d in days
    }
    n_final = final_day_count(len(days))
    learn_days, final_days = days[: len(days) - n_final], days[len(days) - n_final :]

    items = {it.key: it for s in subjects for it in s.items}
    subject_of = {s.subject_id: s for s in subjects}
    result = PlanResult(tasks=[])

    # ---- 2. 必要時間（すでに勉強した分を引く）
    remaining = {}
    for it in items.values():
        rest = item_need(it) - it.done_minutes
        remaining[it.key] = rest if rest >= 15 else 0  # 15分未満の残りは「学習済み」とみなす

    # ---- 7. 時間が足りるか確認し、足りなければ削る
    learn_capacity = sum(capacity[d] for d in learn_days)
    review_estimate = 0
    if len(learn_days) >= 3:
        review_estimate = sum(
            REVIEW_MINUTES[it.rating] for it in items.values() if remaining[it.key] > 0 and not it.reviewed
        )
        review_estimate = min(review_estimate, learn_capacity // 4)
    available = learn_capacity - review_estimate
    total_need = sum(remaining.values())
    if total_need > available:
        result.warnings += _cut_to_fit(remaining, items, available)
        excess = sum(remaining.values()) - available
        if excess > 15:  # 15分以内のはみ出しは、余裕の15%で吸収できるので警告しない
            # それでも入らなければ、優先度の高い単元（苦手・理解度が低い・範囲の前）から順に時間を確保し、
            # 入りきらない単元は学習期から外す（直前復習期で「やり残し」として扱う）
            result.shortage_minutes = excess
            budget = available
            priority = sorted(
                (it for it in items.values() if remaining[it.key] > 0),
                key=lambda it: (-RATING_WEIGHT[it.rating], it.mastery or 0, it.key),
            )
            for it in priority:
                if remaining[it.key] <= budget:
                    budget -= remaining[it.key]
                elif budget >= MIN_BLOCK:
                    remaining[it.key] = floor5(budget)  # 途中まででも進めておく
                    budget = 0
                else:
                    remaining[it.key] = 0
                    result.dropped.append(f"{subject_of[it.subject_id].name}「{it.title}」")
            result.warnings.append(
                f"テストまでの時間が約{fmt_minutes(excess)}足りません。"
                "1日の勉強時間を増やすか、範囲を絞ることを検討してください。"
            )
            if result.dropped:
                result.warnings.append(
                    "学習期に入りきらなかった単元（直前復習で優先して扱います）："
                    + "、".join(result.dropped)
                )

    # ---- 4. 学習期：単元を区切りに分け、教科ごとの待ち行列にする
    queues: dict[int, list[_Chunk]] = {}
    for s in subjects:
        q: list[_Chunk] = []
        for it in s.items:
            blocks = split_blocks(remaining[it.key]) if remaining[it.key] > 0 else []
            for i, minutes in enumerate(blocks):
                first_kind = "learn" if it.done_minutes == 0 else "practice"
                q.append(_Chunk(it, minutes, first_kind if i == 0 else "practice", i == len(blocks) - 1))
        if q:
            queues[s.subject_id] = q
    subject_total = {sid: sum(c.minutes for c in q) for sid, q in queues.items()}
    scheduled = {sid: 0 for sid in queues}
    reviews: list[_Review] = []
    unfinished: dict[int, int] = {}

    for idx, d in enumerate(learn_days):
        # 時間に余裕があるときは前半に詰め込まず、残りの量を残りの日数で割って毎日少しずつ進める
        pending = sum(c.minutes for q in queues.values() for c in q) + sum(r.minutes for r in reviews)
        # （これから入る復習の分と、区切りがぴったり入らない分を見込んで 2割増し）
        pace = round5(pending * 1.2 / (len(learn_days) - idx)) + 10
        hard = capacity[d]  # 絶対に超えない上限
        soft = min(hard, max(pace, MIN_BLOCK))  # 今日の目安（少しなら超えてよい）
        used = 0
        todays: list[DraftTask] = []
        subjects_today: list[int] = []

        # 5. 期日が来た復習を先に入れる（短いので、勉強の始めのウォーミングアップに向く）
        last_learn_day = d == learn_days[-1]
        for r in sorted(reviews, key=lambda r: r.due):
            # 学習期の最終日には、2日以上たっていれば期日前の復習も入れておく（直前復習期に持ち越さない）
            ready = r.due <= d or (last_learn_day and (d - r.learned).days >= 2)
            if not ready or used + r.minutes > soft:
                continue
            sid = r.item.subject_id
            if sid not in subjects_today and len(subjects_today) >= MAX_SUBJECTS_PER_DAY:
                continue
            todays.append(DraftTask(d, sid, r.item.key, "review", r.item.title, r.minutes))
            used += r.minutes
            reviews.remove(r)
            if sid not in subjects_today:
                subjects_today.append(sid)

        # 予定より遅れている教科（理想の進み具合との差が大きい教科）を優先する
        def deficit(sid: int) -> float:
            ideal = subject_total[sid] * (idx + 1) / len(learn_days)
            return ideal - scheduled[sid]

        candidates = sorted(
            (sid for sid, q in queues.items() if q),
            key=lambda sid: (deficit(sid), RATING_WEIGHT[subject_of[sid].rating]),
            reverse=True,
        )
        chosen: list[int] = []
        for sid in candidates:
            if len(set(subjects_today) | set(chosen) | {sid}) <= MAX_SUBJECTS_PER_DAY:
                chosen.append(sid)

        # 教科を交互に並べる（同じ教科を続けると集中が切れやすいため）
        full: set[int] = set()
        while soft - used >= 15:
            placed = False
            for sid in chosen:
                q = queues.get(sid)
                if not q or sid in full:
                    continue
                chunk = q[0]
                soft_left, hard_left = soft - used, hard - used
                if chunk.minutes <= hard_left and chunk.minutes <= soft_left + 15:
                    minutes = chunk.minutes
                    q.pop(0)
                    finished = chunk.last
                elif soft_left >= MIN_BLOCK and chunk.minutes - floor5(soft_left) >= 15:
                    # 入りきらない区切りは、今日できる分だけ先に進める
                    minutes = floor5(soft_left)
                    chunk.minutes -= minutes
                    finished = False
                else:
                    full.add(sid)
                    continue
                todays.append(DraftTask(d, sid, chunk.item.key, chunk.kind, chunk.item.title, minutes))
                if chunk.kind == "learn":
                    chunk.kind = "practice"  # 分割した残りは演習として扱う
                used += minutes
                scheduled[sid] += minutes
                placed = True
                if sid not in subjects_today:
                    subjects_today.append(sid)
                if finished and not chunk.item.reviewed:
                    gap = REVIEW_GAP_DAYS[chunk.item.rating]
                    reviews.append(_Review(chunk.item, d, d + timedelta(days=gap), REVIEW_MINUTES[chunk.item.rating]))
            if not placed:
                break

        result.tasks += todays

    for q in queues.values():
        for chunk in q:
            unfinished[chunk.item.key] = unfinished.get(chunk.item.key, 0) + chunk.minutes

    # ---- 6. 直前復習期
    if final_days:
        pool = _final_pool(subjects, unfinished, _dropped_keys(remaining, items))
        placed_minutes = {d: 0 for d in final_days}
        subjects_on = {d: [] for d in final_days}
        missed_unfinished = 0
        for item, minutes, kind in pool:
            # 空きが一番多い日に入れて、直前の数日に均等に散らす
            for d in sorted(final_days, key=lambda d: (placed_minutes[d] - capacity[d], d)):
                room = capacity[d] - placed_minutes[d]
                sid = item.subject_id
                if sid not in subjects_on[d] and len(subjects_on[d]) >= MAX_SUBJECTS_PER_DAY:
                    continue
                use = minutes if minutes <= room else (floor5(room) if room >= 20 else 0)
                if use <= 0:
                    continue
                result.tasks.append(DraftTask(d, sid, item.key, kind, item.title, use))
                placed_minutes[d] += use
                if sid not in subjects_on[d]:
                    subjects_on[d].append(sid)
                break
            else:
                if kind != "final":
                    missed_unfinished += minutes
        if missed_unfinished and not result.shortage_minutes:  # 不足はすでに警告済み
            result.warnings.append(f"やり残した単元のうち約{fmt_minutes(missed_unfinished)}が予定に入りきりませんでした。")
    elif unfinished:
        result.warnings.append(f"約{fmt_minutes(sum(unfinished.values()))}の学習が予定に入りきりませんでした。")

    # 1日の中の並び：復習 → 学習・演習 → 直前復習（作った順を保つ）
    kind_rank = {"review": 0, "learn": 1, "practice": 1, "final": 2}
    result.tasks.sort(key=lambda t: (t.date, kind_rank[t.kind]))
    return result


def _dropped_keys(remaining: dict[int, int], items: dict[int, PlanItem]) -> set[int]:
    """学習期の予定から外した（または学習が済んでいない）単元。"""
    return {k for k, it in items.items() if remaining[k] == 0 and it.done_minutes < item_need(it) - 15}


def _final_pool(
    subjects: list[PlanSubject], unfinished: dict[int, int], dropped: set[int]
) -> list[tuple[PlanItem, int, str]]:
    """直前復習の候補を優先順に並べる。"""
    all_items = [it for s in subjects for it in s.items if not it.final_done]
    pool: list[tuple[PlanItem, int, str]] = []
    seen: set[int] = set()

    def add(it: PlanItem, minutes: int, kind: str) -> None:
        if it.key not in seen:
            seen.add(it.key)
            pool.append((it, minutes, kind))

    # ① 未解決の苦手分野がある単元（多いものから）
    for it in sorted((i for i in all_items if i.weak_points), key=lambda i: -i.weak_points):
        add(it, min(40, FINAL_MINUTES[it.rating] + 10), "final")
    # ①' どの教科も最低1回は直前に見直す（理解度が低い単元を選ぶ）
    for s in subjects:
        if any(it.subject_id == s.subject_id for it, _, _ in pool):
            continue
        candidates = [i for i in s.items if not i.final_done and i.key not in unfinished and i.key not in dropped]
        if candidates:
            it = min(candidates, key=lambda i: (i.mastery if i.mastery is not None else 50, -RATING_WEIGHT[i.rating]))
            add(it, FINAL_MINUTES[it.rating], "final")
    # ② 苦手な単元
    for it in all_items:
        if it.rating == "weak" and it.key not in unfinished and it.key not in dropped:
            add(it, FINAL_MINUTES["weak"], "final")
    # ③ やり残した単元（学習としてもう一度）
    for it in all_items:
        if it.key in unfinished:
            add(it, min(MAX_BLOCK, max(MIN_BLOCK, unfinished[it.key])), "learn")
        elif it.key in dropped:
            add(it, MAX_BLOCK if it.rating != "strong" else 40, "learn")
    # ④ その他（普通 → 得意）
    for rating in ("weak", "normal", "strong"):
        for it in all_items:
            if it.rating == rating:
                add(it, FINAL_MINUTES[rating], "final")
    return pool
