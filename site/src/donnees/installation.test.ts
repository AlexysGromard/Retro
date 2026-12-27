import { afterEach, describe, expect, it, vi } from 'vitest'
import { appareil } from './installation'
import { telecharger } from './telecharger'

afterEach(() => vi.unstubAllGlobals())

describe('installation', () => {
  it('reconnaît un iPad, qui se fait passer pour un Mac', () => {
    const mac = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/26.0 Safari/605.1.15'
    expect(appareil({ userAgent: mac, maxTouchPoints: 0 })).toBe('ordinateur')
    expect(appareil({ userAgent: mac, maxTouchPoints: 5 })).toBe('iphone')
    expect(appareil({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X)', maxTouchPoints: 5 })).toBe('iphone')
    expect(appareil({ userAgent: 'Mozilla/5.0 (Linux; Android 10; K) Chrome/140.0.0.0 Mobile', maxTouchPoints: 5 })).toBe('android')
  })

  it("d'une application d'iPhone, partage un fichier au lieu de remplacer la page", async () => {
    const share = vi.fn().mockResolvedValue(undefined), click = vi.fn()
    const iphone = { userAgent: 'iPhone', maxTouchPoints: 5, standalone: true, share }
    vi.stubGlobal('navigator', iphone)
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    vi.stubGlobal('document', { createElement: () => ({ click }) })
    expect(await telecharger(new Blob(['x'], { type: 'application/pdf' }), 'codes.pdf')).toBe(true)
    expect(share.mock.calls[0][0].files[0].name).toBe('codes.pdf')
    for (const [nom, attendu] of [['AbortError', true], ['InvalidStateError', false], ['NotAllowedError', false]] as const) {
      share.mockRejectedValueOnce(new DOMException('', nom))
      expect(await telecharger(new Blob(['x']), 'codes.pdf'), nom).toBe(attendu)
    }
    // Les codes de récupération ne se montrent qu'une fois : même refusé, le partage ne quitte pas leur page
    expect(click).not.toHaveBeenCalled()
    vi.stubGlobal('navigator', { ...iphone, standalone: false })
    expect(await telecharger(new Blob(['x']), 'codes.pdf')).toBe(true)
    expect(click).toHaveBeenCalledOnce()
  })
})
