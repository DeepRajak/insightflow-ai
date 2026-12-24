import { BoxGeometry, InstancedBufferAttribute, InstancedMesh, Matrix4, Vector4 } from "three"
import { makeBlockMaterial, makeShadowMaterial, matchPaper } from "./materials"
import { START, reliefBlocks, reliefView, type Values } from "./relief"
import { followPointer, openStage } from "./stage"
import type { SceneHandle, Surface } from "./use-scene"

/** The drawing of a series, able to turn. Heights start at zero and are to scale. */
export async function openRelief(host: HTMLElement, surface: Surface, onLost: () => void, values: Values): Promise<SceneHandle> {
  const stage = openStage(host, surface, { fov: 22, near: 1, far: 80 }, onLost)
  matchPaper()
  const row = reliefBlocks(values).filter((b) => b.h > 0.004)
  const box = new BoxGeometry(1, 1, 1)
  box.setAttribute("aLook", new InstancedBufferAttribute(new Float32Array(row.flatMap((b) => [b.red, 0, 1, 0])), 4))
  const veil = { value: new Vector4(0, 0, 1, 1) }
  const material = makeBlockMaterial(veil)
  const shadow = makeShadowMaterial(veil)
  const blocks = new InstancedMesh(box, material, row.length)
  const shadows = new InstancedMesh(box, shadow, row.length)
  const matrix = new Matrix4()
  row.forEach((b, i) => {
    matrix.makeScale(b.w, b.h, b.d).setPosition(b.x + b.w / 2, b.y + b.h / 2, b.z - b.d / 2)
    blocks.setMatrixAt(i, matrix)
    shadows.setMatrixAt(i, matrix)
  })
  blocks.frustumCulled = shadows.frustumCulled = false
  shadows.renderOrder = 1
  blocks.renderOrder = 2
  stage.scene.add(shadows, blocks)

  const pointer = followPointer(stage.draw)
  window.addEventListener("scroll", stage.draw, { passive: true })
  let s = START

  const dispose = () => {
    window.removeEventListener("scroll", stage.draw)
    pointer.stop()
    for (const thing of [blocks, shadows, box, material, shadow]) thing.dispose()
    stage.dispose()
  }
  try {
    await stage.start(({ width, height, dpr, dt }) => {
      const step = Math.min(dt, 0.1)
      const { top } = host.getBoundingClientRect()
      const target = Math.min(1, Math.max(0, (window.innerHeight - top) / (window.innerHeight + height)))
      s += (target - s) * (1 - Math.exp(-step * 5))
      if (Math.abs(target - s) < 0.0005) s = target
      const turning = pointer.step(step)

      const { pos, look, haze } = reliefView(values.length, width / height, s)
      const reach = Math.hypot(pos[0], pos[2])
      const angle = Math.atan2(pos[0], pos[2]) + pointer.at.dx * 0.12
      stage.camera.position.set(Math.sin(angle) * reach, pos[1] - pointer.at.dy * 0.6, Math.cos(angle) * reach)
      stage.camera.lookAt(...look)
      material.uniforms.uFog.value.set(...haze)
      shadow.uniforms.uFog.value.set(...haze)
      material.uniforms.uDpr.value = dpr
      return s !== target || turning
    })
  } catch (error) {
    dispose()
    throw error
  }
  return { setActive: stage.setActive, dispose }
}
