type Key = Pick<KeyboardEvent, 'key'> &
  Partial<
    Pick<KeyboardEvent, 'code' | 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey' | 'isComposing' | 'keyCode'>
  >
type Context = {
  mac: boolean
  editable?: boolean
  walking?: boolean
  viewer?: boolean
  help?: boolean
  modal?: boolean
}

export function shortcut(e: Key, c: Context) {
  if (e.altKey || e.isComposing || e.keyCode === 229 || c.modal) return
  const k = e.key.toLowerCase(),
    shift = e.shiftKey
  const question = k === '?' || (shift && (k === '/' || e.code === 'Slash'))
  if (c.help)
    return k === 'escape' || (question && !e.metaKey && !e.ctrlKey && !c.editable) ? 'help' : undefined
  if (k === 'escape') return c.editable ? 'blur' : c.walking ? undefined : 'cancel'
  if (e.ctrlKey && !e.metaKey && k === 'y' && !shift && !c.editable) return 'redo'
  if (e.metaKey || e.ctrlKey) {
    if (c.mac ? !e.metaKey || e.ctrlKey : !e.ctrlKey || e.metaKey) return
    if (k === 's' && !shift) return 'save'
    if (c.editable) return
    if (k === 'z') return shift ? 'redo' : 'undo'
    if (k === 'd' && !shift) return 'duplicate'
    return
  }
  if (c.editable) return
  if (question) return 'help'
  if (k === 'r') return shift ? 'leftRotate' : 'rightRotate'
  if (!c.viewer && !c.walking && ['arrowup', 'arrowdown', 'arrowright', 'arrowleft'].includes(k))
    return shift ? 'largeNudge' : 'nudge'
  if (k === '+' || k === '=' || e.code === 'Equal') return 'zoomIn'
  if (shift) return
  if (k === '-' || e.code === 'Minus') return 'zoomOut'
  if (k === '0' || e.code === 'Digit0') return 'fit'
  if (k === '1' || e.code === 'Digit1') return 'edit'
  if (k === '2' || e.code === 'Digit2') return '3d'
  if (k === '3' || e.code === 'Digit3') return 'elevations'
  if (k === 'delete' || k === 'backspace') return 'delete'
}
