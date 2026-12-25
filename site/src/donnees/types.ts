// Formes des données affichées par le site. src/donnees/api.ts les construit à partir des réponses de l'API.

export interface Vehicule {
  id: number
  modele: string
  /** false si le véhicule ne transmet aucune donnée (EF-42) */
  connecte: boolean
  /** true si My Renault a donné une image de cette voiture, à lire avec adresseImage() */
  image: boolean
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

/** Ce que la voiture a transmis pendant une période ; null pour ce qui n'a pas pu être lu */
export interface Releve {
  depuis: Date
  jusqua: Date
  kilometrage: number | null
  position: { coordonnees: Coordonnees; transmiseLe: Date | null } | null
}

/** Tout ce que Rétro sait d'un relevé */
export interface ReleveComplet extends Releve {
  autonomieKm: number | null
  carburantL: number | null
  /** La voiture a transmis sa position, mais ce navigateur n'a pas la clé qui l'ouvre */
  positionFermee: boolean
}

/** Trajet reconstitué par src/donnees/trajets.ts : ses heures sont toujours estimées */
export interface Trajet {
  id: string
  debut: Date
  fin: Date
  depart: Coordonnees
  arrivee: Coordonnees
  distanceKm: number
  /** Revenue à son point de départ : on ne sait pas où la voiture est allée */
  allerRetour: boolean
  /** Heure de départ déduite de la distance : à afficher sous la forme « vers 8 h » */
  departApproximatif: boolean
  /** Des données ont manqué : le trajet peut en regrouper plusieurs, à signaler clairement */
  coupure: boolean
  /** La voiture n'a pas encore été vue à l'arrêt : le trajet peut encore s'allonger */
  provisoire: boolean
}

export type Commande = 'phares' | 'klaxon'
