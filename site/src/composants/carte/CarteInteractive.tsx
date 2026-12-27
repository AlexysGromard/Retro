import 'maplibre-gl/dist/maplibre-gl.css'
import { useEffect, useMemo, useRef, useState } from 'react'
import MapGL, { AttributionControl, Layer, Marker, NavigationControl, Source, type MapRef } from 'react-map-gl/maplibre'
import type { Coordonnees, Trajet } from '../../donnees/types'
import styles from './CarteInteractive.module.css'
import { dansZone, ouvrirFond, styleCarte, TEXTES_CARTE, type Zone } from './fond'

/** Zoom sur la voiture quand il n'y a aucun trajet à montrer */
const SANS_TRAJET = 14
const CADRAGE = { padding: 56, maxZoom: 15 }

/** Rectangle qui contient tous ces points. */
function cadreDe(points: Coordonnees[]): [Coordonnees, Coordonnees] {
  const bornes: [Coordonnees, Coordonnees] = [[...points[0]], [...points[0]]]
  for (const point of points) {
    for (const axe of [0, 1]) {
      bornes[0][axe] = Math.min(bornes[0][axe], point[axe])
      bornes[1][axe] = Math.max(bornes[1][axe], point[axe])
    }
  }
  return bornes
}

const extremitesDe = (trajets: Trajet[]) => trajets.flatMap((t) => [t.depart, t.arrivee])

/** Vue de départ : la voiture et tous les trajets, ou la voiture seule s'il n'y a pas de trajet. */
function vueInitiale(voiture: Coordonnees, trajets: Trajet[]) {
  if (trajets.length === 0) return { longitude: voiture[0], latitude: voiture[1], zoom: SANS_TRAJET }
  return { bounds: cadreDe([voiture, ...extremitesDe(trajets)]), fitBoundsOptions: CADRAGE }
}

/** Carte de la position et des trajets, chargée à part par CartePosition. */
export default function CarteInteractive({ voiture, trajets, choisi, vue, suivre }: {
  voiture: Coordonnees
  trajets: Trajet[]
  choisi: Trajet | undefined
  /** Change quand la carte doit montrer d'autres trajets ; null pendant leur chargement */
  vue: string | null
  /** Garder la voiture au centre quand elle bouge */
  suivre: boolean
}) {
  /** Zone du fond de carte : undefined pendant le chargement, null s'il est absent */
  const [zone, setZone] = useState<Zone | null>()
  const carte = useRef<MapRef>(null)
  const aCadrer = choisi ? choisi.id : vue
  const cadre = useRef(aCadrer)
  const style = useMemo(() => styleCarte(), [])

  useEffect(() => {
    let actif = true
    void ouvrirFond().then((z) => actif && setZone(z))
    return () => { actif = false }
  }, [])

  // Suit la voiture quand un nouveau relevé la déplace
  const [longitude, latitude] = voiture
  const centre = useRef(`${longitude},${latitude}`)
  useEffect(() => {
    const nouveau = `${longitude},${latitude}`
    if (nouveau === centre.current) return
    centre.current = nouveau
    if (suivre) carte.current?.easeTo({ center: [longitude, latitude], duration: 600 })
  }, [longitude, latitude, suivre])

  // Cadre le trajet choisi, ou tous ceux de la période, mais pas à chaque relecture des données.
  // Ceux du départ sont déjà visibles dans la vue de départ.
  useEffect(() => {
    if (aCadrer === null || aCadrer === cadre.current) return
    cadre.current = aCadrer
    const montres = choisi ? [choisi] : trajets
    if (montres.length) carte.current?.fitBounds(cadreDe(extremitesDe(montres)), { ...CADRAGE, duration: 600 })
    else carte.current?.easeTo({ center: [longitude, latitude], zoom: SANS_TRAJET, duration: 600 })
  }, [aCadrer, choisi, trajets, longitude, latitude])

  const lignes = useMemo(() => ({
    type: 'FeatureCollection' as const,
    // On ne sait pas où la voiture est allée pendant un aller-retour : pas de tracé
    features: trajets.filter((t) => !t.allerRetour).map((t) => ({
      type: 'Feature' as const,
      properties: { choisi: t.id === choisi?.id },
      geometry: { type: 'LineString' as const, coordinates: [t.depart, t.arrivee] },
    })),
  }), [trajets, choisi])

  const extremites = useMemo(() => ({
    type: 'FeatureCollection' as const,
    features: choisi ? [
      { type: 'Feature' as const, properties: { arrivee: false }, geometry: { type: 'Point' as const, coordinates: choisi.depart } },
      { type: 'Feature' as const, properties: { arrivee: true }, geometry: { type: 'Point' as const, coordinates: choisi.arrivee } },
    ] : [],
  }), [choisi])

  if (zone === undefined) return null
  if (zone === null) {
    return <p className={styles.absent}>Fond de carte absent : lancez <code>outils/carte.sh</code> pour le télécharger.</p>
  }
  if (!dansZone(voiture, zone)) {
    return (
      <p className={styles.absent}>
        La voiture est en dehors du fond de carte téléchargé. Le fichier docs/guide.md explique comment choisir une autre zone.
      </p>
    )
  }

  return (
    <MapGL
      ref={carte}
      mapStyle={style}
      initialViewState={vueInitiale(voiture, trajets)}
      attributionControl={false}
      cooperativeGestures
      locale={TEXTES_CARTE}
      style={{ position: 'absolute', inset: 0 }}
      maxZoom={17}
    >
      <NavigationControl position="top-right" showCompass={false} />
      <AttributionControl position="bottom-right" compact />
      <Source id="trajets" type="geojson" data={lignes}>
        <Layer id="trajets-autres" type="line" filter={['!', ['get', 'choisi']]}
          layout={{ 'line-cap': 'round' }} paint={{
            'line-color': '#8a889a', 'line-width': 2.5, 'line-dasharray': [1.5, 2],
            // Un mois de tracés cacherait le trajet choisi
            'line-opacity': choisi && trajets.length > 10 ? 0.3 : 1,
          }} />
        <Layer id="trajet-choisi" type="line" filter={['get', 'choisi']}
          layout={{ 'line-cap': 'round' }} paint={{ 'line-color': '#ff7a72', 'line-width': 4 }} />
      </Source>
      <Source id="extremites" type="geojson" data={extremites}>
        <Layer id="extremites" type="circle" paint={{
          'circle-radius': 6,
          'circle-color': ['case', ['get', 'arrivee'], '#ff7a72', '#131318'],
          'circle-stroke-color': '#ff7a72',
          'circle-stroke-width': 3,
        }} />
      </Source>
      <Marker longitude={voiture[0]} latitude={voiture[1]} anchor="center">
        <span className={styles.voiture} role="img" aria-label="Position de la voiture"><span className={styles.pouls} /></span>
      </Marker>
    </MapGL>
  )
}
