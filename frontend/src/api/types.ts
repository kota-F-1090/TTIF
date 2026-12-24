/** サーバーの schemas と対応する型。サーバー側を変えたらここも合わせる。 */

export type SelfRating = 'strong' | 'normal' | 'weak'
export type SubjectColor = 'pink' | 'lavender' | 'mint' | 'sky' | 'peach' | 'lemon'

export interface Unit {
  id: number
  subject_id: number
  name: string
  self_rating: SelfRating
  mastery: number | null
}

export interface Subject {
  id: number
  name: string
  color: SubjectColor
  self_rating: SelfRating
  units: Unit[]
}

export interface LLMStatus {
  connected: boolean
  model: string
  model_available: boolean
  eval_model: string
  eval_model_available: boolean
  models: string[]
  error: string | null
}

export interface AppSettings {
  model: string
  eval_model: string
}

export const SELF_RATING_LABEL: Record<SelfRating, string> = {
  strong: '得意',
  normal: '普通',
  weak: '苦手',
}

export const SUBJECT_COLORS: SubjectColor[] = ['pink', 'lavender', 'mint', 'sky', 'peach', 'lemon']

/** 色の名前（読み上げ用） */
export const SUBJECT_COLOR_LABEL: Record<SubjectColor, string> = {
  pink: 'ピンク',
  lavender: 'ラベンダー',
  mint: 'ミント',
  sky: '水色',
  peach: 'ピーチ',
  lemon: 'レモン',
}
