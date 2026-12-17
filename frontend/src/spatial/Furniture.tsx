import { DoubleSide } from 'three'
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

const parts: Record<Exclude<FurnitureKind, 'fan'>, Part[]> = {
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
}

function Fan({diameter, depth, glass}: {diameter: number; depth: number; glass: boolean}) {
  const material = {transparent: glass, opacity: glass ? .65 : 1, depthWrite: !glass}
  return <group position={[0, diameter / 2, 0]} scale={[diameter, diameter, depth]}>
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[.47, .47, .85, 64, 1, true]}/>
      <meshStandardMaterial color="#665098" side={DoubleSide} {...material}/>
    </mesh>
    {[-.425, .425].map(z => <mesh key={z} position={[0, 0, z]}>
      <torusGeometry args={[.47, .03, 12, 64]}/>
      <meshStandardMaterial color="#c9affe" {...material}/>
    </mesh>)}
    {[0, 1, 2, 3, 4].map(index => <group key={index} rotation={[0, 0, index * Math.PI * 2 / 5]}>
      <mesh position={[0, .24, 0]} rotation={[0, 0, -.3]} scale={[.09, .195, .11]}>
        <sphereGeometry args={[1, 20, 12]}/>
        <meshStandardMaterial color="#9773d8" {...material}/>
      </mesh>
    </group>)}
    <mesh rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[.105, .105, 1, 32]}/>
      <meshStandardMaterial color="#c9affe" {...material}/>
    </mesh>
  </group>
}

export function Furniture({kind, size, glass}: {kind: FurnitureKind; size: Vector; glass: boolean}) {
  if (kind === 'fan') return <Fan diameter={size[0]} depth={size[2]} glass={glass}/>
  return <group scale={size}>
    {parts[kind].map((part, index) => <Block key={index} size={part.size} position={part.position}
      opacity={glass ? .58 : 1} color={part.accent ? '#665098' : '#343758'} edge="#c9affe"/>)}
  </group>
}
