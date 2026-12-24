import { engrave, lens, type Point } from "@/components/three/engrave"
import { FOV, GAP_Z, HERO_LABEL, hazeFor, layout, makeBlocks, newShot, shotAt } from "@/components/three/choreography"

/**
 * The hero as a picture, drawn at build time through the scene's own camera (app/hero-*.svg). It is on
 * screen with the first paint. If the 3D scene loads later, it takes over from the same frame.
 */
const FRAMES = {
  wide: { aspect: 1.5, box: [-1700, -720, 2600, 1160] },
  tall: { aspect: 0.46, box: [-560, -820, 1120, 1120] },
} as const
export type Frame = keyof typeof FRAMES

const shotFor = (frame: Frame) => shotAt(0, frame === "tall", FRAMES[frame].aspect, newShot())

/** One pass on load: the weeks stand up, then this week's gap is stamped on top. */
const MOTION = `<style>
.rise{transform-box:fill-box;transform-origin:50% 100%;animation:rise .7s cubic-bezier(.22,1,.36,1) backwards}
.late{animation:late .3s cubic-bezier(.22,1,.36,1) 1.1s backwards}
.cast{animation:cast .6s ease-out .5s backwards}
@keyframes rise{from{transform:scaleY(0)}}
@keyframes late{from{opacity:0;transform:translateY(-46px)}}
@keyframes cast{from{opacity:0}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
</style>`

function heroStill(frame: Frame): string {
  const shot = shotFor(frame)
  const blocks = makeBlocks()
  layout(0, 1, blocks)
  const drawing = engrave(blocks, { ...shot, fov: FOV }, {
    id: "h",
    haze: hazeFor(shot),
    rules: { from: 0.33, every: GAP_Z, around: [-3, 0] },
    rise: true,
  })
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${FRAMES[frame].box.join(" ")}">${MOTION}${drawing}</svg>`
}

/** Where the label stands, in thousandths of the picture's height away from the camera's centre. */
export function heroLabelSpot(frame: Frame): Point {
  const shot = shotFor(frame)
  return lens({ ...shot, fov: FOV })(...HERO_LABEL.at(0))
}

/** Static at build time, so it is served like any other file. */
export const stillResponse = (frame: Frame) =>
  new Response(heroStill(frame), {
    headers: { "Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400" },
  })
