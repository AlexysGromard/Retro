import 'maplibre-gl/dist/maplibre-gl.css'
import { useEffect, useMemo, useRef, useState } from 'react'
import MapGL, { AttributionControl, Layer, Marker, NavigationControl, Source, type MapRef } from 'react-map-gl/maplibre'
import type { Coordonnees, Trajet } from '../../donnees/types'
import styles from './CarteInteractive.module.css'
import { dansZone, ouvrirFond, styleCarte, TEXTES_CARTE, type Zone } from './fond'

/** Vue de départ : la voiture et tous les trajets, ou la voiture seule s'il n'y a pas de trajet. */
function vueInitiale(voiture: Coordonnees, trajets: Trajet[]) {
  const points = [voiture, ...trajets.flatMap((t) => [t.depart, t.arrivee])]
  if (points.length === 1) return { longitude: voiture[0], latitude: voiture[1], zoom: 14 }
  const lons = points.map((p) => p[0]), lats = points.map((p) => p[1])
  return {
    bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]] as [Coordonnees, Coordonnees],
    fitBoundsOptions: { padding: 56, maxZoom: 15 },
  }
}

/** Carte de la position et des trajets, chargée à part par CartePosition. */
export default function CarteInteractive({ voiture, trajets, choisi }: {
  voiture: Coordonnees
  trajets: Trajet[]
  choisi: Trajet | undefined
}) {
  /** Zone du fond de carte : undefined pendant le chargement, null s'il est absent */
  const [zone, setZone] = useState<Zone | null>()
  const carte = useRef<MapRef>(null)
  const cadre = useRef(choisi?.id)
  const style = useMemo(() => styleCarte(), [])

  useEffect(() => {
    let actif = true
    void ouvrirFond().then((z) => actif && setZone(z))
    return () => { actif = false }
  }, [])

  // Suit la voiture quand un nouveau relevé la déplace, sauf si l'utilisateur regarde un trajet plus ancien
  const [longitude, latitude] = voiture
  const dernierChoisi = choisi === trajets[0]
  const centre = useRef(`${longitude},${latitude}`)
  useEffect(() => {
    const nouveau = `${longitude},${latitude}`
    if (nouveau === centre.current) return
    centre.current = nouveau
    if (dernierChoisi) carte.current?.easeTo({ center: [longitude, latitude], duration: 600 })
  }, [longitude, latitude, dernierChoisi])

  // Cadre un trajet quand il devient le trajet choisi, mais pas à chaque relecture des données.
  // Celui du départ est déjà visible dans la vue de départ.
  useEffect(() => {
    if (!choisi || choisi.id === cadre.current) return
    cadre.current = choisi.id
    const [lon1, lat1] = choisi.depart, [lon2, lat2] = choisi.arrivee
    carte.current?.fitBounds(
      [[Math.min(lon1, lon2), Math.min(lat1, lat2)], [Math.max(lon1, lon2), Math.max(lat1, lat2)]],
      { padding: 64, maxZoom: 15, duration: 600 },
    )
  }, [choisi])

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
        La voiture est en dehors du fond de carte téléchargé. Le fichier README explique comment choisir une autre zone.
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
          layout={{ 'line-cap': 'round' }} paint={{ 'line-color': '#8a889a', 'line-width': 2.5, 'line-dasharray': [1.5, 2] }} />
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
