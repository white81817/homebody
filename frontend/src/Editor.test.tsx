// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Editor from './Editor'
import Shortcuts from './Shortcuts'

afterEach(cleanup)

function setup() {
  const tools = {
    plan: { id: 'test', name: 'test', meta: { createdAt: '', updatedAt: '' } },
    selection: '',
    select: vi.fn(),
    commit: vi.fn(),
    undo: vi.fn(),
  }
  const { container } = render(
    <MemoryRouter>
      <Editor {...tools} issues={[]} />
      <Shortcuts tools={tools} flush={vi.fn()} saved />
      <input />
      <textarea />
      <select />
      <div contentEditable />
    </MemoryRouter>,
  )
  const button = screen.getByText('畫牆')
  button.focus()
  fireEvent.click(button)
  return { button, canvas: container.querySelector('svg.plan')!, container }
}

it.each(['keyup', 'blur'])('temporarily pans until %s without activating the focused button', (exit) => {
  const { button, canvas } = setup()
  expect(fireEvent.keyDown(button, { code: 'Space' })).toBe(false)
  expect(canvas.classList.contains('pan')).toBe(true)
  expect(fireEvent.keyDown(button, { key: ' ', repeat: true })).toBe(false)
  if (exit === 'blur') fireEvent.blur(window)
  else fireEvent.keyUp(window, { key: ' ' })
  expect(canvas.classList.contains('wall')).toBe(true)
})

it('protects text entry, composition, modifiers and open dialogs', () => {
  const { button, canvas, container } = setup()
  for (const field of container.querySelectorAll('input,textarea,select,[contenteditable]'))
    expect(fireEvent.keyDown(field, { key: ' ' })).toBe(true)
  for (const guard of [
    { isComposing: true },
    { keyCode: 229 },
    { altKey: true },
    { metaKey: true },
    { ctrlKey: true },
  ])
    expect(fireEvent.keyDown(button, { key: ' ', ...guard })).toBe(true)
  const dialog = container.querySelector('dialog')!
  dialog.open = true
  expect(fireEvent.keyDown(button, { key: ' ' })).toBe(true)
  expect(canvas.classList.contains('wall')).toBe(true)
  const group = screen.getByText('視角與說明').closest('section')!
  expect(group.textContent).toContain('暫時平移平面按住 Space 拖曳')
})
