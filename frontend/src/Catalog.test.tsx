// @vitest-environment jsdom
import { expect, it, vi, afterEach } from 'vitest'
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import { api } from './lib/api'
import type { CatalogItem } from './lib/plan/types.gen'
import Catalog from './Catalog'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('groups the complete menu, filters by room and supports both drag and click placement', async () => {
  const rows = JSON.parse(readFileSync('../backend/fixtures/catalog.json', 'utf8'))
  const items: CatalogItem[] = rows.map((row: Record<string, unknown>) =>
    Object.fromEntries(
      Object.entries(row).map(([k, v]) => [k.replace(/_([a-z])/g, (_, c) => c.toUpperCase()), v]),
    ),
  )
  const groups = [...new Set(items.map((i) => i.roomGroup!))]
  vi.spyOn(api, 'facets').mockResolvedValue({
    roomGroups: groups,
    roomCounts: Object.fromEntries(
      groups.map((room) => [room, items.filter((i) => i.roomGroup === room).length]),
    ),
    categories: [],
    styles: [],
  })
  const catalog = vi.spyOn(api, 'catalog').mockImplementation(async ({ room_group, offset, limit, q }) => {
    const list = items.filter(
      (i) => (!room_group || i.roomGroup === room_group) && (!q || i.nameZh.includes(q)),
    )
    return {
      items: list.slice(+offset, +offset + +limit),
      offset: +offset,
      limit: +limit,
      total: list.length,
    }
  })
  const drag = vi.fn(),
    place = vi.fn()
  const user = userEvent.setup()
  const { container } = render(<Catalog drag={drag} place={place} />)
  expect(await screen.findAllByRole('article')).toHaveLength(115)
  expect(screen.getByText('共 115 件')).toBeTruthy()
  expect(catalog.mock.calls.map(([filters]) => [filters.limit, filters.offset])).toEqual([
    ['100', '0'],
    ['100', '100'],
  ])
  expect(screen.getByText('衛浴（12 件）')).toBeTruthy()
  expect(screen.getByText('行李箱收納櫃')).toBeTruthy()
  expect(Array.from(container.querySelectorAll('h4'), (h) => h.textContent)).toEqual(groups)
  expect(container.querySelectorAll('[data-symbol]')).toHaveLength(115)
  expect(container.textContent).not.toMatch(/IKEA|NT\$|前往商店/)
  expect(screen.getByText('雲朵雙人沙發').closest('article')!.textContent).toContain('奶油風')
  expect(
    new Set(Array.from(container.querySelectorAll('[data-symbol]'), (e) => e.getAttribute('d'))).size,
  ).toBeGreaterThan(70)
  expect(container.querySelector('[data-symbol=box], [data-symbol]:not([d])')).toBeNull()
  const search = screen.getByPlaceholderText('搜尋家具、空間或風格')
  await user.type(search, '壁掛電視')
  await screen.findByText('共 3 件')
  expect(screen.getAllByRole('article')).toHaveLength(3)
  await user.clear(search)
  await user.selectOptions(screen.getByLabelText('家具空間'), '衛浴')
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(12))
  const toilet = screen.getByText('免治馬桶').closest('article')!
  expect(toilet.querySelector('[data-symbol=toilet]')).toBeTruthy()
  const setData = vi.fn()
  fireEvent.dragStart(toilet, { dataTransfer: { setData } })
  expect(setData).toHaveBeenCalledWith('text/plain', 'toilet')
  expect(drag).toHaveBeenCalledWith(expect.objectContaining({ id: 'toilet' }))
  fireEvent.dragEnd(toilet)
  expect(drag).toHaveBeenLastCalledWith(null)
  await user.click(screen.getByTitle('放入 懸浮浴櫃鏡櫃組'))
  expect(place).toHaveBeenCalledWith(expect.objectContaining({ id: 'basin' }))
})
