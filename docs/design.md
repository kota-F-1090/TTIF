# TTIF システム設計書（STEP 2）

ローカルLLM搭載のAI学習支援アプリ「TTIF」の設計をまとめる。
この文書は実装の地図であり、実装中に設計を変えたら必ずここも更新する。

---

## 0. 決定事項

| 項目 | 決定 |
|---|---|
| フロントエンド | React + Vite + TypeScript |
| バックエンド | FastAPI（Python 3.11）+ SQLite |
| LLM | Ollama / 会話・解説は`gemma3:4b`、正誤判定は`qwen3.5:4b`（どちらも設定で変更可。判定精度の比較は`scripts/eval_benchmark.py`） |
| 計画生成 | アルゴリズム（時間配分）＋AI（学習内容の文章） |
| DBの場所 | `%LOCALAPPDATA%\TTIF\ttif.db`（OneDriveの外） |
| スマホ利用 | 標準はPCからのみ接続（127.0.0.1）。起動オプション`--lan`で同じWi-Fiにも公開 |
| 利用者 | 1人・ログインなし（将来は`user_id`を追加して複数人に対応） |

---

## 1. 全体構成

```mermaid
flowchart LR
  subgraph Browser["ブラウザ（PC / スマホ）"]
    UI["React + Vite + TypeScript"]
  end
  subgraph Backend["FastAPI（Python）"]
    R["routers<br/>APIの入口"]
    S["services<br/>業務ロジック"]
    L["LLMクライアント層"]
    RET["Retriever<br/>（将来RAG）"]
  end
  DB[("SQLite")]
  OL["Ollama<br/>gemma3:4b"]

  UI -- "HTTP / JSON・ストリーミング" --> R
  R --> S
  S --> DB
  S --> L --> OL
  S -.-> RET
```

| 層 | 役割 | ここに書かないもの |
|---|---|---|
| frontend | 表示と操作。サーバーから受け取ったデータを見せる | 計画アルゴリズムやプロンプト |
| routers | URLを受け取り、入力チェックしてservicesを呼ぶ | 業務ロジック |
| services | 家庭教師・計画・集計などの本体 | SQLの細部やHTTPの都合 |
| LLMクライアント層 | Ollamaとの通信。モデル差し替えの唯一の窓口 | 教育的な判断 |
| SQLite | すべての永続データ | — |

**責任分離のねらい**：モデルをgemma3からqwenへ変える、Ollamaから別のサーバーへ変える、RAGを足す、といった変更が1つのファイル・1つの層の修正で済むようにする。

---

## 2. ディレクトリ構成

```
TTIF/
├─ backend/
│  ├─ app/
│  │  ├─ main.py               # FastAPIの起動・ルーター登録
│  │  ├─ config.py             # 設定（モデル名・DBパス・OllamaのURL）
│  │  ├─ db.py                 # DB接続
│  │  ├─ models/               # テーブル定義（SQLAlchemy）
│  │  ├─ schemas/              # APIの入出力の型（Pydantic）
│  │  ├─ routers/              # tutor / schedule / study（タイマーの記録と集計） / subjects / settings
│  │  ├─ services/
│  │  │  ├─ llm/               # LLMClient（抽象）・OllamaClient・出力フィルタ
│  │  │  ├─ tutor/             # モード定義・文脈組み立て・評価・記憶
│  │  │  ├─ learner/           # 理解度・苦手分野の更新
│  │  │  ├─ schedule/          # 計画アルゴリズム・AIによる内容記述
│  │  │  ├─ study/             # 勉強時間の集計（stats.py）
│  │  │  └─ retrieval/         # Retriever抽象（今は空実装、将来RAG）
│  │  └─ prompts/              # プロンプト本文（.md）。コードから分離
│  └─ tests/
├─ frontend/
│  └─ src/
│     ├─ api/                  # サーバー呼び出しを1か所に集約
│     ├─ pages/                # Home / Tutor / Schedule / Timer / Records / Settings
│     ├─ components/           # ボタン・カード・チャット吹き出しなど
│     ├─ hooks/                # useTimer / useChatStream など
│     └─ styles/               # 色・余白などのデザイントークン
└─ docs/
```

---

## 3. 画面構成と画面遷移

```mermaid
flowchart TB
  Home["ホーム<br/>今日の予定・今日の勉強時間<br/>テストまで残り◯日・AIへ質問"]
  Tutor["AI家庭教師<br/>チャット・モード切替<br/>教科/単元・履歴"]
  Schedule["学習スケジュール<br/>テスト登録・計画生成<br/>日別予定・再計画"]
  Timer["タイマー<br/>教科選択・プリセット<br/>一時停止/再開"]
  Records["学習記録<br/>日別・週別・教科別"]
  Settings["設定<br/>教科管理・AIモデル"]

  Home --> Tutor & Schedule & Timer & Records
  Schedule -- "この予定を始める" --> Timer
  Schedule -- "この範囲をAIに聞く" --> Tutor
  Timer -- "終了→記録" --> Records
  Tutor -- "苦手を記録" --> Schedule
```

- **ナビゲーション**：スマホは画面下のタブバー（ホーム／AI先生／計画／タイマー／記録）。PCは左のサイドバー。設定はヘッダーのアイコンから。
- **画面をまたぐ導線**：予定カードの「始める」でタイマーへ教科と予定を引き継ぐ。「AIに聞く」で家庭教師へ教科と単元を引き継ぐ。

### デザイントークン（予定）
| 用途 | 色 |
|---|---|
| メイン（パステルピンク） | `#F4A7B9` |
| サブ（ラベンダー） | `#B9A7F4` |
| 背景 | `#FFFFFF` / `#FAF8FC` |
| 淡いグレー（枠線・補助文字） | `#ECEAF0` / `#8A8494` |
| 本文 | `#3A3542`（真っ黒にせず柔らかく、コントラストは確保） |

角丸は大きめ（12〜20px）、影は薄く、余白は8pxの倍数で統一する。フォントは「Noto Sans JP」を想定。

---

## 4. データベース設計

```mermaid
erDiagram
  subjects ||--o{ units : has
  subjects ||--o{ conversations : about
  units ||--o{ mastery_events : records
  units ||--o{ weak_points : has
  conversations ||--o{ messages : contains
  exams ||--o{ exam_subjects : covers
  exam_subjects ||--o{ scope_items : splits
  exams ||--o{ plan_tasks : schedules
  plan_tasks ||--o{ study_sessions : tracked_by
  subjects ||--o{ study_sessions : for
```

| テーブル | 主な列 | 説明 |
|---|---|---|
| `subjects` | id, name, color | 教科 |
| `units` | id, subject_id, name, **mastery**(0〜100), self_rating | 単元。理解度の「現在値」を持つ |
| `mastery_events` | id, unit_id, source, score, note, created_at | 理解度が変化した理由の履歴（先生モード・添削・自己申告） |
| `weak_points` | id, subject_id, unit_id, description, source_message_id, times_seen, status(open/resolved) | 苦手分野と間違えた内容 |
| `conversations` | id, title, mode, subject_id, unit_id, **summary**, updated_at | 会話の単位。summaryは長い会話の要約 |
| `messages` | id, conversation_id, role, content, mode, **meta**(JSON), created_at | 発言。metaに評価結果やヒント段階を入れる |
| `exams` | id, name, exam_date, daily_minutes | テスト |
| `exam_subjects` | id, exam_id, subject_id, scope_text, self_rating | テストごとの教科・範囲・理解度 |
| `scope_items` | id, exam_subject_id, unit_id, title, order | 範囲を単元ごとに分けたもの（計画の最小単位） |
| `plan_tasks` | id, exam_id, date, subject_id, scope_item_id, kind, title, detail, planned_minutes, actual_minutes, status | 日ごとの予定。kind = 学習 / 演習 / 復習 / 直前復習 |
| `study_sessions` | id, subject_id, plan_task_id, started_at, ended_at, study_date, planned_seconds, actual_seconds, task_minutes_added | タイマーの記録。`study_date`は開始時刻を端末の日付にしたもの（集計用）。`task_minutes_added`は予定に足した分数（記録を消すときに引き戻す） |
| `settings` | key, value | モデル名など |

**設計のポイント**
- 理解度は「現在値（`units.mastery`）」と「変化の履歴（`mastery_events`）」に分けて持つ。現在値はすぐに使え、履歴は将来の「苦手分野の分析」にそのまま使える。
- 会話ごとにモード・教科・単元を持たせるので、「数学の二次関数の会話」を後から絞り込んで探せる。
- **DBファイルの置き場所**：TTIFフォルダはOneDriveで同期されている。SQLiteのファイルは同期と衝突すると壊れることがあるため、`%LOCALAPPDATA%\TTIF\ttif.db` に置くのを標準にする（`config.py` で変更可能）。

---

## 5. LLMとの接続

### 5-1. LLMクライアント層

```python
class LLMClient(Protocol):
    async def chat_stream(self, messages, *, temperature) -> AsyncIterator[str]: ...
    async def chat_json(self, messages, *, schema) -> dict: ...  # 構造化出力
```

- 実装は`OllamaClient`（`POST /api/chat`）。モデル名とURLは設定から読む。
- **ストリーミング**：Ollama → FastAPI → ブラウザへ、生成された文字を少しずつ流す（Server-Sent Events）。約10 tok/sの速度でも、待たされている感じを減らせる。
- **構造化出力**：評価や計画の文章は、Ollamaの`format`にJSON Schemaを渡して形を固定する。受け取ったらPydanticでも検証し、壊れていたら1回だけ再試行する。それでもだめなら**評価をデータに反映しない**（間違った評価で理解度を上書きしないため）。
- **出力フィルタ**：`<think>…</think>`などの思考部分を取り除く（qwen系に切り替えたときの対策）。
- `keep_alive`でモデルをメモリに残し、最初の1回にかかる約8秒の読み込みを2回目以降は省く。
- エラー処理：Ollamaが起動していない、モデルがない、タイムアウトの3つを区別し、画面に「Ollamaを起動してください」のように具体的に表示する。

### 5-2. 文脈の組み立て（家庭教師の「頭脳」）

LLMは記憶を持たないため、毎回、次の材料を組み立てて渡す。ここがTTIFを「ただのチャット」から「専属家庭教師」にする部分。

```
[system]
 ① 家庭教師としての基本方針（正確さ・根拠・断定しすぎない）
 ② 現在のモードの指示（質問／解説／添削／先生／ヒント）
 ③ 学習者プロフィール
    - 教科・単元、理解度（初級／標準／発展）
    - この単元の未解決の苦手（最大3件）
 ④ これまでの会話の要約（長い会話のみ）
 ⑤ 参考資料（将来RAG。今は空）
[過去の発言（直近N往復）]
[今回のユーザー発言]
```

- **説明レベルの調整**：理解度0〜39は「初級（例えを多く、用語は必ず言い換える）」、40〜74は「標準」、75以上は「発展（理由や応用まで）」。
- **長い会話**：入力が上限（`num_ctx` = 8192トークン）に近づいたら、古い部分を要約して`conversations.summary`に保存し、直近だけを残す。
- **根拠と不確実性**：方針として「理由を示す」「自信がない内容は『確認してね』と明示する」「数値や年号は教科書で確認するよう促す」を入れる。画面にも「AIの回答は間違うことがあります」と常に表示する。

### 5-3. 5つの学習モード

| モード | AIのふるまい | 温度 | 記録されるもの |
|---|---|---|---|
| 質問 | 結論→理由→例の順で答える | 0.5 | — |
| 解説 | 前提知識から段階的に説明し、途中で理解を確認する | 0.6 | — |
| 添削 | 正しい点→誤り→不足→改善例の順で指摘する | 0.3 | 誤り → 苦手分野 |
| **先生** | 下の流れで説明を評価する | 0.3 | 理解度・苦手分野 |
| ヒント | 答えを言わずに段階的なヒントを出す（第1段階→第2段階→第3段階→解答） | 0.5 | 何段階目で解けたか |

### 5-4. 先生モードの流れ（最重要）

（STEP 4 の実験結果を受けて「判定 → 解説」の順に変更した）

```mermaid
sequenceDiagram
  participant U as ユーザー
  participant API as FastAPI
  participant J as 判定モデル（qwen3.5:4b）
  participant W as 解説モデル（gemma3:4b）
  participant DB as SQLite
  U->>API: 「◯◯とは〜です」と説明
  API->>J: ①主張ごとに正誤判定（JSON固定）
  J-->>API: claims[{statement, verdict, correction}], missing, confidence
  API->>API: 検証・矛盾の修正・点数をプログラムで計算
  API-->>U: 評価カード（○×つき）を先に表示
  API->>W: ②判定結果を「事前チェック」として渡し、解説を生成
  W-->>U: 伝わったこと / 気になったところ / 補足 / 確認の質問（ストリーミング）
  API->>DB: 解説まで完了したら、理解度を更新・誤りを苦手分野に記録
  U->>API: 確認の質問に回答 → 再評価で理解度が上がる
```

- **判定を先にする理由**：最初は「解説 → 評価」の順だったが、実験で解説と評価が食い違った（誤りをほめる等）。判定結果を解説モデルに渡すと、解説が判定に沿うようになる。
- **主張ごとに判定させる理由**：小さなモデルに「全体で何点？」と聞くと判断がぶれる。主張に分けて ○/×/？ を付けさせ、点数はプログラムで計算する（正しい主張の割合 − 足りない点×5）。
- **JSON の項目の順番**：LLM は前から順に書くので、claims（中身の検討）を先に、全体の判断を後に置く。「評価できるか？」を先頭に置いたときは、中身を見る前に「評価できない」と答えてしまった。
- **出力形式（JSON Schema）は平らにする**：Pydantic が作る `$ref` 付きの形をそのまま渡すと出力が崩れたため、展開してから渡す（`simplify_schema`）。
- **AI の出力を検証する**：形式・値の範囲を Pydantic で確認、存在しない苦手 id は無視、「誤り」なのに訂正文が主張と同じものは「正しい」に直す。判定に失敗したら解説モデルに「判定できなかった」と伝え、安易に「間違いなし」と言わせない。
- **判定モデルは設定で選べる**：`scripts/eval_benchmark.py` で、正解つきの例題に対する精度を測って選ぶ。
- **理解度の更新は少しずつ**：`新しい理解度 = 現在の理解度 × 0.6 + 今回のスコア × 0.4`。1回の評価で極端に上下しないようにする。`confidence`が低い評価は半分の重みにし、苦手分野にも記録しない。
- 誤りの主張は`weak_points`に記録する。似た内容（文字列の類似度0.6以上）が繰り返されたら`times_seen`を増やし、後の説明で正しく理解できたと判定されたら`resolved`（解決済み）にする。

---

## 6. 学習スケジュール（アルゴリズム＋AI）

### 6-1. 入力
テスト名・テスト日・1日に使える時間。教科ごとに範囲（1行に1単元）と自己評価（得意・普通・苦手）。

### 6-2. 計画アルゴリズム（`services/schedule/planner.py`。LLMは使わない）
1. **使える時間**：今日からテスト前日までの各日について、`1日の時間 × 0.85`を上限にする（5分単位）。15%は余裕として残し、過密な計画にしない。テスト前日はさらに0.6倍にして軽めにする。
2. **単元ごとの必要時間**：`60分 × 重み`。重みは苦手1.5、普通1.0、得意0.7。AI家庭教師で測った理解度が40未満なら1.25倍、75以上なら0.7倍にする。未解決の苦手分野1件につき10分を足す（最大2件）。単元の自己評価が「普通」以外なら、教科の評価よりそちらを優先する。
3. **期間を分ける**：最後の約20%（2〜4日なら1日、5日以上なら最大3日）を「直前復習期」、それより前を「学習期」とする。1日しかなければ学習だけにする。
4. **学習期**：
   - 必要時間を25〜50分の区切りに分ける。最初の区切りは「学習」、残りは「演習」。
   - 毎日、理想の進み具合より遅れている教科から選ぶ（1日3教科まで）。選んだ教科を交互に並べる。
   - **時間に余裕があるときは前半に詰め込まない**：その日の目安は `残りの量 × 1.2 ÷ 残りの日数 + 10分`。区切りが少しはみ出すときは、上限の範囲で目安を超えてもよい。
5. **間隔をあけた復習**：単元を学び終えた2日後（苦手）または3日後に、10〜15分の復習を入れる。学習期の最終日には、学んでから2日以上たっていれば期日前でも入れる。
6. **直前復習期**：①未解決の苦手分野がある単元 → ①' まだ入っていない教科を1単元ずつ（どの教科も最低1回は見直す） → ②苦手な単元 → ③やり残した単元 → ④その他、の順に、空きが一番多い日へ入れていく。
7. **時間が足りない場合**：得意 → 普通 → 苦手 の順に、元の時間の60% / 75% / 85% まで短くする。それでも足りなければ、優先度（苦手・理解度が低い・範囲の前の方）の高い単元から時間を確保し、入らない単元は学習期から外して「◯時間不足」と警告する。15分以内のはみ出しは余裕の15%で吸収できるので警告しない。

### 6-3. 計画の自動修正（`services/schedule/service.py`）
- 完了・スキップ・途中まで進めた予定はそのまま残す（記録として）。
- 過去の日の未完了の予定は「繰り越し」にして、その単元の残り時間を今日以降に組み直す。画面には「終わっていない予定が◯件あります」と表示し、ボタン1つで組み直せる。
- テスト日・1日の時間を変えたときも、自動で組み直す。
- 組み直しで消える予定に AI が書いた内容があれば、同じ単元・同じ種類の新しい予定で使い回す（AI を待つ時間を減らすため）。
- タイマーの記録から、実際に勉強した時間を自動で予定に反映する（7章）。

### 6-4. AIの役割（`services/schedule/content_writer.py`）
アルゴリズムが決めた「日付・教科・単元・種類・時間・説明レベル・以前のつまずき」を受け取り、AIは「具体的な学習内容」（例：頂点の座標を求める問題を5問解き、計算ミスがないか確認する）だけを1日分ずつJSONで書く。
- 最初は必ず定型文で埋めておくので、**AIが失敗したり遅すぎたりしても計画は完成する**。LLMがなくてもスケジュール機能は動く。
- 1日分に数十秒かかるため、書けた日から順に画面へ届ける（SSE）。一度に書くのは7日分まで。途中で画面を閉じても、書けた日の分は保存されている。
- AI の出力は番号の範囲・文字数（10〜160字）を確かめ、だめなものは定型文のまま残す。教材が分からないので、ページ番号や教材名は書かないよう指示している。
- 範囲の各行は教科の「単元」として登録する。AI家庭教師の理解度・苦手分野と計画がつながる。

---
## 7. タイマーと学習記録

### 7-1. タイマー（`features/timer/TimerContext.tsx`）
- **経過時間は開始時刻との差から計算する**。「1秒ごとに1を足す」方式だと、ブラウザのタブが裏に回ったときに処理が間引かれて時間がずれる。
  `経過 = 一時停止までの合計 + (今 − 再開した時刻)`。この状態を`localStorage`（`ttif.timer.v1`）に保存するので、再読み込みしてもタイマーは続く。別のタブで操作しても`storage`イベントで揃う。
- タイマーはアプリ全体で1つ（React の Context）。画面を移っても止まらず、サイドバー（スマホは上部）に**ミニタイマー**が出る。タブのタイトルにも残り時間を表示する。
- 教科を選び、25／50／60分または好きな分数で始める。一時停止・再開・終了・**5分延長**ができる。
- 設定時間に達したら、ブラウザ通知（Notification API）と音（Web Audio のチャイム）で1回だけ知らせる。**止めずに超過時間を数え続ける**（キリのいいところまで続けられるように）。
- 計画の予定カードの「始める」から開くと、教科・予定名・予定時間が入った状態になる。

### 7-2. 記録（`routers/study.py`）
- 終了すると「記録する／記録しない／まだ続ける」を選ぶ。1分未満は記録できない。
- 記録は`study_sessions`に保存する。予定から開始した場合は、その予定の実績時間に加算し、「予定を完了にする」を選べば完了にする（予定時間の8割以上やれば最初からチェック）。
- 記録を削除すると、予定に足した分数も引き戻す。
- サーバー側でも、実時間が開始〜終了の幅を超えない・12時間以内・未来の時刻でないことを確かめる。

### 7-3. 集計とグラフ（`services/study/stats.py`、`pages/RecordsPage.tsx`）
- 集計はSQLの`GROUP BY`（日付×教科）でサーバー側で行う。勉強しなかった日・週も0分として返す（グラフに空白の日が出るように）。
- 記録画面：今日／今週（月曜はじまり）／連続日数／合計のタイル。日別（直近14日）・週別（直近8週）は**教科ごとの積み上げ棒グラフ**。グラフにはRechartsを使う。
- 教科別は円グラフではなく**横棒**にした。量の比較は角度より長さの方が正確に読めるため。期間は7日／30日／すべて。
- グラフの色は教科の色に結びつけ（並び順で塗り替えない）、隣どうしが色覚の違いがあっても見分けられることを検証した。淡い色は白地とのコントラストが低いので、凡例・ツールチップ・「表で見る」で教科名と数値も必ず示す。
- 連続日数は、今日まだ勉強していなくても昨日まで続いていれば途切れない。
- ホームの「今日の勉強時間」も同じ集計（`/api/stats/summary`）を使う。

---

## 8. API一覧（主要なもの）

| メソッド | パス | 用途 |
|---|---|---|
| GET/POST/PATCH/DELETE | `/api/subjects`, `/api/subjects/{id}` | 教科の管理 |
| POST/PATCH/DELETE | `/api/subjects/{id}/units`, `/api/units/{id}` | 単元の管理 |
| GET/POST | `/api/conversations` | 会話の一覧と作成（教科・モードで絞り込み） |
| GET/PATCH/DELETE | `/api/conversations/{id}` | 会話の履歴取得・名前の変更・削除 |
| POST | `/api/conversations/{id}/messages` | 発言してAIの返答をストリーミングで受け取る |
| GET | `/api/learner/summary` | 単元ごとの理解度と苦手分野のまとめ |
| GET/PATCH | `/api/weak-points`, `/api/weak-points/{id}` | 苦手分野の一覧と状態の変更（解決済みにするなど） |
| GET/POST | `/api/exams` | テストの一覧と登録（登録と同時に計画を作る） |
| GET/PATCH/DELETE | `/api/exams/{id}` | テストと計画の取得・変更（日程や時間を変えると組み直す）・削除 |
| POST | `/api/exams/{id}/replan` | 計画の自動修正 |
| POST | `/api/exams/{id}/details` | AI が具体的な学習内容を書く（SSE） |
| GET | `/api/plan-tasks` | 今日（指定日）の予定 |
| PATCH | `/api/plan-tasks/{id}` | 予定の完了・スキップ |
| GET/POST | `/api/study-sessions` | タイマーの記録の一覧と保存（予定の実績時間にも加算） |
| DELETE | `/api/study-sessions/{id}` | 記録の削除（予定に足した時間も戻す） |
| GET | `/api/stats/summary` | 今日・今週・連続日数・合計 |
| GET | `/api/stats/daily?days=14`, `/api/stats/weekly?weeks=8`, `/api/stats/subjects?days=30` | 日別・週別・教科別の集計 |
| GET/PUT | `/api/settings`, GET `/api/llm/status` | モデル設定とOllamaの接続確認 |
| GET | `/api/health` | サーバーとDBの動作確認 |

ホーム画面は専用のAPIを作らず、`/api/plan-tasks`・`/api/exams`・`/api/stats/summary`などを組み合わせて表示する。

---

## 9. 将来の拡張への備え

| 将来の機能 | 今回用意しておく受け口 |
|---|---|
| RAG（教材の参照） | `Retriever`抽象と空実装。文脈組み立ての⑤に差し込むだけで使える |
| 小テスト・暗記カード | `weak_points`と`units.mastery`から出題対象を選べる。モードの追加は`modes.py`に1件足すだけ |
| 苦手分野の分析 | `mastery_events`に時系列の履歴が残っている |
| 教材の読み込み | `retrieval/`に取り込み処理を追加する |
| 集中モード | タイマーの状態管理（`TimerContext`）を拡張する |
| AIパートナーの性格設定 | 基本方針のプロンプト①を`settings`から差し替えられる構造にしておく |

---

## 10. 使用ライブラリ

- **backend**：fastapi, uvicorn, sqlalchemy 2.x, pydantic 2.x, httpx（Ollamaとの通信）, pytest
- **frontend**：react, react-router-dom, recharts, vite, typescript
- 依存は最小限にする。UIライブラリは使わず、CSS Modulesとデザイントークンで独自のデザインを作る。
