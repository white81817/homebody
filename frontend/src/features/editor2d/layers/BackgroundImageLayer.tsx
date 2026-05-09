import React, { memo, useState, useEffect } from 'react'
import type { BackgroundImage } from '@/store/uiStore'

interface BackgroundImageLayerProps {
  image: BackgroundImage
}

const BackgroundImageLayer = memo(function BackgroundImageLayer({
  image,
}: BackgroundImageLayerProps) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)

  useEffect(() => {
    const img = new Image()
    img.onload = () => setSize({ w: img.naturalWidth, h: img.naturalHeight })
    img.src = image.url
  }, [image.url])

  if (!size) return null

  const widthCm = size.w * image.scale
  const heightCm = size.h * image.scale

  return (
    <image
      href={image.url}
      x={image.offsetX}
      y={image.offsetY}
      width={widthCm}
      height={heightCm}
      opacity={image.opacity}
      style={{ pointerEvents: 'none', imageRendering: 'auto' }}
    />
  )
})

export default BackgroundImageLayer
