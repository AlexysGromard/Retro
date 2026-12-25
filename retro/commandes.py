"""Appel de phares et klaxon (EF-31, EF-32).

Le site ne peut pas ouvrir l'accès My Renault : il écrit une demande dans la base, et le collecteur l'envoie. Une commande
agit sur une vraie voiture, d'où ces règles :

- une seule par minute et par voiture, même si deux comptes la suivent (ENF-06) ;
- une demande vite périmée : la voiture ne klaxonne pas une heure plus tard, au redémarrage de Rétro ;
- jamais deux envois : elle est marquée « en_cours » avant de partir, et n'est plus reprise ensuite. Si la réponse se perd,
  on dit seulement que la voiture l'a peut-être reçue.
"""

import sqlite3
import time
from dataclasses import dataclass
from typing import Literal, get_args

from renault_api.kamereon.models import get_model_endpoint

from retro.defis import Refus

Commande = Literal["phares", "klaxon"]
Resultat = Literal["en_attente", "envoyee", "refusee", "indisponible", "sans_reponse", "non_envoyee"]
# Leur nom dans renault-api, qui connaît les modèles qui les refusent
ADRESSES: dict[Commande, str] = {"phares": "actions/lights-start", "klaxon": "actions/horn-start"}

INTERVALLE = 60
# Le collecteur regarde chaque seconde. Au-delà, la personne n'attend plus : rien ne doit partir.
DUREE_DEMANDE = 15
# Pour ouvrir la connexion à Renault, compris dans la durée ci-dessus
DELAI_CONNEXION = 5
DELAI_RENAULT = 30
# Renault a dit que la voiture n'accepte pas cette commande : ne plus la proposer pendant une semaine
DUREE_REFUS = 7 * 24 * 3600


@dataclass(frozen=True)
class Derniere:
    numero: int
    commande: Commande
    resultat: Resultat


@dataclass(frozen=True)
class Commandes:
    possibles: list[Commande]
    attente: int  # secondes avant de pouvoir en envoyer une autre
    derniere: Derniere | None


def maintenant() -> int:
    return int(time.time())


def _constater(resultat: str, demandee_le: int) -> Resultat:
    """Ce que l'on peut dire d'une commande, même si le collecteur s'est arrêté avant d'écrire la suite."""
    age = maintenant() - demandee_le
    if resultat == "demandee":
        return "non_envoyee" if age > DUREE_DEMANDE else "en_attente"
    if resultat == "en_cours":
        return "sans_reponse" if age > DUREE_DEMANDE + DELAI_RENAULT + 5 else "en_attente"
    return resultat


# Côté site


def lire(cnx: sqlite3.Connection, vehicule: int) -> Commandes:
    vin, modele, pilotable = cnx.execute(
        "SELECT vin, code_modele, suivi AND presente AND EXISTS (SELECT 1 FROM connexions_renault AS c "
        "WHERE c.utilisateur_id = vehicules.utilisateur_id AND acces IS NOT NULL AND statut = 'active') "
        "FROM vehicules WHERE id = ?",
        (vehicule,),
    ).fetchone()
    refusees = {
        commande
        for commande, in cnx.execute(
            "SELECT commande FROM commandes WHERE vehicule_id = ? AND resultat = 'indisponible' AND demandee_le > ?",
            (vehicule, maintenant() - DUREE_REFUS),
        )
    }
    recentes = cnx.execute(
        "SELECT resultat, demandee_le FROM commandes JOIN vehicules ON vehicules.id = vehicule_id WHERE vin = ? AND demandee_le > ?",
        (vin, maintenant() - INTERVALLE),
    ).fetchall()
    # Celles qui ne sont jamais parties ne comptent pas
    dates = [date for resultat, date in recentes if _constater(resultat, date) != "non_envoyee"]
    derniere = cnx.execute(
        "SELECT id, commande, resultat, demandee_le FROM commandes WHERE vehicule_id = ? ORDER BY id DESC LIMIT 1", (vehicule,)
    ).fetchone()
    return Commandes(
        possibles=[c for c in get_args(Commande) if pilotable and c not in refusees and get_model_endpoint(modele, ADRESSES[c])],
        # Un ancien propriétaire ne doit pas savoir quand le nouveau utilise la voiture
        attente=min(max(dates) + INTERVALLE - maintenant(), INTERVALLE) if dates and pilotable else 0,
        derniere=derniere and Derniere(derniere[0], derniere[1], _constater(derniere[2], derniere[3])),
    )


def demander(cnx: sqlite3.Connection, vehicule: int, commande: Commande) -> int:
    """À appeler dans une transaction d'écriture : deux demandes simultanées ne passent pas ensemble. Renvoie son numéro."""
    etat = lire(cnx, vehicule)
    if commande not in etat.possibles:
        raise Refus("Cette commande n'est pas disponible pour cette voiture en ce moment.", 409)
    if etat.attente:
        raise Refus(f"Une commande a déjà été envoyée à cette voiture. Attendez {etat.attente} s.", 429)
    return cnx.execute(
        "INSERT INTO commandes (vehicule_id, commande, demandee_le) VALUES (?, ?, ?)", (vehicule, commande, maintenant())
    ).lastrowid


# Côté collecteur


def demandees(cnx: sqlite3.Connection, connexion: int) -> list[tuple[int, str, Commande, int]]:
    """Commandes à envoyer avec cet accès My Renault : numéro, VIN, commande et date de la demande."""
    return cnx.execute(
        "SELECT commandes.id, vin, commande, demandee_le FROM commandes JOIN vehicules ON vehicules.id = vehicule_id "
        "JOIN connexions_renault USING (utilisateur_id) "
        "WHERE connexions_renault.id = ? AND suivi AND resultat = 'demandee' AND demandee_le >= ? ORDER BY commandes.id",
        (connexion, maintenant() - DUREE_DEMANDE),
    ).fetchall()


def prendre(cnx: sqlite3.Connection, numero: int) -> bool:
    """À enregistrer avant l'envoi. Faux si la demande a expiré ou a déjà été prise : il ne faut alors rien envoyer."""
    with cnx:
        return bool(
            cnx.execute(
                "UPDATE commandes SET resultat = 'en_cours' WHERE id = ? AND resultat = 'demandee' AND demandee_le >= ?",
                (numero, maintenant() - DUREE_DEMANDE),
            ).rowcount
        )


def noter(cnx: sqlite3.Connection, numero: int, resultat: Resultat) -> None:
    with cnx:
        cnx.execute("UPDATE commandes SET resultat = ? WHERE id = ?", (resultat, numero))
