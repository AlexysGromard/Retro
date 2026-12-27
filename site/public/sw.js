// Sans réseau, montre « Pas de réseau » au lieu de l'erreur du navigateur. Rien d'autre.
// Ne jamais garder ici une réponse de l'API : elle resterait lisible sur l'appareil, même après une déconnexion.
const CACHE = 'hors-ligne-1' // changer ce nom quand un de ces fichiers change
const FICHIERS = ['/hors-ligne.html', '/hors-ligne.css', '/logo.svg']

self.addEventListener('install', (evenement) => {
  self.skipWaiting()
  evenement.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(FICHIERS.map((f) => new Request(f, { cache: 'reload' })))))
})

self.addEventListener('activate', (evenement) => {
  evenement.waitUntil((async () => {
    for (const nom of await caches.keys()) if (nom !== CACHE) await caches.delete(nom)
    // Le navigateur demande la page sans attendre ce programme
    await self.registration.navigationPreload?.enable()
  })())
})

self.addEventListener('fetch', (evenement) => {
  const { request: demande } = evenement
  if (demande.mode === 'navigate') {
    evenement.respondWith((async () => {
      try {
        return (await evenement.preloadResponse) ?? (await fetch(demande))
      } catch {
        return (await caches.match(FICHIERS[0])) ?? Response.error()
      }
    })())
  } else if (demande.method === 'GET' && FICHIERS.includes(new URL(demande.url).pathname)) {
    evenement.respondWith(fetch(demande).catch(async () => (await caches.match(demande)) ?? Response.error()))
  }
  // Tout le reste, dont l'API et la carte, passe sans ce programme
})
