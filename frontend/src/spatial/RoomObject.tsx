import { Line } from '@react-three/drei'
import { point, type Dimensions, type RoomItem, type SceneProps } from './model'
import { Block } from './Block'
import { Furniture, isFurniture } from './Furniture'

const radians = Math.PI / 180

export function RoomObject({item, room, glass, onSelectItem}: {
  item: RoomItem; room: Dimensions; glass: boolean; onSelectItem: SceneProps['onSelectItem']
}) {
  const {width: w, depth: d, height: h} = item
  const rack = item.kind === 'rack' || item.kind === 'switch'
  const accent = item.kind === 'switch' ? '#d9fa82' : item.kind === 'ac' ? '#7aebe2' : '#65c9f5'
  const color = item.kind === 'ac' ? '#447d8a' : item.kind === 'switch' ? '#47613a' : '#23475f'
  const low = Math.min(w, h) * .1
  return <group onClick={onSelectItem ? event => {
    if (event.delta <= 4) {
      event.stopPropagation()
      onSelectItem(item)
    }
  } : undefined} position={point(room, item)} rotation={[0, -item.rotation * radians, 0]}>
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
