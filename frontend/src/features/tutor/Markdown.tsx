/**
 * AI の返答（Markdown）を表示する。
 * 太字・箇条書き・表（remark-gfm）と、数式 $x^2$（remark-math + KaTeX）に対応。
 * React の要素として描画するので、AI の出力に HTML が混ざっていても実行はされない（安全）。
 */
import ReactMarkdown from 'react-markdown'
import rehypeKatex from 'rehype-katex'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import 'katex/dist/katex.min.css'
import s from './tutor.module.css'

export function Markdown({ children }: { children: string }) {
  return (
    <div className={s.markdown}>
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
        {children}
      </ReactMarkdown>
    </div>
  )
}
