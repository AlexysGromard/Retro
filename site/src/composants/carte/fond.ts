// Fond de carte servi par Rétro lui-même (ENF-36) : un fichier PMTiles des données OpenStreetMap,
// mis en forme par le style sombre de Protomaps. outils/carte.sh télécharge ces fichiers.
import { layers, namedFlavor } from '@protomaps/basemaps'
import { addProtocol, setWorkerUrl, type StyleSpecification } from 'maplibre-gl'
// Vite empaquette le worker de MapLibre avec ses dépendances ; sans cela, MapLibre ne le trouve pas
import urlWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { PMTiles, Protocol } from 'pmtiles'

const FICHIER = '/carte/fond.pmtiles'

setWorkerUrl(urlWorker)

const protocole = new Protocol()
addProtocol('pmtiles', protocole.tile)

/** Vérifie que le fichier de tuiles est présent avant d'afficher la carte. */
export async function fondDisponible(): Promise<boolean> {
  const archive = new PMTiles(new URL(FICHIER, location.origin).href)
  try {
    await archive.getHeader()
    protocole.add(archive)
    return true
  } catch {
    return false
  }
}

export function styleCarte(): StyleSpecification {
  const origine = location.origin
  return {
    version: 8,
    glyphs: `${origine}/carte/polices/{fontstack}/{range}.pbf`,
    sprite: `${origine}/carte/sprites/v4/dark`,
    sources: {
      protomaps: {
        type: 'vector',
        url: `pmtiles://${origine}${FICHIER}`,
        attribution: '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a>',
      },
    },
    layers: layers('protomaps', namedFlavor('dark'), { lang: 'fr' }),
  }
}

/** Textes de MapLibre en français */
export const TEXTES_CARTE = {
  'NavigationControl.ZoomIn': 'Zoomer',
  'NavigationControl.ZoomOut': 'Dézoomer',
  'AttributionControl.ToggleAttribution': 'Afficher les crédits',
  'CooperativeGesturesHandler.WindowsHelpText': 'Ctrl + molette pour zoomer sur la carte',
  'CooperativeGesturesHandler.MacHelpText': '⌘ + molette pour zoomer sur la carte',
  'CooperativeGesturesHandler.MobileHelpText': 'Deux doigts pour déplacer la carte',
}
