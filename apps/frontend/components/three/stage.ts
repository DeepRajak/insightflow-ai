import { PerspectiveCamera, Scene, WebGLRenderer } from "three"
import type { SceneHandle, Surface } from "./use-scene"

const MAX_DPR = 1.75

export interface Frame {
  width: number
  height: number
  dpr: number
  /** Seconds since the last frame. */
  dt: number
}

export interface Stage extends SceneHandle {
  scene: Scene
  camera: PerspectiveCamera
  /** Compiles the shaders without holding up the page, then draws. `paint` returns true to get another frame. */
  start(paint: (frame: Frame) => boolean): Promise<void>
  /** Ask for a frame. Nothing is drawn unless something asked. */
  draw(): void
}

/** The part of a 3D view that has nothing to do with what is in it: canvas, size, frames, clean-up. */
export function openStage(
  host: HTMLElement,
  { canvas, context }: Surface,
  view: { fov: number; near: number; far: number },
  onLost: () => void,
): Stage {
  const renderer = new WebGLRenderer({ canvas, context, alpha: true, antialias: true })
  const scene = new Scene()
  const camera = new PerspectiveCamera(view.fov, 1, view.near, view.far)
  Object.assign(canvas.style, { position: "absolute", inset: "0", width: "100%", height: "100%", display: "block" })
  host.append(canvas)

  let paint: ((frame: Frame) => boolean) | undefined
  let active = false
  let request = 0
  let last = 0
  const size = { width: 0, height: 0, dpr: 1 }

  const render = (dt: number) => {
    if (!paint || !size.width || !size.height) return false
    const more = paint({ ...size, dt })
    renderer.render(scene, camera)
    return more
  }
  const tick = (time: number) => {
    request = 0
    const dt = last ? (time - last) / 1000 : 1 / 60
    last = time
    if (render(dt)) draw()
    else last = 0
  }
  const draw = () => {
    if (active && !request) request = requestAnimationFrame(tick)
  }
  const resize = () => {
    size.width = host.clientWidth
    size.height = host.clientHeight
    size.dpr = Math.min(Math.max(window.devicePixelRatio, 1), MAX_DPR)
    if (!size.width || !size.height) return
    renderer.setPixelRatio(size.dpr)
    renderer.setSize(size.width, size.height, false)
    camera.aspect = size.width / size.height
    camera.updateProjectionMatrix()
    // A new size wipes the canvas, so fill it again before the browser shows it.
    render(0)
  }
  const lost = (e: Event) => {
    e.preventDefault()
    onLost()
  }
  canvas.addEventListener("webglcontextlost", lost)
  const sizes = new ResizeObserver(resize)

  return {
    scene,
    camera,
    draw,
    async start(next) {
      await renderer.compileAsync(scene, camera)
      paint = next
      resize()
      sizes.observe(host)
    },
    setActive(on) {
      active = on
      if (on) draw()
    },
    dispose() {
      active = false
      paint = undefined
      cancelAnimationFrame(request)
      sizes.disconnect()
      canvas.removeEventListener("webglcontextlost", lost)
      renderer.dispose()
      context.getExtension("WEBGL_lose_context")?.loseContext()
      canvas.remove()
    },
  }
}

/** Where the mouse is, from -1 to 1 each way, easing toward the real place. Stays at 0 on touch screens. */
export function followPointer(onMove: () => void) {
  const at = { x: 0, y: 0, dx: 0, dy: 0 }
  const move = (e: PointerEvent) => {
    at.x = (e.clientX / window.innerWidth) * 2 - 1
    at.y = (e.clientY / window.innerHeight) * 2 - 1
    onMove()
  }
  const mouse = window.matchMedia("(hover: hover) and (pointer: fine)").matches
  if (mouse) window.addEventListener("pointermove", move, { passive: true })
  return {
    at,
    /** Returns true while it is still catching up. */
    step(dt: number) {
      const k = 1 - Math.exp(-dt * 4)
      at.dx += (at.x - at.dx) * k
      at.dy += (at.y - at.dy) * k
      return Math.abs(at.x - at.dx) > 0.002 || Math.abs(at.y - at.dy) > 0.002
    },
    stop: () => window.removeEventListener("pointermove", move),
  }
}
