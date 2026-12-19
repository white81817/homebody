// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Catalog from './Catalog'
import CustomGlbModel from './CustomGlbModel'
import { api } from './lib/api'
import type { JobResponse } from './lib/plan/types.gen'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})
it('從我的家具上傳、確認、生成並放入空間', async () => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = vi.fn()
  URL.revokeObjectURL = vi.fn()
  const details = {
    nameZh: '單椅',
    roomGroup: '客廳' as const,
    category: '椅子',
    widthMm: 800,
    heightMm: 900,
    depthMm: 700,
  }
  const item = { ...details, id: 'custom_abcdef012345', createdAt: '', modelUsed: 'mock', vertexCount: 36 }
  vi.spyOn(api, 'facets').mockResolvedValue({} as Awaited<ReturnType<typeof api.facets>>)
  vi.spyOn(api, 'catalog').mockResolvedValue({ items: [], total: 0, offset: 0, limit: 30 })
  vi.spyOn(api, 'photo3dConfig').mockResolvedValue({ enabled: true })
  vi.spyOn(api, 'listCustomFurniture').mockResolvedValue([])
  vi.spyOn(api, 'preparePhoto3D').mockResolvedValue({
    prepId: 'prep',
    analysis: { ...details, found: true, bbox: [0, 0, 1, 1] },
  })
  vi.spyOn(api, 'photo3dPrepImageUrl').mockResolvedValue('blob:preview')
  vi.spyOn(api, 'customFurnitureThumbUrl').mockResolvedValue('blob:thumb')
  vi.spyOn(api, 'generatePhoto3D').mockResolvedValue({ id: 'job' } as JobResponse)
  let complete!: (j: JobResponse) => void
  vi.spyOn(api, 'job').mockReturnValue(
    new Promise<JobResponse>((resolve) => {
      complete = resolve
    }),
  )
  const place = vi.fn()
  render(<Catalog projectId="project01" place={place} drag={vi.fn()} />)
  fireEvent.click(screen.getByText('我的家具'))
  const button = screen.getByText('照片轉 3D 家具') as HTMLButtonElement
  await waitFor(() => expect(button.disabled).toBe(false))
  fireEvent.click(button)
  fireEvent.change(screen.getByLabelText('選擇家具照片'), {
    target: { files: [new File(['x'], 'item.png')] },
  })
  fireEvent.click(await screen.findByText(/生成 3D 模型 ·/))
  await screen.findByRole('progressbar')
  complete({ status: 'succeeded', result: { customFurniture: item } } as JobResponse)
  await screen.findByText('單椅')
  fireEvent.click(screen.getByText('直接放入空間'))
  expect(place).toHaveBeenCalledWith(expect.objectContaining({ id: item.id, widthMm: 800 }))
})
it('模型讀取失敗時保留方塊', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  vi.spyOn(api, 'customFurnitureGlbBlob').mockRejectedValue(new Error())
  const { container } = render(<CustomGlbModel projectId="project01" itemId="custom_123456abcdef" />)
  await waitFor(() => expect(api.customFurnitureGlbBlob).toHaveBeenCalled())
  expect(container.querySelector('boxgeometry')).toBeTruthy()
})
