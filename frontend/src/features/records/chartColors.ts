/**
 * グラフ用の教科の色。
 *
 * 教科バッジの淡い色はグラフの棒には薄すぎて見分けにくいので、同じ色味の濃い色を使う。
 * 色は「教科の色」に結びつけ（順位で塗り替えない）、積み上げの並びもこの順に固定する。
 * この並びで、隣どうしの色が色覚の違いがあっても見分けられることを検証済み
 * （dataviz の validate_palette.js：CVD ΔE 15.4 以上、通常視覚 ΔE 21.8 以上）。
 * 淡い色は白地とのコントラストが 3:1 未満なので、凡例・ツールチップ・表で必ず数値と教科名も示す。
 */
import type { SubjectColor } from '../../api/types'

export const CHART_COLOR_ORDER: SubjectColor[] = ['pink', 'lavender', 'mint', 'sky', 'peach', 'lemon']

export const CHART_COLOR: Record<SubjectColor, string> = {
  pink: '#ee7fac',
  lavender: '#6a4ce2',
  mint: '#00b894',
  sky: '#257de0',
  peach: '#ec4647',
  lemon: '#f2a600',
}

export const NO_SUBJECT_COLOR = '#a39fab'
