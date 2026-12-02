# URL Monitor

Petit service de supervision HTTP développé pour l'exercice technique Dyneo. Il interroge périodiquement une liste d'URL, conserve l'historique dans SQLite et expose les dernières mesures via une API FastAPI.

## 1. Installation

Prérequis : Python 3.11 ou supérieur et `pip`. Les dépendances directes sont épinglées. Le projet a été vérifié sous Python 3.13.5.

Depuis la racine du projet :

```bash
python -m venv .venv
source .venv/bin/activate  # macOS / Linux
# Windows PowerShell : .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Lancement (configuration `config.json`, URL publiques d'exemple) :

```bash
python -m uvicorn monitor.api:create_app --factory --host 127.0.0.1 --port 8000
```

Le worker démarre immédiatement avec l'application. L'API peut donc répondre avant la fin du premier cycle. Le fichier SQLite et son dossier sont créés automatiquement. Arrêt : `Ctrl+C`.

## 2. Démonstration sans Internet

Après installation, ouvrir deux terminaux, chacun dans la racine du projet et avec l'environnement virtuel activé.

**Terminal A — cibles HTTP locales**

```bash
python scripts/demo_server.py
```

**Terminal B — service de monitoring**

```bash
MONITOR_CONFIG=config.demo.json python -m uvicorn monitor.api:create_app --factory --host 127.0.0.1 --port 8000
```

Sous Windows PowerShell, remplacer la commande du terminal B par :

```powershell
$env:MONITOR_CONFIG = "config.demo.json"
python -m uvicorn monitor.api:create_app --factory --host 127.0.0.1 --port 8000
```

Le scénario local comporte trois cibles, avec un intervalle de 5 s et un timeout de 1 s :

| Cible | Comportement attendu |
|---|---|
| `/ok` | HTTP 200 |
| `/unavailable` | HTTP 503 (réponse reçue, service indisponible) |
| `/slow` | Attend 3 s, donc timeout côté monitor |

Dans un troisième terminal ou le navigateur :

```bash
curl 'http://127.0.0.1:8000/status?limit=1'
```

Documentation interactive : <http://127.0.0.1:8000/docs>. Attendre la fin du premier cycle (environ 1 s dans cette démo) pour voir les trois mesures. Refaire l'appel après 5 s avec `limit=2` pour voir l'historique. Arrêter et relancer le terminal B : les anciennes mesures sont conservées. Le serveur de démo n'est pas une dépendance du service de monitoring.

## 3. Configuration

`config.json` est utilisé par défaut. La variable d'environnement `MONITOR_CONFIG` permet de sélectionner un autre fichier JSON. Les chemins relatifs, y compris la base, sont résolus par rapport au répertoire de lancement. Les modifications nécessitent un redémarrage.

```json
{
  "urls": ["https://example.com", "https://www.iana.org/"],
  "interval_seconds": 60,
  "timeout_seconds": 5,
  "max_concurrency": 5,
  "database_path": "data/checks.sqlite3"
}
```

| Clé | Rôle | Défaut si omise |
|---|---|---|
| `urls` | Liste non vide d'URL HTTP(S), sans doublons exacts, identifiants intégrés ni fragments | Obligatoire |
| `interval_seconds` | Intervalle cible entre débuts de cycles (strictement positif) | 60 |
| `timeout_seconds` | Durée maximale visée pour une requête, hors attente du sémaphore | 5 |
| `max_concurrency` | Nombre maximum de requêtes simultanées | 5 |
| `database_path` | Fichier SQLite persistant | `data/checks.sqlite3` |

Une configuration invalide fait échouer le démarrage, plutôt que d'exécuter silencieusement un worker mal configuré. Les URL sont administrées localement ; aucune URL fournie par un client de l'API n'est interrogée.

## 4. Contrat de l'API

`GET /status?limit=5` : les `limit` dernières vérifications **par URL actuellement configurée**, de la plus récente insérée à la plus ancienne. `limit` est optionnel (5 par défaut, entre 1 et 100 inclus). Un paramètre invalide retourne HTTP 422. L'API renvoie HTTP 200 si la lecture réussit, indépendamment de la santé des cibles ; HTTP 503 si la lecture SQLite échoue.

Exemple de réponse (valeurs illustratives) :

```json
{
  "targets": [
    {
      "url": "http://127.0.0.1:9000/ok",
      "checks": [
        {
          "url": "http://127.0.0.1:9000/ok",
          "status_code": 200,
          "response_time_ms": 4.8,
          "checked_at": "2026-12-02T20:00:00.000Z",
          "error": null
        }
      ]
    },
    {
      "url": "http://127.0.0.1:9000/slow",
      "checks": [
        {
          "url": "http://127.0.0.1:9000/slow",
          "status_code": null,
          "response_time_ms": 1001.5,
          "checked_at": "2026-12-02T20:00:01.000Z",
          "error": "timeout"
        }
      ]
    }
  ]
}
```

- `status_code` : code HTTP réel, y compris 3xx, 4xx, 5xx ; `null` si aucune mesure HTTP exploitable n'a pu être obtenue. Un 503 reçu est une réponse HTTP, pas une exception réseau.
- `response_time_ms` : temps entre le début de la requête et la réception des en-têtes (ou l'échec), en millisecondes, calculé avec une horloge monotone. Ne mesure ni le téléchargement du corps ni l'attente dans la file du sémaphore. Peut inclure DNS, connexion, TLS et attente serveur. Pour un échec, c'est un temps jusqu'à l'échec, pas une latence serveur.
- `checked_at` : horodatage UTC ISO 8601 à la fin de la vérification, indépendant de l'horloge monotone.
- `error` : `null`, `timeout` ou `network_error` (connexion, DNS, TLS, protocole, etc.). Aucun faux code HTTP n'est inventé.
- Une cible sans mesure est présente avec `checks: []`. Les URL retirées de la configuration restent en base, mais ne figurent plus dans la réponse.

L'API ne déclenche jamais de nouvelles requêtes vers les cibles. Elle lit uniquement la dernière ronde enregistrée et son historique.

## 5. Architecture et choix de conception

```text
config.json ──> Settings ──> FastAPI lifespan
                                  │
                          worker asynchrone
                                  │
                        HTTPX + sémaphore
                         ┌─────┼─────┐
                       URL A  URL B  URL C
                         └─────┼─────┘
                        CheckResult[]
                                  │ écriture transactionnelle
                               SQLite
                                  │ lecture indexée
                            GET /status ──> JSON
```

| Module | Responsabilité |
|---|---|
| `monitor/config.py` | Charger et valider les paramètres |
| `monitor/models.py` | Types de données partagés |
| `monitor/checker.py` | Exécuter une vérification et mesurer le résultat |
| `monitor/worker.py` | Planifier les cycles et borner le parallélisme |
| `monitor/storage.py` | Initialiser SQLite, enregistrer et lire les mesures |
| `monitor/api.py` | Cycle de vie FastAPI, validation du paramètre et endpoint |

**Worker.** Un seul processus Uvicorn héberge un worker de monitoring et l'API. Le worker démarre via le lifespan FastAPI. Le cycle commence immédiatement, crée une tâche par URL, limite les requêtes simultanées avec `asyncio.Semaphore`, puis écrit toutes les mesures ensemble. Une exception réseau est transformée en mesure d'échec ; elle n'annule pas les autres cibles. `TaskGroup` annule les tâches sœurs en cas d'erreur de programmation inattendue. Le délai avant le cycle suivant est `max(0, intervalle - durée_du_cycle)` ; si la durée dépasse l'intervalle, le suivant commence sans attente, mais jamais en chevauchement. L'intervalle est donc un objectif, pas une garantie temps réel. Le timeout total est borné via `asyncio.timeout`, en plus des timeouts HTTPX. Les attentes du scheduler et les opérations SQLite peuvent ajouter du délai.

**HTTP.** GET avec lecture des en-têtes uniquement, plutôt que HEAD (pas toujours supporté) ou téléchargement du corps (inutile pour cet exercice). Le client HTTPX est partagé entre les cycles pour réutiliser les connexions quand possible. Les redirections ne sont pas suivies : un 301/302 est enregistré tel quel, sans ajouter une cible implicite. Vérification TLS activée par défaut ; les proxies d'environnement ne sont pas utilisés (`trust_env=False`). Pas de retries immédiats : ils masqueraient une partie des indisponibilités et fausseraient la mesure de temps ; le prochain cycle sert de nouvelle observation.

**SQLite.** Choisi pour sa persistance locale, son absence de service externe et ses transactions. L'index `(url, id DESC)` permet des lectures récentes ciblées. WAL facilite la lecture pendant l'écriture ; chaque opération ouvre et ferme sa connexion (pas de connexion partagée entre threads). `asyncio.to_thread` évite de bloquer la boucle asynchrone pendant les opérations SQLite synchrones. L'écriture par cycle est atomique : si elle échoue, le cycle complet est perdu et le worker réessaie une écriture au cycle suivant. Une transaction de lecture fournit un instantané cohérent pour toutes les URL. Les requêtes SQL sont paramétrées. L'ordre par identifiant d'insertion est stable, même si deux timestamps coïncident ou si l'horloge système change.

**Cycle de vie.** La base est initialisée avant le démarrage du worker. Lors de l'arrêt, la tâche est annulée et attendue avant fermeture du client HTTP. Un cycle en cours peut être interrompu ; une écriture SQLite déjà envoyée dans un thread peut néanmoins se terminer. Aucun mécanisme de reprise de cycle incomplet n'est prévu.

## 6. Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Les 24 cas automatisés couvrent : validation de configuration, codes 200/302/404/503, non-suivi des redirections, timeout réel de coroutine, exceptions de transport, persistance, ordre, limite, rollback transactionnel, concurrence bornée, cycles périodiques sans chevauchement, intégration de l'API et validation HTTP. HTTPX MockTransport simule les réponses sans Internet ; SQLite utilise des fichiers temporaires ; `TestClient` exécute le véritable lifespan FastAPI. Les tests temporels utilisent des échéances bornées, non une assertion de latence exacte.

Vérification manuelle complémentaire : deux cycles HTTP réels sur les cibles locales, retour des trois états attendus et conservation des anciennes mesures après redémarrage du service. Les temps de réponse ne constituent pas un benchmark de performance.

## 7. Compromis et évolutions

Le périmètre est volontairement limité à un petit service, comme demandé. Le code est conçu pour être compris et modifié facilement, sans infrastructure superflue.

| Limite actuelle | Évolution si nécessaire |
|---|---|
| Un seul processus / un seul worker | Séparer API et worker ; ordonnanceur ou coordination distribuée avant plusieurs réplicas. Ne pas lancer Uvicorn avec `--workers > 1` : cela dupliquerait le monitoring. |
| Historique sans rétention, stockage croissant | Politique de rétention et purge indexée ; PostgreSQL si débit ou déploiement multi-instance l'exige. À 60 s, environ 1 440 mesures par cible et par jour (hors interruptions). |
| Cycles publiés par lot | Écriture par résultat si une fraîcheur immédiate est indispensable ; pagination/limite globale pour un grand nombre de cibles. |
| Pas d'authentification, service lié à localhost | Authentification, TLS côté API et contrôle d'accès si exposition externe. Si la configuration devient non fiable, protections SSRF (contrôle de destinations/IP, DNS et egress). |
| Pas de métrique de fraîcheur, alerte ou supervision du worker | Exposer dernier cycle réussi, âge des mesures, métriques/alertes et supervision externe. Une panne inattendue du worker peut laisser l'API servir des données anciennes. |
| GET en-têtes uniquement | Ajouter contrôle de contenu ou suivi de redirection en option si le besoin le justifie. |

## 8. Arborescence

```text
monitor/            # Service Python
  api.py
  checker.py
  config.py
  models.py
  storage.py
  worker.py
tests/              # Tests unitaires et d'intégration
scripts/demo_server.py
config.json         # Configuration standard
config.demo.json    # Démonstration locale
requirements.txt
requirements-dev.txt
pyproject.toml
README.md
```
