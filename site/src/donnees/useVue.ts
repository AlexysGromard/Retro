import { useEffect, useRef, useState } from 'react'

/** Devient vrai quand l'élément arrive à l'écran, et le reste : une animation ne se joue qu'une fois, devant le visiteur. */
export function useVue<T extends Element>() {
  const element = useRef<T>(null)
  const [vue, setVue] = useState(false)
  useEffect(() => {
    if (!element.current || vue) return
    const guetteur = new IntersectionObserver((entrees) => {
      if (entrees.some((e) => e.isIntersecting)) setVue(true)
    }, { rootMargin: '0px 0px -25% 0px' })
    guetteur.observe(element.current)
    return () => guetteur.disconnect()
  }, [vue])
  return { element, vue }
}
