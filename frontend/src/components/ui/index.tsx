/**
 * 共通の UI 部品。どの画面でも同じ見た目・同じふるまいになるよう、ここで定義して使い回す。
 */
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { SubjectColor } from '../../api/types'
import { AlertIcon } from '../icons'
import s from './ui.module.css'

const cx = (...classes: (string | false | undefined | null)[]) => classes.filter(Boolean).join(' ')

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'md' | 'sm' | 'icon'
}

export function Button({ variant = 'primary', size = 'md', className, type = 'button', ...rest }: ButtonProps) {
  return <button type={type} className={cx(s.btn, s[variant], s[size], className)} {...rest} />
}

export function Card({
  title,
  icon,
  action,
  children,
  className,
}: {
  title?: ReactNode
  icon?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cx(s.card, className)}>
      {(title || action) && (
        <header className={s.cardHeader}>
          <h2 className={s.cardTitle}>
            {icon && <span className={s.cardTitleIcon}>{icon}</span>}
            {title}
          </h2>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className={s.pageHeader}>
      <div>
        <h1 className={s.pageTitle}>{title}</h1>
        {subtitle && <p className={s.pageSubtitle}>{subtitle}</p>}
      </div>
      {actions}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  text,
  action,
}: {
  icon: ReactNode
  title: string
  text?: string
  action?: ReactNode
}) {
  return (
    <div className={s.empty}>
      <div className={s.emptyIcon}>{icon}</div>
      <p className={s.emptyTitle}>{title}</p>
      {text && <p className={s.emptyText}>{text}</p>}
      {action && <div className={s.emptyAction}>{action}</div>}
    </div>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'error' | 'warning'; children: ReactNode }) {
  const toneClass = { info: s.noticeInfo, error: s.noticeError, warning: s.noticeWarning }[tone]
  return (
    <div className={cx(s.notice, toneClass)} role={tone === 'error' ? 'alert' : undefined}>
      <AlertIcon size={16} />
      <div>{children}</div>
    </div>
  )
}

export function Loading() {
  return (
    <div className={s.loading} aria-label="読み込み中">
      <div className={s.spinner} />
    </div>
  )
}

export function Badge({
  children,
  bg,
  fg,
  dot,
}: {
  children: ReactNode
  bg: string
  fg: string
  dot?: boolean
}) {
  return (
    <span className={s.badge} style={{ background: bg, color: fg }}>
      {dot && <span className={s.dot} />}
      {children}
    </span>
  )
}

export function SubjectBadge({ name, color }: { name: string; color: SubjectColor }) {
  return (
    <Badge bg={`var(--subject-${color})`} fg={`var(--subject-${color}-fg)`}>
      {name}
    </Badge>
  )
}
