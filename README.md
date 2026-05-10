# Projet Microservices Foyer

Ce projet met en place une architecture microservices pour gerer un petit systeme de foyer ou de reservation avec authentification, paiements et notifications. L'idee generale est de separer chaque domaine fonctionnel dans un service autonome, avec sa propre base de donnees, puis de relier ces services via un gateway HTTP, un service discovery Consul et une messagerie RabbitMQ.

## Architecture generale

L'architecture repose sur plusieurs briques complementaires :

- `gateway` : point d'entree HTTP unique pour les clients
- `user-service` : gestion des comptes, roles et tokens JWT
- `reservation-service` : gestion des reservations et verification des conflits de dates
- `payment-service` : creation de sessions de paiement Stripe et traitement des webhooks
- `notification-service` : envoi d'email apres succes de paiement
- `consul` : service discovery et health checks
- `rabbitmq` : communication asynchrone entre services
- une base de donnees dediee par domaine :
  - PostgreSQL pour `user-service`
  - MySQL pour `reservation-service`
  - MariaDB pour `payment-service`

## Vue d'ensemble des flux

### Flux utilisateur / authentification

1. Le client appelle le `gateway`.
2. Le `gateway` redirige vers `user-service`.
3. `user-service` cree un compte ou verifie les credentials.
4. Si la connexion reussit, un JWT est retourne au client.

### Flux reservation

1. Le client envoie une demande de reservation.
2. `reservation-service` verifie que l'utilisateur existe dans son snapshot local.
3. Le service controle aussi les chevauchements de dates pour une meme chambre.
4. Si tout est valide, la reservation est enregistree dans sa base MySQL.

### Flux paiement

1. Le client cree une session de paiement via `payment-service`.
2. `payment-service` verifie la reservation via un endpoint interne de `reservation-service`.
3. Stripe gere la page de paiement.
4. Quand Stripe envoie le webhook de succes :
   - `payment-service` marque le paiement comme `paid`
   - `payment-service` appelle `reservation-service` pour marquer la reservation comme payee
   - `payment-service` publie un evenement RabbitMQ `PaymentSucceeded`
5. `notification-service` consomme cet evenement et envoie un email.

### Flux de synchronisation des utilisateurs

1. `user-service` publie des evenements `UserCreated`, `UserUpdated`, `UserDeleted`.
2. `reservation-service` consomme ces evenements.
3. Il maintient une table locale `users_snapshot` pour eviter un couplage fort en lecture avec `user-service`.

## Roles des composants transverses

### Gateway

Le gateway est la porte d'entree du systeme. Son role est de :

- exposer une URL unique aux clients
- router les requetes vers le bon microservice
- masquer l'organisation interne du systeme
- utiliser Consul pour retrouver uniquement les services declares comme sains

Dans l'etat actuel du depot, le gateway actif est une application FastAPI qui consulte Consul avant de proxyfier vers `user-service`, `reservation-service` ou `payment-service`.

### Consul

Consul sert a faire du service discovery :

- enregistrement logique des services
- verification de sante via des health checks
- resolution dynamique des destinations pour le gateway

Au lieu de coder en dur toutes les adresses, le gateway demande a Consul ou se trouve un service disponible.

### RabbitMQ

RabbitMQ sert a l'echange asynchrone d'evenements :

- `user.events` pour les changements sur les utilisateurs
- `payment.events` pour les evenements de paiement

Cela permet aux services de reagir a un changement sans appel HTTP direct systematique.

### Docker Compose

`docker-compose.yml` orchestre l'environnement local :

- creation des conteneurs
- configuration des ports
- variables d'environnement
- dependances de demarrage
- reseau commun `foyer-net`
- volumes persistants pour les bases de donnees

Autrement dit :

- le `gateway` gere le trafic applicatif
- `docker-compose` gere l'infrastructure locale de developpement et de test

## Structure du projet

```text
microservices/
├── docker-compose.yml
├── consul/
│   └── consul/
│       ├── consul-config.json
│       ├── gateway.json
│       ├── reservation-service.json
│       └── user-service.json
├── gateway/
│   └── gateway/
├── user-service/
│   └── user-service/
├── reservation-service/
│   └── reservation-service/
├── payment-service/
│   └── payment-service/
└── notification-service/
    └── notification-service/
```

## Detail par microservice

## 1. `user-service`

### Responsabilite

Ce service gere :

- l'inscription
- la connexion
- la generation et la validation des JWT
- la gestion CRUD des utilisateurs
- la publication d'evenements utilisateur vers RabbitMQ

### Stack

- FastAPI
- SQLAlchemy
- PostgreSQL
- JWT (`python-jose`)
- RabbitMQ (`aio-pika`)

## 2. `reservation-service`

### Responsabilite

Ce service gere :

- la creation et la consultation des reservations
- la prevention des conflits de dates pour une chambre
- la conservation d'un snapshot local des utilisateurs
- la mise a jour du statut d'une reservation apres paiement

### Stack

- FastAPI
- SQLAlchemy
- MySQL
- JWT
- RabbitMQ
- `httpx` pour les appels internes

## 3. `payment-service`

### Responsabilite

Ce service gere :

- la creation de sessions Stripe Checkout
- le stockage des paiements
- l'idempotence des webhooks Stripe
- la synchronisation du statut de reservation apres paiement
- la publication d'evenements de paiement

### Stack

- Flask
- Flask-SQLAlchemy
- MariaDB
- Stripe
- RabbitMQ

### Endpoints principaux

- `POST /payments/create-checkout-session`
- `GET /payments/{payment_id}`
- `POST /payments/webhook`

### Particularites

- une reservation deja payee ne peut pas etre repayee
- un paiement `pending` peut etre reutilise si la session Stripe est encore ouverte
- le service publie `PaymentSucceeded` sur `payment.events`

## 4. `notification-service`

### Responsabilite

Ce service gere :

- l'ecoute des evenements de paiement reussi
- la recherche de l'email utilisateur
- l'envoi de mails SMTP

### Stack

- Python async
- RabbitMQ
- SMTP standard

### Fonctionnement

- il consomme `payment.succeeded`
- il recupere l'email soit depuis l'evenement, soit depuis `user-service`
- il envoie un email de confirmation
- en mode `NOTIFICATION_DRY_RUN=true`, il loggue l'action au lieu d'envoyer vraiment le mail


## Variables d'environnement importantes

Le projet s'appuie sur un fichier `.env`. Les variables les plus importantes sont :

### Communes

- `SECRET_KEY`
- `INTERNAL_SYNC_TOKEN`
- `RABBITMQ_HOST`
- `RABBITMQ_PORT`
- `RABBITMQ_USER`
- `RABBITMQ_PASSWORD`

### `payment-service`

- `STRIPE_SECRET_KEY`
- `STRIPE_WEBHOOK_SECRET`
- `PAYMENT_SUCCESS_URL`
- `PAYMENT_CANCEL_URL`
- `RESERVATION_SERVICE_URL`
- `INTERNAL_REQUEST_TIMEOUT`
- `PAYMENT_EVENTS_ENABLED`
- `PENDING_PAYMENT_TTL_MINUTES`

### `notification-service`

- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASSWORD`
- `SMTP_FROM`
- `NOTIFICATION_DRY_RUN`
- `USER_SERVICE_URL`

