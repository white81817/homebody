import React from 'react'

/**
 * Lighting – three-point lighting rig for the 3D scene.
 * Key light: directional from top-right-front, casts shadows.
 * Fill light: softer directional from the opposite side.
 * Ambient: low-intensity fill for shadowed areas.
 */
export default function Lighting() {
  return (
    <>
      <ambientLight intensity={0.4} />
      <directionalLight
        position={[500, 800, 300]}
        intensity={1.2}
        castShadow
        shadow-mapSize-width={2048}
        shadow-mapSize-height={2048}
        shadow-camera-near={10}
        shadow-camera-far={5000}
        shadow-camera-left={-1500}
        shadow-camera-right={1500}
        shadow-camera-top={1500}
        shadow-camera-bottom={-1500}
        shadow-bias={-0.001}
      />
      <directionalLight
        position={[-300, 400, -200]}
        intensity={0.3}
      />
    </>
  )
}
