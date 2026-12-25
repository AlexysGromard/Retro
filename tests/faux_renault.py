"""Faux Renault, sur cet ordinateur : connexion avec code, voitures et données inventées. La vraie bibliothèque l'appelle."""

import asyncio
import json
import threading
from collections import Counter
from types import SimpleNamespace

from aiohttp import web

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJleHAiOiA0MTAyNDQ0ODAwfQ.c2lnbmF0dXJl"  # valable jusqu'en 2100
MOT_DE_PASSE, CODE = "mot de passe secret", "482913"
CONNECTEE = {"totalMileage": 5689, "fuelAutonomy": 176, "fuelQuantity": 9}


def personne(*voitures, adresses=(), **reste):
    """Compte My Renault : `adresses` pour recevoir un code, demandé dès qu'il y en a une. `erreur` à la connexion."""
    return SimpleNamespace(**({"voitures": dict(voitures), "adresses": adresses, "erreur": None, "code_requis": bool(adresses)} | reste))


class FauxRenault:
    def __init__(self):
        self.comptes = {}  # par identifiant My Renault
        self.jetons = {}  # jeton → identifiant
        self.valides = set()  # appareils où le code a été donné
        self.appels = Counter()
        self.refus = {}  # nom d'un appel → code d'erreur ; pour une seule personne : (nom, identifiant)
        self.envois = []  # adresses à qui un code a été envoyé
        self.commandes = []  # voiture et commande reçue
        self.muet = False  # reçoit les commandes, puis coupe sans répondre
        self.lent = 0
        self.erreurs = []
        self.boucle = asyncio.new_event_loop()
        pret = threading.Event()
        self.fil = threading.Thread(target=self._servir, args=(pret,), daemon=True)
        self.fil.start()
        pret.wait(5)

    def arreter(self):
        self.boucle.call_soon_threadsafe(self.boucle.stop)
        self.fil.join(5)

    def _servir(self, pret):
        asyncio.set_event_loop(self.boucle)
        app = web.Application()
        app.router.add_route("*", "/{chemin:.*}", self._repondre)

        async def ouvrir():
            self.serveur = web.AppRunner(app)
            await self.serveur.setup()
            site = web.TCPSite(self.serveur, "127.0.0.1", 0)
            await site.start()
            self.adresse = f"http://127.0.0.1:{self.serveur.addresses[0][1]}"
            pret.set()

        self.boucle.run_until_complete(ouvrir())
        self.boucle.run_forever()
        self.boucle.run_until_complete(self.serveur.cleanup())

    async def _repondre(self, requete):
        donnees = dict(requete.query) | dict(await requete.post())
        chemin = "/" + requete.match_info["chemin"]
        nom = chemin.rsplit("/", 1)[1]
        self.appels[nom] += 1
        if self.lent:
            await asyncio.sleep(self.lent)
        qui = donnees.get("loginID") or self.jetons.get(donnees.get("login_token")) or donnees.get("regToken", "").removeprefix("reg-")
        if chemin.startswith("/accounts."):
            if code := self.refus.get(nom) or self.refus.get((nom, qui)):
                return self._json({"errorCode": code, "errorDetails": "secret-dans-l-erreur"})
            return getattr(self, nom.replace(".", "_"))(requete, donnees, qui)
        if requete.method != "GET":
            return await self._commander(requete, chemin)
        qui = qui or chemin.split("/")[4]  # le numéro de personne ou de compte est ici l'identifiant
        if code := self.refus.get(nom) or self.refus.get((nom, qui)):
            return self._json({"errors": [{"errorCode": code, "errorMessage": "refusé"}]}, 500)
        compte = self.comptes[qui]
        if "/persons/" in chemin:
            return self._json({"accounts": [{"accountId": qui, "accountType": "MYRENAULT", "accountStatus": "ACTIVE"}]})
        if nom == "vehicles":
            return self._json({"accountId": qui, "country": "FR", "vehicleLinks": [
                {"vin": vin, "status": "ACTIVE", "vehicleDetails": {"vin": vin, "model": {"code": "X", "label": v["modele"]},
                    "energy": {"code": "GASLN", "label": "ESSENCE"}, "assets": v["assets"]}} for vin, v in compte.voitures.items()]})
        vin = chemin.split("/cars/")[1].split("/")[0]
        self.appels[nom, vin] += 1
        donnees = compte.voitures[vin].get(nom)
        if donnees is None:
            return self._json({"errors": [{"errorCode": "err.func.wired.notFound", "errorMessage": "absent"}]}, 404)
        return self._json({"data": {"id": vin, "attributes": donnees}})

    async def _commander(self, requete, chemin):
        """Seules écritures permises à Rétro : le klaxon et l'appel de phares."""
        demande = (await requete.json())["data"]
        assert requete.method == "POST" and chemin.endswith("/actions/horn-lights"), f"Rétro ne doit pas appeler {chemin}"
        assert demande["type"] == "HornLights" and demande["attributes"]["action"] == "start"
        if code := self.refus.get("horn-lights"):
            return self._json({"errors": [{"errorCode": code, "errorMessage": "refusé"}]}, 500)
        self.commandes.append((chemin.split("/cars/")[1].split("/")[0], demande["attributes"]["target"]))
        if self.muet:
            requete.transport.close()
        return self._json({"data": demande | {"id": "commande"}})

    def _json(self, contenu, statut=200):
        return web.Response(text=json.dumps(contenu), status=statut, content_type="application/json")

    def _ok(self, **contenu):
        return self._json({"errorCode": 0} | contenu)

    def accounts_login(self, requete, donnees, qui):
        compte = self.comptes.get(qui)
        if not compte or donnees["password"] != MOT_DE_PASSE:
            return self._json({"errorCode": 403042, "errorDetails": "Invalid LoginID"})
        if compte.erreur:
            return self._json({"errorCode": compte.erreur, "errorDetails": "secret-dans-l-erreur"})
        if compte.code_requis and (requete.cookies.get("gmid"), qui) not in self.valides:
            return self._json({"errorCode": 403101, "errorDetails": "Pending", "regToken": f"reg-{qui}"})
        jeton = f"jeton-secret-{len(self.jetons)}"
        self.jetons[jeton] = qui
        return self._ok(sessionInfo={"cookieValue": jeton})

    def accounts_webSdkBootstrap(self, requete, donnees, qui):
        reponse = self._ok()
        reponse.set_cookie("gmid", f"appareil-secret-{self.appels['accounts.webSdkBootstrap']}")
        reponse.set_cookie("ucid", "ucid")
        return reponse

    def accounts_tfa_initTFA(self, requete, donnees, qui):
        return self._ok(gigyaAssertion=f"assertion-secrete-{qui}")

    def _designe(self, donnees):
        return donnees["gigyaAssertion"].removeprefix("assertion-secrete-")

    def accounts_tfa_email_getEmails(self, requete, donnees, qui):
        adresses = self.comptes[self._designe(donnees)].adresses
        return self._ok(emails=[{"id": f"id-{i}", "obfuscated": a, "lastVerification": None} for i, a in enumerate(adresses)])

    def accounts_tfa_email_sendVerificationCode(self, requete, donnees, qui):
        adresse = self.comptes[self._designe(donnees)].adresses[int(donnees["emailID"].removeprefix("id-"))]
        self.envois.append(adresse)
        return self._ok(phvToken=f"phv-secret-{len(self.envois)}")

    def accounts_tfa_email_completeVerification(self, requete, donnees, qui):
        # Seul le dernier code envoyé est bon
        if donnees["code"] != CODE or donnees["phvToken"] != f"phv-secret-{len(self.envois)}":
            return self._json({"errorCode": 400006, "errorDetails": "Invalid code"})
        return self._ok(providerAssertion="preuve-secrete")

    def accounts_tfa_finalizeTFA(self, requete, donnees, qui):
        self.valides.add((requete.cookies.get("gmid"), qui))
        return self._ok()

    def accounts_logout(self, requete, donnees, qui):
        """Ferme toutes les sessions de la personne, d'après la documentation de SAP."""
        if not qui:
            return self._json({"errorCode": 403005, "errorDetails": "Unauthorized user"})
        self.jetons = {jeton: q for jeton, q in self.jetons.items() if q != qui}
        return self._ok()

    def accounts_getJWT(self, requete, donnees, qui):
        if not qui:
            return self._json({"errorCode": 403005, "errorDetails": "Unauthorized user"})
        return self._ok(id_token=JWT)

    def accounts_getAccountInfo(self, requete, donnees, qui):
        return self._ok(data={"personId": qui}) if qui else self._json({"errorCode": 403005, "errorDetails": "Unauthorized user"})


def voiture(vin, modele="Clio", transmet=True, image=None):
    donnees = {"cockpit": CONNECTEE, "location": {"gpsLatitude": 47.2, "gpsLongitude": -1.5, "lastUpdateTime": "2026-12-09T08:00:00Z"}}
    rendus = [{"resolutionType": f"ONE_MYRENAULT_{taille}", "url": image} for taille in ("SMALL", "LARGE")]
    assets = [{"assetType": "PICTURE", "renditions": rendus}] if image else []
    return vin, {"modele": modele, "assets": assets} | (donnees if transmet else {})
