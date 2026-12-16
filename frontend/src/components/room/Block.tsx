import { Edges } from '@react-three/drei'

export function Block({size, position, color, edge, opacity = 1}: {
  size: [number, number, number]; position: [number, number, number]
  color: string; edge?: string; opacity?: number
}) {
  return <mesh position={position}>
    <boxGeometry args={size}/>
    <meshStandardMaterial color={color} metalness={0.28} roughness={0.52}
      transparent={opacity < 1} opacity={opacity} depthWrite={opacity === 1}/>
    {edge && <Edges color={edge} threshold={24}/>}
  </mesh>
}
