import { lazy, Suspense } from 'react'
import { useAuth } from '../auth/useAuth.js'
import { memoryKey } from '../lib/importReview.js'

const Review = lazy(() => import('./RecognitionReview.jsx').then(module => ({default:module.RecognitionReview})))

export function ScanPanel(props) {
  const { user } = useAuth()
  return <Suspense fallback={<p role="status">Открываем проверку товаров…</p>}>
    <Review key={memoryKey(user,props.groupId)} {...props} />
  </Suspense>
}
