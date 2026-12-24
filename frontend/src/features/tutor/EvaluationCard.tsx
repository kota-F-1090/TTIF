/**
 * 先生モード・添削モードの評価カード。
 * 点数だけでなく「どの主張が正しく、どれが誤りか」を1つずつ見せる。
 * 何が記録されたか（理解度の変化・苦手分野）も表示し、AIの評価であることを明示する。
 */
import type { Claim, Evaluation } from '../../api/tutor'
import s from './tutor.module.css'

const CONFIDENCE_LABEL = { high: '高', medium: '中', low: '低' } as const

const VERDICT = {
  correct: { mark: '○', label: '正しい', cls: s.vCorrect },
  incorrect: { mark: '×', label: '誤り', cls: s.vIncorrect },
  unclear: { mark: '？', label: 'あいまい', cls: s.vUnclear },
} as const

function scoreTone(score: number) {
  if (score >= 80) return { label: 'よく理解できています', cls: s.toneGood }
  if (score >= 60) return { label: 'おおむね理解できています', cls: s.toneOk }
  if (score >= 40) return { label: 'もう少し', cls: s.toneMid }
  return { label: '一緒に見直そう', cls: s.toneLow }
}

export function EvaluatingCard() {
  return (
    <div className={`${s.evalCard} ${s.evalPending}`}>
      <span className={s.pulseDot} />
      説明を1つずつチェックしています…（20〜30秒ほどかかります）
    </div>
  )
}

export function EvaluationCard({ evaluation }: { evaluation: Evaluation }) {
  if (evaluation.error) {
    return <div className={`${s.evalCard} ${s.evalMuted}`}>{evaluation.error}</div>
  }
  if (!evaluation.evaluable) {
    return (
      <div className={`${s.evalCard} ${s.evalMuted}`}>
        説明や解答を書いてくれると、内容をチェックして理解度を記録します。
      </div>
    )
  }

  const score = evaluation.score ?? 0
  const tone = scoreTone(score)
  const r = evaluation.result

  return (
    <div className={s.evalCard}>
      <div className={s.evalHead}>
        <div className={`${s.score} ${tone.cls}`} style={{ ['--p' as string]: `${score}%` }}>
          <span>{score}</span>
        </div>
        <div>
          <p className={s.evalTitle}>理解度チェック：{tone.label}</p>
          <p className={s.evalSub}>
            AIによる判定です（判定の確かさ：{CONFIDENCE_LABEL[evaluation.confidence ?? 'medium']}）
          </p>
        </div>
      </div>

      {evaluation.claims && evaluation.claims.length > 0 && (
        <ul className={s.claims}>
          {evaluation.claims.map((c, i) => (
            <ClaimRow key={i} claim={c} />
          ))}
        </ul>
      )}

      {evaluation.missing_points && evaluation.missing_points.length > 0 && (
        <div className={s.evalSection}>
          <p className={`${s.evalLabel} ${s.label_mid}`}>足りない点</p>
          <ul>
            {evaluation.missing_points.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </div>
      )}

      {(r || evaluation.model_note) && (
        <div className={s.evalFooter}>
          {r && r.mastery_after !== null && (
            <span>
              単元の理解度 {r.mastery_before === null ? '未測定' : Math.round(r.mastery_before)} →{' '}
              <b>{Math.round(r.mastery_after)}</b>
            </span>
          )}
          {r && r.new_weak_points.length > 0 && <span>苦手として記録：{r.new_weak_points.length}件</span>}
          {r && r.repeated_weak_points.length > 0 && <span>くり返しの間違い：{r.repeated_weak_points.length}件</span>}
          {r && r.resolved_weak_points.length > 0 && (
            <span className={s.resolved}>克服した苦手：{r.resolved_weak_points.length}件</span>
          )}
          {r?.note && <span className={s.evalNote}>{r.note}</span>}
          {evaluation.model_note && <span className={s.evalNote}>{evaluation.model_note}</span>}
        </div>
      )}
    </div>
  )
}

function ClaimRow({ claim }: { claim: Claim }) {
  const v = VERDICT[claim.verdict]
  return (
    <li className={s.claim}>
      <span className={`${s.verdict} ${v.cls}`} aria-label={v.label}>
        {v.mark}
      </span>
      <div className={s.claimBody}>
        <span>{claim.statement}</span>
        {claim.verdict !== 'correct' && claim.correction && (
          <span className={s.correction}>→ {claim.correction}</span>
        )}
      </div>
    </li>
  )
}
