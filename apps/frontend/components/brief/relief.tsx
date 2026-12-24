import { Parallax } from '@/components/motion'
import { SeriesRelief } from '@/components/three/series-relief'
import type { SeriesPoint } from '@/lib/api'

/** Loaded on its own, so the 3D and motion code never holds up a page's first text. */
export default function Relief({ points }: { points: SeriesPoint[] }) {
  return (
    <div className="absolute inset-0">
      <Parallax offset={-50} className="h-full">
        <SeriesRelief points={points} className="h-full" />
      </Parallax>
    </div>
  )
}
