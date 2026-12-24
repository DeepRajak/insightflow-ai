import {
  BoxGeometry, DynamicDrawUsage, InstancedBufferAttribute, InstancedMesh, Matrix4, Mesh, MeshBasicMaterial, PlaneGeometry, Vector2,
  Vector3, Vector4,
} from "three"
import {
  BLOCK_COUNT, FOV, LABELS, RECEIPT, STAMP_Z, hazeFor, layout, makeBlocks, newShot, receiptPrint, shotAt, stageFromScroll,
  stampFade, stampTime, stampX, veil,
} from "./choreography"
import {
  makeBlockMaterial, makeGroundMaterial, makeReceiptGeometry, makeReceiptMaterial, makeShadowMaterial, makeStampMaterial,
  matchPaper,
} from "./materials"
import { clamp01, type Dial } from "./math"
import { followPointer, openStage, type Frame } from "./stage"
import { receiptTexture, stampTexture } from "./textures"
import type { SceneHandle, Surface } from "./use-scene"

/**
 * The investigation in 3D. `position` is the scroll measured in steps: 0 at the hero, 5 at the receipt.
 * It opens on the frame the drawing underneath shows, so there is no entrance here.
 */
export async function openInvestigation(host: HTMLElement, surface: Surface, onLost: () => void, position: Dial): Promise<SceneHandle> {
  await document.fonts.ready // the stamps and the receipt are lettered with the page's fonts
  const stage = openStage(host, surface, { fov: FOV, near: 1, far: 110 }, onLost)
  const kit = buildKit()
  stage.scene.add(kit.ground, kit.shadows, ...kit.stampMeshes, kit.blocks, kit.slot, kit.receiptMesh)

  const labels = document.createElement("div")
  labels.className = "pointer-events-none absolute inset-0 overflow-hidden"
  const tags = LABELS.map((l) => {
    const tag = document.createElement("div")
    tag.className = "story-label"
    if (l.red) tag.dataset.red = ""
    const figure = document.createElement("b")
    figure.textContent = l.text
    tag.append(figure)
    if (l.sub) {
      const sub = document.createElement("span")
      sub.textContent = l.sub
      tag.append(sub)
    }
    return tag
  })
  labels.append(...tags)
  host.append(labels)

  const pointer = followPointer(stage.draw)
  const blocks = makeBlocks()
  const matrix = new Matrix4()
  const spot = new Vector3()
  const shot = newShot()
  let s = stageFromScroll(position.get())

  function paint({ width, height, dpr, dt }: Frame): boolean {
    const step = Math.min(dt, 1 / 24)
    const target = stageFromScroll(position.get())
    s += (target - s) * (1 - Math.exp(-step * 9))
    if (Math.abs(target - s) < 0.0004) s = target

    // ---- blocks ----
    layout(s, 1, blocks)
    blocks.forEach((b, i) => {
      if (b.h < 0.002) matrix.makeScale(0, 0, 0)
      else matrix.makeScale(b.w, b.h, b.d).setPosition(b.x + b.w / 2, b.y + b.h / 2, b.z - b.d / 2)
      kit.blocks.setMatrixAt(i, matrix)
      kit.shadows.setMatrixAt(i, matrix)
      kit.look.setXYZW(i, b.red, b.fade, b.cut, 0)
    })
    kit.blocks.instanceMatrix.needsUpdate = true
    kit.shadows.instanceMatrix.needsUpdate = true
    kit.look.needsUpdate = true
    kit.blockMaterial.uniforms.uDpr.value = dpr

    // ---- stamps and receipt ----
    const gone = stampFade(s)
    kit.stamps.forEach((material, i) => {
      material.uniforms.uShow.value = (stampTime(s, i) >= 0.5 ? 1 : 0) * (1 - gone)
    })
    const print = receiptPrint(s)
    kit.receipt.uniforms.uPrint.value = print
    kit.slot.visible = print > 0.001
    kit.slot.scale.x = Math.max(0.001, clamp01(print * 6))

    // ---- camera ----
    const turning = pointer.step(step)
    const tall = width < 768
    kit.veil.set(veil(s), tall ? 1 : 0, width * dpr, height * dpr)
    shotAt(s, tall, width / height, shot)
    const sway = 1 - clamp01(s) * 0.65
    const { camera } = stage
    camera.position.set(shot.pos[0] + pointer.at.dx * 0.9 * sway, shot.pos[1] - pointer.at.dy * 0.55 * sway, shot.pos[2])
    camera.lookAt(...shot.look)
    camera.setViewOffset(width, height, -shot.shift[0] * width, -shot.shift[1] * height, width, height)
    camera.updateMatrixWorld()
    const haze = hazeFor(shot)
    kit.fog.forEach((f) => f.set(...haze))

    // ---- labels ----
    LABELS.forEach((l, i) => {
      const on = s > l.from && s < l.to
      tags[i].dataset.on = String(on)
      if (!on) return
      spot.fromArray(l.at(s)).project(camera)
      const x = (spot.x * 0.5 + 0.5) * width
      const y = (-spot.y * 0.5 + 0.5) * height
      tags[i].style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -100%)`
    })
    return s !== target || turning
  }

  const release = position.on(stage.draw)
  const dispose = () => {
    release()
    pointer.stop()
    labels.remove()
    kit.dispose()
    stage.dispose()
  }
  try {
    await stage.start(paint)
  } catch (error) {
    dispose()
    throw error
  }
  return { setActive: stage.setActive, dispose }
}

/** Everything that lives on the GPU, built once and released when the scene closes. */
function buildKit() {
  matchPaper()
  const box = new BoxGeometry(1, 1, 1)
  const look = new InstancedBufferAttribute(new Float32Array(BLOCK_COUNT * 4), 4)
  look.setUsage(DynamicDrawUsage)
  box.setAttribute("aLook", look)

  const veilUniform = { value: new Vector4(0, 0, 1, 1) }
  const blockMaterial = makeBlockMaterial(veilUniform)
  const shadowMaterial = makeShadowMaterial(veilUniform)
  const blocks = new InstancedMesh(box, blockMaterial, BLOCK_COUNT)
  const shadows = new InstancedMesh(box, shadowMaterial, BLOCK_COUNT)
  for (const mesh of [blocks, shadows]) {
    mesh.instanceMatrix.setUsage(DynamicDrawUsage)
    mesh.frustumCulled = false
  }

  const stampMaps = [0, 1, 2, 3].map(stampTexture)
  const stamps = stampMaps.map(makeStampMaterial)
  const stampShape = new PlaneGeometry(1.02, 0.645)
  const stampMeshes = stamps.map((material, i) => {
    const mesh = new Mesh(stampShape, material)
    mesh.position.set(stampX(i), 0.006, STAMP_Z)
    mesh.rotation.set(-Math.PI / 2, 0, [0.05, -0.04, 0.03, -0.06][i])
    return mesh
  })

  const receiptMap = receiptTexture(RECEIPT.h / RECEIPT.w)
  const receipt = makeReceiptMaterial(receiptMap, RECEIPT.h)
  const receiptShape = makeReceiptGeometry(RECEIPT.w, RECEIPT.h)
  const receiptMesh = new Mesh(receiptShape, receipt)
  receiptMesh.position.set(RECEIPT.x, 0.004, RECEIPT.z)
  receiptMesh.frustumCulled = false

  const slotShape = new BoxGeometry(RECEIPT.w + 0.3, 0.06, 0.16)
  const slotMaterial = new MeshBasicMaterial({ color: 0x0a0a0a })
  const slot = new Mesh(slotShape, slotMaterial)
  slot.position.set(RECEIPT.x, 0.03, RECEIPT.z)

  const groundShape = new PlaneGeometry(60, 44)
  const groundMaterial = makeGroundMaterial(veilUniform)
  const ground = new Mesh(groundShape, groundMaterial)
  ground.rotation.x = -Math.PI / 2
  ground.position.x = -3

  // Printed in this order, page first.
  shadows.renderOrder = 1
  for (const mesh of stampMeshes) mesh.renderOrder = 2
  blocks.renderOrder = slot.renderOrder = 3
  receiptMesh.renderOrder = 4

  return {
    look, veil: veilUniform.value, blocks, shadows, blockMaterial, stamps, stampMeshes, receipt, receiptMesh, slot, ground,
    fog: [blockMaterial.uniforms.uFog.value, shadowMaterial.uniforms.uFog.value] as Vector2[],
    dispose() {
      blocks.dispose()
      shadows.dispose()
      for (const thing of [
        box, blockMaterial, shadowMaterial, stampShape, ...stampMaps, ...stamps, receiptMap, receipt, receiptShape, slotShape,
        slotMaterial, groundShape, groundMaterial,
      ]) thing.dispose()
    },
  }
}
