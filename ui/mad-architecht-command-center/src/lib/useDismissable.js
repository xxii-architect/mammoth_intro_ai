import { useEffect } from 'react'

export default function useDismissable(open, ref, setOpen, triggerRef) {
  useEffect(() => {
    if (!open) return undefined
    const dismissOutside = event => {
      if (ref.current && !ref.current.contains(event.target)) setOpen(false)
    }
    const onKeyDown = event => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      event.preventDefault()
      setOpen(false)
      triggerRef?.current?.focus()
    }
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('focusin', dismissOutside)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('focusin', dismissOutside)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open, ref, setOpen, triggerRef])
}
