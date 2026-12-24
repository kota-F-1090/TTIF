/** 予定1件のカード。完了チェック・タイマーで始める・AIに聞く・スキップができる。 */
import { useNavigate } from 'react-router-dom'
import { TASK_KIND_LABEL, type PlanTask, type TaskStatus } from '../../api/schedule'
import type { Subject } from '../../api/types'
import { ChatIcon, SparkleIcon, TimerIcon } from '../../components/icons'
import { SubjectBadge } from '../../components/ui'
import type { TutorMode } from '../tutor/modes'
import st from './schedule.module.css'

// 予定の種類に合うAI先生のモード
const TUTOR_MODE: Record<PlanTask['kind'], TutorMode> = {
  learn: 'explain',
  practice: 'hint',
  review: 'teach',
  final: 'teach',
}
const TUTOR_DRAFT: Record<PlanTask['kind'], (t: string) => string> = {
  learn: (t) => `「${t}」の大事なポイントを教えてください。`,
  practice: (t) => `「${t}」の問題でつまずいています。`,
  review: (t) => `「${t}」について、私が説明します。\n`,
  final: (t) => `「${t}」について、私が説明します。\n`,
}

export function TaskCard({
  task,
  subject,
  editable,
  onStatus,
}: {
  task: PlanTask
  subject: Subject | undefined
  editable: boolean
  onStatus: (task: PlanTask, status: TaskStatus) => void
}) {
  const navigate = useNavigate()
  const done = task.status === 'done'
  const skipped = task.status === 'skipped'

  const askAI = () =>
    navigate('/tutor', {
      state: {
        subjectId: task.subject_id,
        unitId: task.unit_id ?? undefined,
        mode: TUTOR_MODE[task.kind],
        draft: TUTOR_DRAFT[task.kind](task.title),
      },
    })

  const startTimer = () =>
    navigate('/timer', {
      state: { taskId: task.id, subjectId: task.subject_id, minutes: task.planned_minutes, title: task.title },
    })

  return (
    <li className={`${st.task} ${done ? st.taskDone : ''} ${skipped ? st.taskSkipped : ''}`}>
      <button
        type="button"
        className={`${st.check} ${done ? st.checkOn : ''}`}
        onClick={() => onStatus(task, done ? 'todo' : 'done')}
        disabled={!editable && !done}
        aria-label={done ? `「${task.title}」を未完了に戻す` : `「${task.title}」を完了にする`}
        aria-pressed={done}
      >
        {done && (
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" aria-hidden="true">
            <path d="M5 12.5 10 17l9-10" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
      </button>

      <div className={st.taskBody}>
        <div className={st.taskHead}>
          {subject && <SubjectBadge name={subject.name} color={subject.color} />}
          <span className={`${st.kind} ${st[`kind_${task.kind}`]}`}>{TASK_KIND_LABEL[task.kind]}</span>
          <span className={st.taskTitle}>{task.title}</span>
          <span className={st.minutes}>{task.planned_minutes}分</span>
        </div>
        <p className={st.detail}>
          {task.detail_source === 'ai' && (
            <span className={st.aiMark} title="AIが書いた学習内容">
              <SparkleIcon size={12} />
            </span>
          )}
          {task.detail}
        </p>
        {task.carried_over && <p className={st.carried}>できなかったため、この分は後の日に組み直しました</p>}
        {skipped && !task.carried_over && <p className={st.carried}>スキップしました</p>}

        {editable && !done && !skipped && (
          <div className={st.taskActions}>
            <button type="button" className={st.actionBtn} onClick={startTimer}>
              <TimerIcon size={14} />
              始める
            </button>
            <button type="button" className={st.actionBtn} onClick={askAI}>
              <ChatIcon size={14} />
              AIに聞く
            </button>
            <button type="button" className={`${st.actionBtn} ${st.actionGhost}`} onClick={() => onStatus(task, 'skipped')}>
              スキップ
            </button>
          </div>
        )}
        {editable && skipped && !task.carried_over && (
          <div className={st.taskActions}>
            <button type="button" className={`${st.actionBtn} ${st.actionGhost}`} onClick={() => onStatus(task, 'todo')}>
              元に戻す
            </button>
          </div>
        )}
      </div>
    </li>
  )
}
