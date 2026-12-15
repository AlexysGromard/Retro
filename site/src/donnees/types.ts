// Formes des données affichées par le site. Elles suivent la base du collecteur (retro/base.py)
// et seront renvoyées par l'API.

export interface Vehicule {
  id: number
  modele: string
  /** false si le véhicule ne transmet aucune donnée (EF-42) */
  connecte: boolean
}

/** Coordonnées dans l'ordre de MapLibre : [longitude, latitude] */
export type Coordonnees = [number, number]

export interface EtatVehicule {
  /** Dernière lecture des données du véhicule */
  releveLe: Date
  kilometrage: number
  autonomieKm: number | null
  carburantL: number | null
  position: { coordonnees: Coordonnees; transmiseLe: Date } | null
}

/** Kilométrage en fin de journée, un point par jour, même sans trajet */
export interface PointKilometrage {
  jour: Date
  kilometrage: number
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
