// Fond de carte servi par Rétro lui-même (ENF-36) : un fichier PMTiles des données OpenStreetMap,
// mis en forme par le style sombre de Protomaps. outils/carte.sh télécharge ces fichiers.
import { layers, namedFlavor } from '@protomaps/basemaps'
import { addProtocol, setWorkerUrl, type StyleSpecification } from 'maplibre-gl'
// Vite empaquette le worker de MapLibre avec ses dépendances ; sans cela, MapLibre ne le trouve pas
import urlWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { PMTiles, Protocol } from 'pmtiles'
import type { Coordonnees } from '../../donnees/types'

const FICHIER = '/carte/fond.pmtiles'

setWorkerUrl(urlWorker)

const protocole = new Protocol()
addProtocol('pmtiles', protocole.tile)

/** Zone couverte par le fichier de tuiles, ou null s'il est absent. À appeler avant d'afficher la carte. */
export async function ouvrirFond(): Promise<Zone | null> {
  const archive = new PMTiles(new URL(FICHIER, location.origin).href)
  try {
    const { minLon, minLat, maxLon, maxLat } = await archive.getHeader()
    protocole.add(archive)
    return { minLon, minLat, maxLon, maxLat }
  } catch {
    return null
  }
}

export interface Zone { minLon: number; minLat: number; maxLon: number; maxLat: number }

export const dansZone = ([lon, lat]: Coordonnees, z: Zone) =>
  lon >= z.minLon && lon <= z.maxLon && lat >= z.minLat && lat <= z.maxLat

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
