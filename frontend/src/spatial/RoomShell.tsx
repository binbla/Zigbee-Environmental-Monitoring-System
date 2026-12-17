import { useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import { Line } from '@react-three/drei'
import type { Group } from 'three'
import type { Dimensions } from './model'
import { Block } from './Block'

export function RoomShell({room, glass}: {room: Dimensions; glass: boolean}) {
  const floor = useRef<Group>(null)
  useFrame(({camera}) => {
    if (floor.current) floor.current.visible = camera.position.y >= 0
  })
  const {width: w, depth: d, height: h} = room
  const edge = glass ? '#3d92ae' : '#3f6376'
  const floorEdge = glass ? '#66c4e7' : '#528ca8'
  return <>
    <group ref={floor}>
      <Block position={[0, -0.105, 0]} size={[w + 0.1, 0.19, d + 0.1]} color="#172d3a" edge={floorEdge}/>
      <gridHelper args={[1, 18, '#35607b', '#274557']} position={[0, .003, 0]} scale={[w, 1, d]}/>
    </group>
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
