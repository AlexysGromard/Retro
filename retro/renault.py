"""Réponses de Renault que le site et le collecteur doivent reconnaître.

Gigya, de SAP, gère les comptes My Renault. Ses codes d'erreur :
https://help.sap.com/docs/SAP_CUSTOMER_DATA_CLOUD/8b8d6fffe113457094a17701f63e3d6a/683844d3c4b54104b2201efffdf558e3.html
"""

from renault_api.gigya.exceptions import GigyaResponseException

# Les seuls codes que renault-api traite comme une session fermée. Les autres peuvent être une panne passagère.
SESSION_FERMEE = {403005, 403013}
# Renault attend quelque chose de l'utilisateur : inscription ou adresse e-mail à valider, mot de passe à changer…
A_VALIDER = {206001, 206002, 403041, 403100, 403101, 403102}
CAPTCHA = {401020, 401021}
# Trop d'essais : Gigya bloque le compte My Renault, ou l'adresse de l'ordinateur qui héberge Rétro
BLOQUE = 403120


def code_gigya(exc: BaseException) -> int | None:
    """Code donné par Gigya, que renault-api range parfois dans la cause de l'erreur."""
    for erreur in (exc, exc.__cause__):
        if isinstance(erreur, GigyaResponseException):
            return erreur.error_code
    return None


def resumer(exc: BaseException) -> str:
    """Ce qu'un journal peut contenir : le texte d'une erreur peut citer une adresse avec un code ou un jeton, ou un VIN."""
    return str(code_gigya(exc) or getattr(exc, "error_code", None) or type(exc).__name__)
