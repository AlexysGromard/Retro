// Formes des données affichées par le site. src/donnees/api.ts les construit à partir des réponses de l'API.

export interface Vehicule {
  id: number
  modele: string
  /** false si le véhicule n'a jamais transmis de données (EF-42) */
  connecte: boolean
}

/** Coordonnées dans l'ordre de MapLibre : [longitude, latitude] */
export type Coordonnees = [number, number]

/** Dernier état connu ; null pour ce que le véhicule ne transmet pas */
export interface EtatVehicule {
  /** Dernière lecture des données du véhicule */
  releveLe: Date
  kilometrage: number | null
  autonomieKm: number | null
  carburantL: number | null
  position: { coordonnees: Coordonnees; transmiseLe: Date | null } | null
}

/** Période pendant laquelle le kilométrage n'a pas changé */
export interface PalierKilometrage {
  kilometrage: number
  depuis: Date
  jusqua: Date
}

/** Kilométrage en fin de journée. Les jours sans information n'ont pas de point. */
export interface PointKilometrage {
  jour: Date
  kilometrage: number
  /** Point de départ : le tout premier relevé, placé la veille pour que la distance du premier jour soit comptée */
  premierReleve?: boolean
}

export interface Trajet {
  id: string
  debut: Date
  fin: Date
  depart: Coordonnees
  arrivee: Coordonnees
  distanceKm: number
}

export type Commande = 'phares' | 'klaxon'
