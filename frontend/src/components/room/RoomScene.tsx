import { useEffect, useMemo } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'
import { CanvasTexture, DoubleSide, OrthographicCamera, SRGBColorSpace, Vector3 } from 'three'
import type { RoomViewProps } from './FloorPlan'
import { ProbeLabel } from './ProbeLabel'
import { freshReadings, renderedItem, type Dimensions, type Position, type RenderMode, type RoomItem } from './model'
import { paintHeat, type Field } from './heatmap/field'
import HeatVolume from './heatmap/HeatVolume'

import { Block } from './Block'
import { Furniture, isFurniture } from './Furniture'

const radians = Math.PI / 180

function point(room: Dimensions, location: Position): [number, number, number] {
  return [location.x - room.width / 2, location.z, room.depth / 2 - location.y]
}

function RoomShell({room, glass}: {room: Dimensions; glass: boolean}) {
  const {width: w, depth: d, height: h} = room
  const edge = glass ? '#3d92ae' : '#3f6376'
  const floorEdge = glass ? '#66c4e7' : '#528ca8'
  return <>
    <Block position={[0, -0.105, 0]} size={[w + 0.1, 0.19, d + 0.1]} color="#172d3a" edge={floorEdge}/>
    <gridHelper args={[1, 18, '#35607b', '#274557']} position={[0, .003, 0]} scale={[w, 1, d]}/>
    <Block position={[0, h / 2, -d / 2]} size={[w, h, .065]} color="#28516a" edge={edge} opacity={glass ? .18 : .58}/>
    <Block position={[-w / 2, h / 2, 0]} size={[.065, h, d]} color="#25475c" edge={edge} opacity={glass ? .18 : .57}/>
    <Block position={[w / 2, glass ? h * .22 : .09, 0]} size={[.065, glass ? h * .44 : .18, d]} color="#234357" edge={edge} opacity={glass ? .12 : .55}/>
    <Block position={[0, glass ? h * .13 : .07, d / 2]} size={[w, glass ? h * .26 : .14, .065]} color="#204356" edge={edge} opacity={glass ? .10 : .48}/>
    <Line points={[[-w/2, h + .015, d/2], [-w/2, h + .015, -d/2], [w/2, h + .015, -d/2]]}
      color={glass ? '#8bdef5' : '#639dbc'} transparent opacity={.88} lineWidth={1.35}/>
    <Line points={[[-w/2, .018, d/2], [w/2, .018, d/2], [w/2, .018, -d/2]]}
      color={floorEdge} lineWidth={1.25}/>
  </>
}

function RoomObject({item, room, mode}: {item: RoomItem; room: Dimensions; mode: RenderMode}) {
  const {width: w, depth: d, height: h} = item
  const glass = mode !== 'solid'
  const rack = item.kind === 'rack' || item.kind === 'switch'
  const accent = item.kind === 'switch' ? '#d9fa82' : item.kind === 'ac' ? '#7aebe2' : '#65c9f5'
  const color = item.kind === 'ac' ? '#447d8a' : item.kind === 'switch' ? '#47613a' : '#23475f'
  const low = Math.min(w, h) * .1
  return <group position={point(room, item)} rotation={[0, -item.rotation * radians, 0]}>
    {isFurniture(item.kind) ? <Furniture kind={item.kind} size={[w, h, d]} glass={glass}/> : <>
    <Block size={[w, h, d]} position={[0, h/2, 0]} color={color} edge={accent} opacity={glass ? .32 : .9}/>
    {rack && <>
      <Block size={[w * .82, h * .86, .017]} position={[0, h*.49, d/2+.011]}
        color={glass ? '#18394b' : '#112530'} opacity={glass ? .52 : 1}/>
      {Array.from({length: 7}, (_, index) => {
        const y = h * (.17 + index * .103)
        return <group key={index} position={[0, y, d/2+.026]}>
          <Block size={[w*.61, h*.019, .013]} position={[-w*.048, 0, 0]} color={glass ? '#6aa1b8' : '#316476'} opacity={.64}/>
          <mesh position={[w*.32, 0, .01]}>
            <boxGeometry args={[low*.34, low*.18, .012]}/><meshBasicMaterial color={accent} toneMapped={false}/>
          </mesh>
        </group>
      })}
    </>}
    {item.kind === 'ac' && <>
      <Block size={[w * .8, h * .12, d * .82]} position={[0, h * .18, 0]} color="#143b4a" opacity={.88}/>
      {[-1, 0, 1].map(offset => <Line key={offset} points={[[w/2+.012, h*(.42+.12*offset), -d*.37], [w/2+.012, h*(.42+.12*offset), d*.37]]}
        color={accent} transparent opacity={.7} lineWidth={1}/>)}
    </>}
    {item.kind === 'door' && <Line points={[[-w/2, 0, d/2+.017], [-w/2, h, d/2+.017],
      [w/2, h, d/2+.017], [w/2, 0, d/2+.017]]} color="#78d3e6" lineWidth={2}/>}
    </>}
  </group>
}

function HeatPlane({room, field, height, opacity}: {room: Dimensions; field: Field; height: number; opacity: number}) {
  const canvas = useMemo(() => document.createElement('canvas'), [])
  const texture = useMemo(() => new CanvasTexture(canvas), [canvas])
  const invalidate = useThree(state => state.invalidate)
  useEffect(() => {
    paintHeat(canvas, room, field, height)
    texture.colorSpace = SRGBColorSpace
    texture.needsUpdate = true
    invalidate()
  }, [canvas, room, field, height, texture, invalidate])
  useEffect(() => () => texture.dispose(), [texture])
  return <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, Math.max(.01, height), 0]}>
    <planeGeometry args={[room.width, room.depth]}/>
    <meshBasicMaterial map={texture} opacity={opacity} transparent depthWrite={false} toneMapped={false} side={DoubleSide}/>
  </mesh>
}

function CameraFit({room, reset}: {room: Dimensions; reset: number}) {
  const camera = useThree(state => state.camera) as OrthographicCamera
  const size = useThree(state => state.size)
  const invalidate = useThree(state => state.invalidate)
  const scale = Math.hypot(room.width, room.depth)
  useEffect(() => {
    camera.position.set(scale, scale * Math.SQRT2 + .75, scale)
    camera.lookAt(0, .75, 0)
    invalidate()
  }, [camera, invalidate, reset, scale])
  useEffect(() => {
    camera.zoom = Math.min(size.width / (scale + .95), size.height / (scale * .72 + room.height * .8 + 1.45))
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, size.width, size.height, room.height, scale, invalidate, reset])
  return null
}

interface Annotation {
  id: string
  position: [number, number, number]
  content: React.ReactNode
  probe?: true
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

export default function RoomScene(props: RoomViewProps & {reset: number}) {
  const {layout, mode, values, display, field, height, volume, opacity, reset, now} = props
  const {room, probes} = layout
  const objects = layout.objects.map(renderedItem)
  const elements = useMemo(() => new Map<string, HTMLDivElement>(), [])
  const annotations: Annotation[] = []
  if (display.names) for (const item of objects) {
    // Leave the doorway clear above the lintel for a sensor label.
    const labelHeight = item.kind === 'door' ? item.height * .32 : item.height + .085
    annotations.push({
      id: item.id, position: point(room, {...item, z: item.z + labelHeight}),
      content: <span className={'model-item-name ' + item.kind}>{item.name}</span>,
    })
  }
  if (display.probes) for (const probe of probes) {
    annotations.push({
      id: probe.id, probe: true, position: point(room, {...probe, z: probe.z + .18}),
      content: <ProbeLabel probe={probe} reading={values.get(probe.channel_id ?? -1)} display={display} now={now}/>,
    })
  }
  return <div className="room-scene" role="group" aria-label="45 度机房模型">
    <Canvas orthographic frameloop="demand" dpr={[1, 1.65]} camera={{position: [8, 12, 8], near: .1, far: 240}}
      gl={{alpha: true, antialias: true, powerPreference: 'low-power'}}>
      <ambientLight intensity={1.05}/>
      <directionalLight position={[6, 12, 5]} color="#b4e1f7" intensity={2.25}/>
      <CameraFit room={room} reset={reset}/>
      <OrbitControls makeDefault enableDamping enablePan={false} zoomSpeed={0.62} target={[0, .75, 0]}
        minPolarAngle={Math.PI/7} maxPolarAngle={Math.PI*.475} minZoom={10} maxZoom={150} enableZoom/>
      <RoomShell room={room} glass={mode !== 'solid'}/>
      {mode === 'heat' && field && (volume
        ? <HeatVolume room={room} field={field} opacity={opacity}/>
        : <HeatPlane room={room} field={field} height={height} opacity={opacity}/>)}
      {objects.map(item => <RoomObject key={item.id} room={room} item={item} mode={mode}/>)}
      {display.probes && probes.map(probe => {
        const reading = values.get(probe.channel_id ?? -1)
        const state = freshReadings(reading, now)
        const color = state.size ? '#bafa90' : '#8195a1'
        return <group key={probe.id} position={point(room, probe)}>
          <Line points={[[0, -probe.z + .02, 0], [0, -.06, 0]]} color={color} dashed dashSize={.09} gapSize={.055}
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
      {annotations.map(annotation => <div key={annotation.id} className={'projected-tag' + (annotation.probe ? ' projected-probe' : '')}
        ref={element => {
          if (element) elements.set(annotation.id, element)
          else elements.delete(annotation.id)
        }}>{annotation.content}</div>)}
    </div>
  </div>
}
