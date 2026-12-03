/**
 * 教科ごとに積み上げた棒グラフ（日別・週別）。Recharts を使う。
 * - 色は教科に結びつく（chartColors.ts）
 * - 凡例は常に表示し、ホバーで日ごとの内訳を出す
 * - 「表で見る」で同じデータを表でも確認できる（色だけに頼らないため）
 */
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { SubjectMinutes } from '../../api/study'
import type { Subject } from '../../api/types'
import { CHART_COLOR, CHART_COLOR_ORDER, NO_SUBJECT_COLOR } from './chartColors'
import st from './records.module.css'

export type ChartRow = {
  key: string
  label: string
  total: number
  subjects: SubjectMinutes[]
}

type Series = { id: string; name: string; color: string }

const NONE = 'none'
const seriesKey = (id: number | null) => (id === null ? NONE : String(id))

export function StackedChart({ rows, subjects, caption }: { rows: ChartRow[]; subjects: Subject[]; caption: string }) {
  const [asTable, setAsTable] = useState(false)

  // 記録のある教科だけを、教科の色の順（検証済みの並び）に積む
  const series = useMemo<Series[]>(() => {
    const ids = new Set(rows.flatMap((r) => r.subjects.map((x) => seriesKey(x.subject_id))))
    const list: Series[] = subjects
      .filter((x) => ids.has(String(x.id)))
      .sort((a, b) => CHART_COLOR_ORDER.indexOf(a.color) - CHART_COLOR_ORDER.indexOf(b.color) || a.id - b.id)
      .map((x) => ({
        id: String(x.id),
        name: x.name,
        color: CHART_COLOR[x.color],
      }))
    // 削除した教科・教科なしは灰色でまとめる
    const known = new Set(list.map((x) => x.id))
    if ([...ids].some((id) => !known.has(id))) list.push({ id: NONE, name: '教科なし', color: NO_SUBJECT_COLOR })
    return list
  }, [rows, subjects])

  const data = useMemo(
    () =>
      rows.map((r) => {
        const row: Record<string, number | string> = {
          label: r.label,
          total: r.total,
        }
        for (const x of r.subjects) {
          const id = series.some((s) => s.id === seriesKey(x.subject_id)) ? seriesKey(x.subject_id) : NONE
          row[id] = ((row[id] as number) ?? 0) + x.minutes
        }
        return row
      }),
    [rows, series],
  )

  return (
    <div className={st.chartBlock}>
      <div className={st.chartTop}>
        <ul className={st.legend} aria-label="凡例">
          {series.length > 1 &&
            series.map((s) => (
              <li key={s.id}>
                <span className={st.swatch} style={{ background: s.color }} />
                {s.name}
              </li>
            ))}
        </ul>
        <button type="button" className={st.tableToggle} onClick={() => setAsTable((v) => !v)}>
          {asTable ? 'グラフで見る' : '表で見る'}
        </button>
      </div>

      {asTable ? (
        <div className={st.tableWrap}>
          <table className={st.table}>
            <caption className="visually-hidden">{caption}</caption>
            <thead>
              <tr>
                <th scope="col">期間</th>
                {series.map((s) => (
                  <th key={s.id} scope="col">
                    {s.name}
                  </th>
                ))}
                <th scope="col">合計</th>
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={String(row.label)}>
                  <th scope="row">{row.label}</th>
                  {series.map((s) => (
                    <td key={s.id}>{(row[s.id] as number) ?? 0}</td>
                  ))}
                  <td className={st.totalCell}>{row.total}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className={st.unit}>単位：分</p>
        </div>
      ) : (
        <div className={st.chart} role="img" aria-label={`${caption}の棒グラフ。表で見るボタンで数値を確認できます`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -12 }} barCategoryGap="22%">
              <CartesianGrid vertical={false} stroke="var(--gray-100)" />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={{ stroke: 'var(--gray-200)' }}
                tick={{ fill: 'var(--muted)', fontSize: 11 }}
                interval="preserveStartEnd"
                minTickGap={8}
              />
              <YAxis
                tickLine={false}
                axisLine={false}
                tick={{ fill: 'var(--muted)', fontSize: 11 }}
                allowDecimals={false}
                width={44}
                tickFormatter={(v: number) => `${v}分`}
              />
              <Tooltip
                cursor={{ fill: 'var(--pink-50)' }}
                content={({ active, payload, label }) => {
                  if (!active || !payload?.length) return null
                  const row = payload[0].payload as Record<string, number | string>
                  const items = series.filter((s) => ((row[s.id] as number) ?? 0) > 0)
                  return (
                    <div className={st.tooltip}>
                      <p className={st.tooltipTitle}>
                        {label}・合計 {row.total}分
                      </p>
                      {items.length === 0 && <p className={st.tooltipRow}>記録なし</p>}
                      {items.map((s) => (
                        <p key={s.id} className={st.tooltipRow}>
                          <span className={st.swatch} style={{ background: s.color }} />
                          <span>{s.name}</span>
                          <span className={st.tooltipValue}>{row[s.id]}分</span>
                        </p>
                      ))}
                    </div>
                  )
                }}
              />
              {series.map((s) => (
                <Bar
                  key={s.id}
                  dataKey={s.id}
                  stackId="minutes"
                  name={s.name}
                  fill={s.color}
                  stroke="var(--surface)"
                  strokeWidth={2}
                  radius={[4, 4, 4, 4]}
                  maxBarSize={36}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}
