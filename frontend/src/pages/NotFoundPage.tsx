import { Link } from 'react-router-dom'
import { AlertIcon } from '../components/icons'
import { Button, EmptyState } from '../components/ui'

export function NotFoundPage() {
  return (
    <EmptyState
      icon={<AlertIcon />}
      title="ページが見つかりません"
      text="URLが間違っているか、ページが移動した可能性があります。"
      action={
        <Link to="/">
          <Button size="sm">ホームへ戻る</Button>
        </Link>
      }
    />
  )
}
