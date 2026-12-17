import { useMemo, Suspense } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Line } from '@react-three/drei'
import { DoubleSide, Vector3 } from 'three'
import { point, renderedItem, type SceneProps } from './model'
import { FlightCamera } from './camera/FlightCamera'
import { OrbitCamera } from './camera/OrbitCamera'
import type { CameraMode, CameraView } from './camera/types'
import { RoomObject } from './RoomObject'
import { RoomShell } from './RoomShell'

interface Annotation {
  id: string
  position: [number, number, number]
  content: React.ReactNode
  marker?: true
}

function ProjectLabels({annotations, elements}: {
  annotations: Annotation[]; elements: Map<string, HTMLDivElement>
}) {
  const vector = useMemo(() => new Vector3(), [])
  useFrame(({camera, size}) => {
    camera.updateMatrixWorld()
    for (const {id, position} of annotations) {
      const element = elements.get(id)
      if (!element) continue
      vector.set(...position).project(camera)
      const x = (vector.x * .5 + .5) * size.width
      const y = (.5 - vector.y * .5) * size.height
      element.style.visibility = vector.z >= -1 && vector.z <= 1 ? 'visible' : 'hidden'
      element.style.transform = 'translate3d(' + x + 'px,' + y + 'px,0) translate(-50%,-50%)'
    }
  })
  return null
}

export default function RoomScene(props: SceneProps & {cameraMode: CameraMode; reset: number; view: CameraView}) {
  const {space, markers = [], showNames = true, glass = true, sceneLayer, cameraMode, reset, view, onSelectItem} = props
  const {room} = space
  const Camera = cameraMode === 'orbit' ? OrbitCamera : FlightCamera
  const objects = space.objects.map(renderedItem)
  const elements = useMemo(() => new Map<string, HTMLDivElement>(), [])
  const annotations: Annotation[] = []
  if (showNames) for (const item of objects) {
    // Leave the doorway clear above the lintel for a sensor label.
    const labelHeight = item.kind === 'door' ? item.height * .32 : item.height + .085
    annotations.push({
      id: item.id, position: point(room, {...item, z: item.z + labelHeight}),
      content: <span className={'model-item-name ' + item.kind}>{item.name}</span>,
    })
  }
  for (const marker of markers) {
    annotations.push({
      id: 'marker:' + marker.id, marker: true,
      position: point(room, {...marker, z: marker.z + .18}), content: marker.label,
    })
  }
  return <div className="room-scene" role="group" aria-label="三维空间模型">
    <Canvas key={cameraMode} orthographic={cameraMode === 'orbit'} frameloop="demand" dpr={[1, 1.65]}
      camera={{position: [8, 12, 8], fov: 52, near: .015, far: 2000}}
      gl={{alpha: true, antialias: true, powerPreference: 'low-power'}}>
      <ambientLight intensity={1.05}/>
      <directionalLight position={[6, 12, 5]} color="#b4e1f7" intensity={2.25}/>
      <Camera key={`${reset}-${room.width}-${room.depth}-${room.height}`} room={room} view={view}/>
      <RoomShell room={room} glass={glass}/>
      <Suspense fallback={null}>{sceneLayer}</Suspense>
      {objects.map(item => <RoomObject key={item.id} room={room} item={item} glass={glass} onSelectItem={onSelectItem}/>)}
      {markers.map(marker => {
        const {color} = marker
        return <group key={marker.id} position={point(room, marker)}>
          <Line points={[[0, -marker.z + .02, 0], [0, -.06, 0]]} color={color} dashed dashSize={.09} gapSize={.055}
            transparent opacity={.66} lineWidth={1.1}/>
          <mesh><sphereGeometry args={[.075, 12, 8]}/><meshBasicMaterial color={color} toneMapped={false}/></mesh>
          <mesh rotation={[-Math.PI/2, 0, 0]}>
            <ringGeometry args={[.14, .155, 32]}/><meshBasicMaterial color={color} transparent opacity={.64} side={DoubleSide} toneMapped={false}/>
          </mesh>
        </group>
      })}
      <ProjectLabels annotations={annotations} elements={elements}/>
    </Canvas>
    <div className="scene-annotations">
      {annotations.map(annotation => <div key={annotation.id} className={'projected-tag' + (annotation.marker ? ' projected-marker' : '')}
        ref={element => {
          if (element) elements.set(annotation.id, element)
          else elements.delete(annotation.id)
        }}>{annotation.content}</div>)}
    </div>
  </div>
}
