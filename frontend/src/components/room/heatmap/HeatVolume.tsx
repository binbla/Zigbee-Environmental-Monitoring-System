import { useEffect, useMemo } from 'react'
import { Data3DTexture, DoubleSide, LinearFilter, Vector3 } from 'three'
import type { Dimensions } from '../../../spatial'
import { voxelGrid, type Field } from './field'

const vertexShader = `
varying vec3 face;
varying vec3 eye;
void main() {
  face = position + 0.5;
  eye = (inverse(modelMatrix) * vec4(cameraPosition, 1.)).xyz + 0.5;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`

// Outside the volume start on its front face. Inside, march from the eye to the back face.
// Integrate absorption in metres so opacity stays consistent across viewing angles.
const fragmentShader = `
precision highp sampler3D;
uniform sampler3D volume;
uniform vec3 extent;
uniform float density;
varying vec3 face;
varying vec3 eye;
void main() {
  bool insideBox = !isOrthographic && all(lessThanEqual(abs(eye - .5), vec3(.5)));
  if (insideBox == gl_FrontFacing) discard;
  vec3 entry = insideBox ? eye : face;
  vec3 direction = isOrthographic
    ? -vec3(viewMatrix[0].z, viewMatrix[1].z, viewMatrix[2].z)
    : normalize((face - eye) * extent);
  vec3 ray = direction / extent;
  vec3 exitFace = step(vec3(0.), ray);
  vec3 distanceToExit = abs(exitFace - entry) / max(abs(ray), vec3(1e-8));
  float lengthInside = min(distanceToExit.x, min(distanceToExit.y, distanceToExit.z));
  float ds = lengthInside / 80.;
  vec4 sum = vec4(0.);
  for (int i = 0; i < 80; i++) {
    vec3 p = entry + ray * ((float(i) + 0.5) * ds);
    vec4 sampleRGBA = texture(volume, vec3(p.x, 1. - p.z, p.y));
    float a = 1. - exp(-sampleRGBA.a * density * ds);
    sum += (1. - sum.a) * vec4(sampleRGBA.rgb * a, a);
    if (sum.a > 0.985) break;
  }
  if (sum.a < 0.002) discard;
  gl_FragColor = vec4(sum.rgb / sum.a, sum.a);
}`

export default function HeatVolume({field, room, opacity}: {field: Field; room: Dimensions; opacity: number}) {
  const texture = useMemo(() => {
    const grid = voxelGrid(room, field)
    const map = new Data3DTexture(grid.bytes, grid.width, grid.depth, grid.height)
    map.minFilter = map.magFilter = LinearFilter
    map.needsUpdate = true
    return map
  }, [room, field])
  useEffect(() => () => texture.dispose(), [texture])
  const uniforms = useMemo(() => ({
    volume: {value: texture}, extent: {value: new Vector3(room.width, room.height, room.depth)},
    density: {value: -Math.log(Math.max(.001, 1 - opacity))},
  }), [texture, room, opacity])
  return <mesh position={[0, room.height / 2, 0]} scale={[room.width, room.height, room.depth]} renderOrder={2}>
    <boxGeometry/>
    <shaderMaterial transparent side={DoubleSide} forceSinglePass depthWrite={false} toneMapped={false}
      uniforms={uniforms} vertexShader={vertexShader} fragmentShader={fragmentShader}/>
  </mesh>
}
