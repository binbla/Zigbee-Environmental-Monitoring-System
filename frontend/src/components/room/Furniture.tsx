import { Block } from './Block'
import type { ItemKind } from './model'

type FurnitureKind = 'desk' | 'chair' | 'kvm_cart' | 'fan'
type Vector = [number, number, number]
type Part = {size: Vector; position: Vector; accent?: boolean}

export function isFurniture(kind: ItemKind): kind is FurnitureKind {
  return kind === 'desk' || kind === 'chair' || kind === 'kvm_cart' || kind === 'fan'
}

// Model in a unit box with the origin at the center of the footprint.
function legs(top: number, offset = .39): Part[] {
  return [-offset, offset].flatMap(x => [-offset, offset].map(z => ({
    size: [.08, top, .08], position: [x, top / 2, z],
  })))
}

const parts: Record<FurnitureKind, Part[]> = {
  desk: [...legs(.93), {size: [1, .07, 1], position: [0, .965, 0], accent: true}],
  chair: [
    ...legs(.49, .34),
    {size: [1, .1, .86], position: [0, .51, 0], accent: true},
    {size: [.88, .49, .12], position: [0, .755, -.36], accent: true},
  ],
  kvm_cart: [
    ...[-.36, .36].flatMap(x => [-.36, .36].map((z): Part => ({
      size: [.17, .09, .16], position: [x, .045, z],
    }))),
    {size: [1, .08, .95], position: [0, .13, 0]},
    {size: [.15, .81, .16], position: [0, .52, -.24]},
    {size: [.95, .045, .78], position: [0, .65, .07], accent: true},
    {size: [.85, .27, .09], position: [0, .865, -.19], accent: true},
  ],
  fan: [
    {size: [.82, .06, 1], position: [0, .03, 0]},
    {size: [.12, .68, .15], position: [0, .36, 0]},
  ],
}

export function Furniture({kind, size, glass}: {kind: FurnitureKind; size: Vector; glass: boolean}) {
  const edge = '#c9affe'
  const opacity = glass ? .58 : 1
  const diameter = Math.min(size[0], size[1] * .46)
  return <>
    <group scale={size}>
      {parts[kind].map((part, index) => <Block key={index} size={part.size} position={part.position}
        opacity={opacity} color={part.accent ? '#665098' : '#343758'} edge={edge}/>)}
    </group>
    {kind === 'fan' && <group position={[0, size[1] - diameter / 2, size[2] * .12]}
      scale={[diameter, diameter, size[2]]}>
      <mesh>
        <torusGeometry args={[.46, .04, 8, 32]}/>
        <meshStandardMaterial color={edge} transparent={glass} opacity={opacity}/>
      </mesh>
      {[0, 1, 2].map(index => <group key={index} rotation={[0, 0, index * Math.PI * 2 / 3]}>
        <Block size={[.17, .36, .07]} position={[0, .23, 0]} color="#665098" opacity={opacity}/>
      </group>)}
      <Block size={[.15, .15, .22]} position={[0, 0, .07]} color="#343758" edge={edge} opacity={opacity}/>
    </group>}
  </>
}
