/**
 * AI家庭教師の学習モード（画面表示用の定義）。
 * AI へのプロンプト本体はサーバー側（backend/app/prompts）に置く。
 * モードを増やすときは、こことサーバー側の両方に1件ずつ追加する。
 */

export type TutorMode = 'question' | 'explain' | 'review' | 'teach' | 'hint' | 'drill'

export interface ModeInfo {
  id: TutorMode
  label: string
  short: string
  description: string
  placeholder: string
  guide: string[]
}

export const TUTOR_MODES: ModeInfo[] = [
  {
    id: 'question',
    label: '質問',
    short: '分からないことを聞く',
    description: '分からない問題や用語を質問できます。結論 → 理由 → 例の順で答えます。',
    placeholder: '例：「慣性の法則」ってどういう意味？',
    guide: ['分からない用語や問題をそのまま書いてOK', '問題文は省略せずに貼ると正確に答えられます'],
  },
  {
    id: 'explain',
    label: '解説',
    short: '基礎から順番に',
    description: '前提知識から一歩ずつ説明します。途中で理解できているか確認しながら進めます。',
    placeholder: '例：二次関数の頂点の求め方を基礎から教えて',
    guide: ['知りたい単元を伝えると、前提知識から順に説明します', '「もっと簡単に」「例を出して」と頼むこともできます'],
  },
  {
    id: 'review',
    label: '添削',
    short: '解答をチェック',
    description: 'あなたの解答や説明を確認し、正しい点・誤り・足りない点を指摘します。',
    placeholder: '問題文と自分の解答を貼ってください',
    guide: ['「問題」と「自分の解答」をセットで送ってください', '見つかった間違いは苦手分野として記録されます'],
  },
  {
    id: 'teach',
    label: '先生',
    short: 'あなたがAIに教える',
    description: 'あなたが先生役です。学んだ内容をAIに説明すると、理解度を評価して追加の質問をします。',
    placeholder: '例：光合成とは、植物が…（自分の言葉で説明してみよう）',
    guide: [
      '教科書を見ずに、自分の言葉で説明してみましょう',
      'AIが正しい点・誤り・補足を伝え、確認の質問をします',
      '評価は単元ごとの理解度として記録されます',
    ],
  },
  {
    id: 'hint',
    label: 'ヒント',
    short: '答えは言わずに導く',
    description: 'すぐに答えを教えず、段階的にヒントを出します。自力で解く力をつけたいときに。',
    placeholder: '解きたい問題を貼ってください',
    guide: ['ヒントは3段階。必要な分だけ出せます', 'どうしても解けないときは解答を表示できます'],
  },
  {
    id: 'drill',
    label: '出題',
    short: 'AIが問題を出して採点',
    description: 'AIが問題を出し、あなたの答えを採点します。正解はすぐには見せず、ヒントで自力の正解へ導きます。',
    placeholder: '例：二次方程式の練習をしたい（問題が出たら答えを入力）',
    guide: [
      '学びたい内容を送ると問題が出ます。教科・単元を選ぶと理解度が記録されます',
      '答えは数字や文章でそのまま入力。「分からない」と送るとヒントが出ます',
      '問題ごとに点数をつけ、間違えたところは苦手分野に記録します',
    ],
  },
]

export const MODE_BY_ID = Object.fromEntries(TUTOR_MODES.map((m) => [m.id, m])) as Record<TutorMode, ModeInfo>
