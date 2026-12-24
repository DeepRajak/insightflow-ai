/**
 * Shared motion pieces. No animation library and no three.js, so they cost a page about 2 KB.
 * All of them are still under `prefers-reduced-motion`, and show their finished state in print and
 * without JavaScript.
 *
 *   <Reveal variant="rise|wipe|press|fade" delay duration distance>          entrance, once
 *   <Parallax offset={60} offsetX rotate>                                    depth while scrolling
 *   <Lift angle={38} turn hinge="bottom|top">                                a sheet picked up by scrolling
 *   <Tilt max={5} perspective={900}>                                         turns toward the pointer
 *   useScrollProgress(ref, (p) => ..., { start, end, smooth })               scroll progress 0 to 1
 *   useFirstView(ref, play)                                                  plays once on arrival, complete until then
 *   usePrefersReducedMotion()                                                hydration-safe boolean
 */
export { Reveal } from "./reveal"
export { Parallax } from "./parallax"
export { Lift } from "./lift"
export { Tilt } from "./tilt"
export { useScrollProgress } from "./scroll"
export { useFirstView } from "./use-first-view"
export { usePrefersReducedMotion } from "./use-prefers-reduced-motion"
