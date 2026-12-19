import { expect, it } from 'vitest'
import { shortcut } from './shortcuts'
const pc = { mac: false },
  mac = { mac: true }
it.each([
  ['r', 'rightRotate'],
  ['Delete', 'delete'],
  ['Backspace', 'delete'],
  ['Escape', 'cancel'],
  ['?', 'help'],
  ['ArrowDown', 'nudge'],
  ['1', 'edit'],
  ['2', '3d'],
  ['3', 'elevations'],
  ['0', 'fit'],
  ['+', 'zoomIn'],
  ['=', 'zoomIn'],
  ['-', 'zoomOut'],
])('matches %s', (key, action) => expect(shortcut({ key }, pc)).toBe(action))
it('matches shifted keys and physical codes', () => {
  expect(shortcut({ key: 'R', shiftKey: true }, pc)).toBe('leftRotate')
  expect(shortcut({ key: 'ArrowLeft', shiftKey: true }, pc)).toBe('largeNudge')
  expect(shortcut({ key: '/', shiftKey: true, code: 'Slash' }, pc)).toBe('help')
  expect(shortcut({ key: '&', code: 'Digit1' }, pc)).toBe('edit')
})
it('uses platform modifiers', () => {
  for (const c of [mac, pc]) {
    const mod = c.mac ? { metaKey: true } : { ctrlKey: true }
    expect(shortcut({ ...mod, key: 'Z' }, c)).toBe('undo')
    expect(shortcut({ ...mod, key: 'z', shiftKey: true }, c)).toBe('redo')
    expect(shortcut({ ...mod, key: 'd' }, c)).toBe('duplicate')
    expect(shortcut({ ...mod, key: 's' }, c)).toBe('save')
    expect(shortcut({ ...mod, key: 'r' }, c)).toBeUndefined()
    expect(shortcut({ ...mod, key: 'z' }, { mac: !c.mac })).toBeUndefined()
  }
  expect(shortcut({ ctrlKey: true, key: 'y' }, pc)).toBe('redo')
})
it('protects typing, composition and dialogs', () => {
  const field = { ...pc, editable: true }
  expect(shortcut({ key: 'Escape' }, field)).toBe('blur')
  expect(shortcut({ key: 's', ctrlKey: true }, field)).toBe('save')
  for (const key of ['r', 'Delete', 'ArrowUp', '?', '1']) {
    expect(shortcut({ key }, field)).toBeUndefined()
    for (const guard of [{ altKey: true }, { isComposing: true }, { keyCode: 229 }])
      expect(shortcut({ key, ...guard }, pc)).toBeUndefined()
  }
  expect(shortcut({ key: 'Escape' }, { ...pc, modal: true })).toBeUndefined()
  expect(shortcut({ key: 'Delete' }, { ...pc, help: true })).toBeUndefined()
  for (const key of ['Escape', '?']) expect(shortcut({ key }, { ...pc, help: true })).toBe('help')
})
it('leaves walk controls to Viewer', () => {
  for (const key of ['Escape', 'ArrowRight', 'w', 'a', 's', 'd'])
    expect(shortcut({ key }, { ...pc, walking: true })).toBeUndefined()
})

it('reserves orbit arrows for the camera without changing Escape', () => {
  const viewer = { ...pc, viewer: true }
  expect(shortcut({ key: 'ArrowUp' }, viewer)).toBeUndefined()
  expect(shortcut({ key: 'ArrowLeft', shiftKey: true }, viewer)).toBeUndefined()
  expect(shortcut({ key: 'Escape' }, viewer)).toBe('cancel')
})
