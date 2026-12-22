# Guide simple — SONFACK SFK

Bot de scalping meme coins, **100 % automatique**. Le déploiement actuel tourne en **MODE DÉMO VIRTUEL – 100 USDT** : solde virtuel, prix Binance réels, aucun ordre envoyé. Le mode compte démo Binance reste disponible plus tard, et le trading réel reste verrouillé.

## Ce que fait le bot

- Il surveille les meme coins USDT de la liste `data/meme_coins.json`.
- Dès qu'une bougie M1 se clôture, les 8 agents décident tout seuls.
- S'ils disent tous OUI, le Maître achète 20 USDT. La Sortie pose le TP/SL.
- Capital du bot : **100 USDT**, même si le compte démo en a plus.
- Objectif du jour : **+30 USDT net**. Ce n'est pas une obligation. Ensuite, plus d'achat jusqu'à minuit, heure du Koweït.

## Les 8 agents

1. **Scout** — bougie M1 verte, volume ≥ 3× la moyenne des 20 précédentes.
2. **Filtre** — liquidité, spread, profondeur, pas déjà envolé.
3. **Marché** — BTC stable.
4. **Tendance** — M5 et M15 haussiers.
5. **Sniper** — seul responsable des entrées et de Fibonacci. Setup C repli Fibonacci, puis A cassure-retest, puis B repli EMA. Un seul achat par signal.
6. **Risque** — 20 USDT, 2 positions max, pauses et arrêt du jour.
7. **Sortie** — seul agent qui vend. TP +2,7 %, SL −1,5 %, puis règles de suivi.
8. **Maître** — seul agent qui achète, tient le journal.

## Hébergement gratuit — Render Francfort

Le déploiement demandé est un service web **Render gratuit**, région **Francfort**, avec **Neon Postgres** pour l'état durable. L'offre gratuite Render s'endort après 15 minutes sans trafic HTTP. Le bot se rappelle lui-même toutes les 5 minutes via `RENDER_EXTERNAL_URL`. Ajoutez aussi un ping externe gratuit.

Le dépôt Origin est privé. Render ne peut pas cloner `origin.cursor.com`. Il faut une URL Git que Render sait lire (GitHub, GitLab ou Bitbucket). Le service existant `sonfack-desk` ne doit pas être remplacé.

### Réglages Render

- Runtime : **Docker** (Dockerfile à la racine)
- Région : **Frankfurt**
- Offre : **Free**
- Health check : `/healthz`
- Branche : `cursor/sonfack-sfk-bot-50ec` tant que `main` ne contient pas encore le bot

Si vous choisissez le runtime Python au lieu de Docker :

- Build : `pip install -r requirements.txt`
- Start : `PYTHONPATH=src python -m sonfack_sfk.main`

### Variables

Obligatoires :

- `DATABASE_URL` : chaîne Neon du projet `sonfack-sfk` (Francfort, `eu-central-1`)
- `DASHBOARD_PASSWORD`

Optionnelles :

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

`EXECUTION_MODE` vaut `PAPER` par défaut. Pour le compte démo Binance plus tard : `EXECUTION_MODE=DEMO_ACCOUNT`, plus `BINANCE_API_KEY` et `BINANCE_API_SECRET`. Le réel reste refusé.

Render fournit tout seul `PORT` et `RENDER_EXTERNAL_URL`.

### Ping externe de secours

Sur [https://cron-job.org](https://cron-job.org) ou [https://uptimerobot.com](https://uptimerobot.com), créez un contrôle HTTP toutes les 5 minutes vers `https://VOTRE-SERVICE.onrender.com/healthz`.

## Ancien hébergement Oracle

La publication Grok Build n'est pas disponible dans cette version. L'hébergement retenu est **Oracle Cloud Always Free**, machine Ampere A1, sans frais si vous restez dans les limites gratuites.

Limite actuelle documentée par Oracle pour un compte Always Free : **2 OCPU et 12 Go de RAM** au total, pas 4 OCPU / 24 Go. Une machine **2 OCPU / 12 Go** suffit largement. Vérifiez l'étiquette **Always Free-eligible** et un coût estimé à **0**.

Binance bloque certaines régions, dont les États-Unis. Choisissez à l'inscription une région d'accueil hors zone bloquée, par exemple **Allemagne centre (Francfort)** si elle est proposée. La région d'accueil ne se change plus ensuite.

### Ce que vous devez faire vous-même

1. Créer le compte Oracle : [https://www.oracle.com/cloud/free/](https://www.oracle.com/cloud/free/). Une carte peut être demandée pour vérifier l'identité. Ne passez pas à une offre payante. Si Oracle propose Pay As You Go, refusez tant que vous voulez rester à 0.
2. Créer la machine :
   - Compute → Instances → Create instance
   - Image : Canonical Ubuntu 24.04, architecture Arm
   - Shape : Ampere, `VM.Standard.A1.Flex`, **2 OCPU**, **12 Go**
   - Confirmer **Always Free-eligible**
   - Réseau public, adresse IPv4 publique
   - Télécharger la clé SSH privée
3. Dans le réseau de la machine, ouvrir les ports **22**, **80** et **443**.
4. Créer un nom gratuit, par exemple sur [https://www.duckdns.org](https://www.duckdns.org), et le faire pointer vers l'IP publique. HTTPS est obligatoire pour l'iPhone.
5. Copier ce projet sur la machine, puis lancer **une seule commande** :

```bash
sudo bash deploy/oracle/install.sh
```

6. La première exécution crée `/opt/sonfack-sfk/deploy/oracle/.env`. Remplir :

```bash
sudo nano /opt/sonfack-sfk/deploy/oracle/.env
```

- `BINANCE_API_KEY` et `BINANCE_API_SECRET` : clés créées sur [https://demo.binance.com](https://demo.binance.com), trading spot autorisé, **retrait désactivé**
- `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`
- `DASHBOARD_PASSWORD`
- `DOMAIN` : le nom DuckDNS, sans `https://`
- `HEALTHCHECKS_URL` : l'URL de ping healthchecks.io

7. Relancer la même commande :

```bash
sudo bash /opt/sonfack-sfk/deploy/oracle/install.sh
```

Docker redémarre le bot tout seul. Le service `sonfack-sfk` le relance aussi au démarrage de la machine.

Oracle peut récupérer une machine Always Free restée inactive 7 jours : processeur, réseau et mémoire tous très bas. Le bot laisse les flux WebSocket ouverts en permanence. Vérifiez de temps en temps que l'instance est toujours **Running**.

## Surveillance externe gratuite

Deux contrôles gratuits, avec alerte Telegram :

1. **healthchecks.io** (gratuit) : créez un check, période 1 minute, grâce 5 minutes, collez l'URL de ping dans `HEALTHCHECKS_URL`, puis ajoutez l'intégration Telegram. Si le bot s'arrête, le ping s'arrête et Telegram vous prévient.
2. **UptimeRobot** (gratuit) : ajoutez un moniteur HTTP(S) sur `https://VOTRE-DOMAINE/healthz`, intervalle 5 minutes, contact Telegram. `/healthz` répond 200 seulement si le moteur a des données de marché récentes.

Contrôle manuel depuis un autre ordinateur :

```bash
HEALTH_URL=https://VOTRE-DOMAINE TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 scripts/watchdog.py
```

## iPhone — application sans App Store

Une app native App Store exige un compte développeur Apple payant. Ici, l'app est une PWA, gratuite.

1. Ouvrir `https://VOTRE-DOMAINE` dans **Safari**.
2. Saisir le mot de passe.
3. Bouton Partager → **Sur l'écran d'accueil**.
4. Ouvrir l'icône **SFK**. Elle s'affiche en plein écran.
5. Sur iOS 16.4 ou plus, toucher **Alertes iPhone** et autoriser les notifications.

## Windows — installeur

1. Ouvrir sur le PC : [https://gofile.io/d/gCGN4fBn](https://gofile.io/d/gCGN4fBn) puis télécharger `SONFACK SFK Setup 1.0.0.exe`. Le lien Gofile gratuit reste disponible tant que le fichier est téléchargé au moins une fois tous les 10 jours. Windows peut afficher un avertissement SmartScreen, car l'installeur n'est pas signé par un certificat payant. Choisir Informations complémentaires, puis Exécuter quand même.
2. Lancer **SONFACK SFK**.
3. Coller l'adresse `https://VOTRE-DOMAINE`.
4. Saisir le mot de passe du tableau de bord.

L'application ouvre le même terminal, avec le bouton STOP.

## Tableau de bord

- En-tête : **SONFACK SFK**
- Mot de passe : `DASHBOARD_PASSWORD`
- Bouton **STOP** : plus d'achat, et liquidation des positions ouvertes.

## Clés

Pour ce déploiement virtuel, aucune clé Binance n'est nécessaire. Telegram est optionnel.

Plus tard, pour le compte démo Binance (`EXECUTION_MODE=DEMO_ACCOUNT`), créer les clés sur [https://demo.binance.com](https://demo.binance.com) :

- trading spot autorisé
- **droit de retrait désactivé**

Le passage en réel est **verrouillé dans le code**. Il est impossible sans votre accord.

## Lancer en local

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='votre-mot-de-passe'
export EXECUTION_MODE=PAPER
# export DATABASE_URL='postgresql://...'
python3 -m sonfack_sfk.main
```

Puis ouvrir `http://127.0.0.1:10000`.

## Backtest

La démo n'a pas 6 mois d'historique. Le backtest utilise les archives publiques Binance (`data.binance.vision`).

```bash
python3 scripts/download_klines.py
PYTHONPATH=src python3 -m sonfack_sfk.backtest
```

## Sécurité

- Endpoints démo uniquement.
- Donnée de plus de 3 secondes : pas d'achat.
- Reconnexion WebSocket automatique.
- Reprise des positions après coupure.
- Secrets dans un fichier `chmod 600`, jamais dans le dépôt.
