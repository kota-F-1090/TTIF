/**
 * 設定画面：AIモデルの選択と、教科・単元の管理。
 * ここで登録した教科・単元は、AI先生・計画・タイマーのすべてで使われる。
 */
import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { subjectsApi, systemApi } from '../api/endpoints'
import {
  SELF_RATING_LABEL,
  SUBJECT_COLOR_LABEL,
  SUBJECT_COLORS,
  type SelfRating,
  type Subject,
  type SubjectColor,
} from '../api/types'
import { BookIcon, ChevronDownIcon, PlusIcon, SparkleIcon, TrashIcon } from '../components/icons'
import { Button, Card, EmptyState, Loading, Notice, PageHeader, SubjectBadge } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { useLLMStatus } from '../hooks/useLLMStatus'
import s from './pages.module.css'
import st from './SettingsPage.module.css'

const RATINGS: SelfRating[] = ['strong', 'normal', 'weak']

export function SettingsPage() {
  return (
    <>
      <PageHeader title="設定" subtitle="教科とAIの設定" />
      <div className={s.stack}>
        <SubjectsSection />
        <AISection />
      </div>
    </>
  )
}

/* ---------------- AI モデル ---------------- */

function ModelSelect({
  id,
  label,
  help,
  value,
  models,
  onChange,
}: {
  id: string
  label: string
  help: string
  value: string
  models: string[]
  onChange: (v: string) => void
}) {
  return (
    <div className={st.modelField}>
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <select id={id} className="select" value={value} onChange={(e) => onChange(e.target.value)}>
        {!models.includes(value) && <option value={value}>{value}（未導入）</option>}
        {models.map((m) => (
          <option key={m} value={m}>
            {m}
          </option>
        ))}
      </select>
      <p className={st.help}>{help}</p>
    </div>
  )
}

function AISection() {
  const { status, loading, refresh } = useLLMStatus()
  const health = useAsync(() => systemApi.health(), [])
  const [model, setModel] = useState('')
  const [evalModel, setEvalModel] = useState('')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ tone: 'info' | 'error'; text: string } | null>(null)

  useEffect(() => {
    if (status) {
      setModel(status.model)
      setEvalModel(status.eval_model)
    }
  }, [status])

  const changed = !!status && (model !== status.model || evalModel !== status.eval_model)

  const save = async () => {
    setSaving(true)
    setMessage(null)
    try {
      await systemApi.updateSettings({ model, eval_model: evalModel })
      await refresh()
      setMessage({ tone: 'info', text: 'AIモデルの設定を保存しました' })
    } catch (e) {
      setMessage({ tone: 'error', text: errorMessage(e) })
    } finally {
      setSaving(false)
    }
  }

  const missing = status
    ? [
        !status.model_available && status.model,
        !status.eval_model_available && status.eval_model !== status.model && status.eval_model,
      ].filter(Boolean)
    : []

  return (
    <Card
      title="AIモデル"
      icon={<SparkleIcon size={18} />}
      action={
        <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={loading}>
          再確認
        </Button>
      }
    >
      {loading && !status && <Loading />}
      {!loading && !status && (
        <Notice tone="error">TTIF のサーバーに接続できません。backend を起動してください。</Notice>
      )}
      {status && (
        <div className={s.stack}>
          {!status.connected && <Notice tone="error">{status.error}</Notice>}
          {status.connected && missing.length > 0 && (
            <Notice tone="warning">
              {missing.map((m) => `「${m}」`).join('・')}がインストールされていません。ターミナルで{' '}
              <code>ollama pull {missing[0]}</code> を実行するか、下から別のモデルを選んでください。
            </Notice>
          )}
          {status.connected && (
            <>
              <div className={st.modelGrid}>
                <ModelSelect
                  id="model"
                  label="会話・解説を書くモデル"
                  help="おすすめ：gemma3:4b（日本語が自然で、応答が速め）"
                  value={model}
                  models={status.models}
                  onChange={setModel}
                />
                <ModelSelect
                  id="eval-model"
                  label="正誤判定のモデル（先生・添削モード）"
                  help="おすすめ：qwen3.5:4b（例題12問で11問正解。gemma3:4b は8問で、誤りを正しいと判定することがあった）"
                  value={evalModel}
                  models={status.models}
                  onChange={setEvalModel}
                />
              </div>
              <div>
                <Button onClick={save} disabled={saving || !changed}>
                  {saving ? '保存中…' : '保存'}
                </Button>
              </div>
            </>
          )}
          {message && <Notice tone={message.tone}>{message.text}</Notice>}
        </div>
      )}
      {health.data && <p className={st.dbPath}>データの保存場所：{health.data.db_path}</p>}
    </Card>
  )
}

/* ---------------- 教科・単元 ---------------- */

function SubjectsSection() {
  const { data: subjects, setData, loading, error, reload } = useAsync(() => subjectsApi.list(), [])
  const [name, setName] = useState('')
  const [color, setColor] = useState<SubjectColor>('pink')
  const [formError, setFormError] = useState<string | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)

  // 一部だけ変わった教科を一覧に反映する（全件読み直さずに済む）
  const replace = (updated: Subject) => setData((list) => list?.map((x) => (x.id === updated.id ? updated : x)) ?? null)

  const add = async () => {
    if (!name.trim()) return
    setFormError(null)
    try {
      const created = await subjectsApi.create({ name: name.trim(), color })
      setData((list) => [...(list ?? []), created])
      setName('')
      // 次の教科は別の色を自動で選ぶ
      setColor(SUBJECT_COLORS[(SUBJECT_COLORS.indexOf(color) + 1) % SUBJECT_COLORS.length])
      setOpenId(created.id)
    } catch (e) {
      setFormError(errorMessage(e))
    }
  }

  const remove = async (sub: Subject) => {
    if (!window.confirm(`「${sub.name}」と、その単元をすべて削除します。よろしいですか？`)) return
    try {
      await subjectsApi.remove(sub.id)
      setData((list) => list?.filter((x) => x.id !== sub.id) ?? null)
    } catch (e) {
      setFormError(errorMessage(e))
    }
  }

  return (
    <Card title="教科と単元" icon={<BookIcon size={18} />}>
      <form
        className={st.addForm}
        onSubmit={(e) => {
          e.preventDefault()
          void add()
        }}
      >
        <input
          className="input"
          placeholder="教科名（例：数学、英語、物理）"
          value={name}
          maxLength={30}
          onChange={(e) => setName(e.target.value)}
          aria-label="教科名"
        />
        <div className={st.swatches} role="radiogroup" aria-label="教科の色">
          {SUBJECT_COLORS.map((c) => (
            <button
              key={c}
              type="button"
              role="radio"
              aria-checked={color === c}
              aria-label={SUBJECT_COLOR_LABEL[c]}
              className={`${st.swatch} ${color === c ? st.swatchActive : ''}`}
              style={{ background: `var(--subject-${c})`, borderColor: `var(--subject-${c}-fg)` }}
              onClick={() => setColor(c)}
            />
          ))}
        </div>
        <Button type="submit" disabled={!name.trim()}>
          <PlusIcon size={16} />
          追加
        </Button>
      </form>
      {formError && (
        <div style={{ marginTop: 'var(--sp-3)' }}>
          <Notice tone="error">{formError}</Notice>
        </div>
      )}

      <div className={st.subjectList}>
        {loading && <Loading />}
        {error && (
          <Notice tone="error">
            {error}{' '}
            <button className={st.linkBtn} onClick={() => void reload()}>
              再読み込み
            </button>
          </Notice>
        )}
        {subjects && subjects.length === 0 && (
          <EmptyState
            icon={<BookIcon />}
            title="教科がまだありません"
            text="上の欄から、勉強している教科を追加しましょう。"
          />
        )}
        {subjects?.map((sub) => (
          <SubjectRow
            key={sub.id}
            subject={sub}
            open={openId === sub.id}
            onToggle={() => setOpenId(openId === sub.id ? null : sub.id)}
            onChange={replace}
            onRemove={() => void remove(sub)}
            onError={setFormError}
          />
        ))}
      </div>
    </Card>
  )
}

function SubjectRow({
  subject,
  open,
  onToggle,
  onChange,
  onRemove,
  onError,
}: {
  subject: Subject
  open: boolean
  onToggle: () => void
  onChange: (s: Subject) => void
  onRemove: () => void
  onError: (msg: string) => void
}) {
  const [unitName, setUnitName] = useState('')

  const run = async (fn: () => Promise<void>) => {
    try {
      await fn()
    } catch (e) {
      onError(errorMessage(e))
    }
  }

  const setRating = (rating: SelfRating) =>
    run(async () => onChange(await subjectsApi.update(subject.id, { self_rating: rating })))

  const addUnit = () =>
    run(async () => {
      const unit = await subjectsApi.addUnit(subject.id, { name: unitName.trim() })
      onChange({ ...subject, units: [...subject.units, unit] })
      setUnitName('')
    })

  const setUnitRating = (unitId: number, rating: SelfRating) =>
    run(async () => {
      const unit = await subjectsApi.updateUnit(unitId, { self_rating: rating })
      onChange({ ...subject, units: subject.units.map((u) => (u.id === unitId ? unit : u)) })
    })

  const removeUnit = (unitId: number) =>
    run(async () => {
      await subjectsApi.removeUnit(unitId)
      onChange({ ...subject, units: subject.units.filter((u) => u.id !== unitId) })
    })

  return (
    <div className={`${st.subject} ${open ? st.subjectOpen : ''}`}>
      <div className={st.subjectHead}>
        <button className={st.subjectToggle} onClick={onToggle} aria-expanded={open}>
          <SubjectBadge name={subject.name} color={subject.color} />
          <span className="muted" style={{ fontSize: 'var(--fs-xs)' }}>
            単元 {subject.units.length}
          </span>
          <ChevronDownIcon size={16} className={st.chevron} />
        </button>
        <RatingPicker
          value={subject.self_rating}
          onChange={(r) => void setRating(r)}
          label={`${subject.name}の得意・苦手`}
        />
        <Button variant="danger" size="icon" onClick={onRemove} aria-label={`${subject.name}を削除`}>
          <TrashIcon size={16} />
        </Button>
      </div>

      {open && (
        <div className={st.units}>
          {subject.units.length === 0 && (
            <p className={st.help}>単元を追加すると、AIが単元ごとに理解度を記録します。</p>
          )}
          {subject.units.map((u) => (
            <div key={u.id} className={st.unit}>
              <span className={st.unitName}>{u.name}</span>
              <RatingPicker
                value={u.self_rating}
                onChange={(r) => void setUnitRating(u.id, r)}
                label={`${u.name}の得意・苦手`}
                small
              />
              <Button variant="danger" size="icon" onClick={() => void removeUnit(u.id)} aria-label={`${u.name}を削除`}>
                <TrashIcon size={15} />
              </Button>
            </div>
          ))}
          <form
            className={st.unitForm}
            onSubmit={(e) => {
              e.preventDefault()
              if (unitName.trim()) void addUnit()
            }}
          >
            <input
              className="input"
              placeholder="単元名（例：二次関数）"
              value={unitName}
              maxLength={50}
              onChange={(e) => setUnitName(e.target.value)}
              aria-label="単元名"
            />
            <Button type="submit" variant="secondary" size="sm" disabled={!unitName.trim()}>
              <PlusIcon size={14} />
              単元を追加
            </Button>
          </form>
        </div>
      )}
    </div>
  )
}

function RatingPicker({
  value,
  onChange,
  label,
  small = false,
}: {
  value: SelfRating
  onChange: (r: SelfRating) => void
  label: string
  small?: boolean
}) {
  return (
    <div className={`${st.rating} ${small ? st.ratingSmall : ''}`} role="radiogroup" aria-label={label}>
      {RATINGS.map((r) => (
        <button
          key={r}
          type="button"
          role="radio"
          aria-checked={value === r}
          className={`${st.ratingBtn} ${value === r ? st[`rating_${r}`] : ''}`}
          onClick={() => value !== r && onChange(r)}
        >
          {SELF_RATING_LABEL[r]}
        </button>
      ))}
    </div>
  )
}
