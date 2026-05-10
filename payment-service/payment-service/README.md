# Payment Service (Flask + MariaDB + Stripe)

Ce document explique comment construire `payment-service` de maniere progressive.

## 1) Objectif du module

Le `payment-service` doit:
- recevoir une demande de paiement (pour une reservation)
- creer une session de paiement Stripe
- suivre l'etat du paiement (`pending`, `paid`, `failed`, `refunded`)
- mettre a jour la base locale via webhook Stripe

Important: on ne fait **pas** confiance uniquement au retour frontend.
La source de verite finale du paiement = webhook Stripe recu sur le backend.

## 2) Place du service dans l'architecture

Flux principal:
1. Client appelle `payment-service` avec `reservation_id` et montant.
2. `payment-service` cree une `checkout session` Stripe.
3. Client paie sur page Stripe.
4. Stripe envoie un webhook a `payment-service`.
5. `payment-service` met a jour l'etat en base.
6. `payment-service` publie un event (`PaymentSucceeded`) vers RabbitMQ.

### Endpoints minimum

1. `POST /payments/create-checkout-session`
- Input: `reservation_id`, `user_id`, `amount`, `currency`
- Output: `checkout_url`, `payment_id`, `status`

2. `GET /payments/<payment_id>`
- Retourne l'etat du paiement local

3. `POST /payments/webhook`
- Recoit events Stripe
- Verifie signature webhook :([200] POST http://localhost:8000/payments/webhook [evt_3TE4KcPUvQUoBK203GH3oYKB])
- Met a jour la table `payments`

## 3) Variables d'environnement

A mettre dans `.env` :

aprés avoir lancer stripe login 
stripe listen --forward-to localhost:8000/payments/webhook

```env
STRIPE_SECRET_KEY=sk_test_xxx (d'aprés plateforme de stripe )
STRIPE_PUBLISHABLE_KEY=pk_test_xxx
STRIPE_WEBHOOK_SECRET=whsec_xxx (recu d'aprés la commande)
PAYMENT_SUCCESS_URL=http://localhost:3000/payment/success
PAYMENT_CANCEL_URL=http://localhost:3000/payment/cancel
MARIADB_HOST=payment-db
MARIADB_PORT=3306
MARIADB_DB=paymentdb
MARIADB_USER=payment
MARIADB_PASSWORD=payment
```

## 4) Integration Stripe (simple)

### Creation session checkout

`payment-service` appelle Stripe:
- `stripe.checkout.Session.create(...)`
- mode: `payment`
- line_items avec montant
- `success_url` / `cancel_url`
- metadata conseillee: `payment_id`, `reservation_id`, `user_id` 




### Webhook
Un webhook dans Stripe est un mécanisme qui permet à Stripe de t’envoyer automatiquement des notifications en temps réel quand un événement se produit sur ton compte.

Verifier signature:
- `stripe.Webhook.construct_event(payload, sig_header, STRIPE_WEBHOOK_SECRET)`

Events utiles:
- `checkout.session.completed` -> status `paid`
- `payment_intent.payment_failed` -> status `failed`
- `charge.refunded` (ou event refund) -> status `refunded`

## 7) Pourquoi webhook obligatoire

Sans webhook, tu risques:
- faux positif (frontend dit "paye" mais paiement echoue)
- etat incoherent en cas de coupure reseau

Avec webhook, Stripe confirme officiellement le resultat.

## 8) Test local pas-a-pas

### 1. Demarrer services
- `payment-service`
- `payment-db` (MariaDB)

### 2. Creer paiement via Postman
`POST /payments/create-checkout-session`

  Body: {
  "reservation_id": 5,
  "amount": 1000,
  "currency": "eur"
  }

  Response: 
  {
    "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_a1HSOT7mlJ34dLZSmUX0lE7cMVAyxH3HemZNyJQtIKintGrq88HzzQHPau#fidnandhYHdWcXxpYCc%2FJ2FgY2RwaXEnKSdkdWxOYHwnPyd1blpxYHZxWjA0UUZjNG1VUHNUUGpHTjc1cUBxXTVtcGluUTxKakM9QEhibGlVNHZSbWFcTGpKPUJIakF1bEFPXH9tanFIcnF9a1ZyVEJPR3c3ZE1EbXZSfE5IfW5NfWpzNTU0XXBGXUkwUycpJ2N3amhWYHdzYHcnP3F3cGApJ2dkZm5id2pwa2FGamlqdyc%2FJyZjY2NjY2MnKSdpZHxqcHFRfHVgJz8ndmxrYmlgWmxxYGgnKSdga2RnaWBVaWRmYG1qaWFgd3YnP3F3cGB4JSUl",
    "payment_id": 7,
    "status": "pending",
    "stripe_session_id": "cs_test_a1HSOT7mlJ34dLZSmUX0lE7cMVAyxH3HemZNyJQtIKintGrq88HzzQHPau"
  }

### 3. Ouvrir `checkout_url`
Payer avec carte test Stripe :

email : admin@gmail.com  aléatoire
carte : 4242 4242 4242 4242       12/34      123
name : aléatoire

### 4. Simuler webhook en local
Utiliser Stripe CLI:
- `stripe listen --forward-to localhost:8000/payments/webhook`
- `stripe trigger checkout.session.completed`

### 5. Verifier DB / endpoint
`GET /payments/<id>` doit passer a `paid`.

## 9) Integration microservices (apres MVP)

Quand `payment` devient `paid`:
- Publier event RabbitMQ: `payment.succeeded`
- `reservation-service` consomme event et marque reservation `confirmed`



{
    "user_id": 2,
    "room_id": 77777,
    "start_date": "2026-05-11",
    "end_date": "2026-06-20",
    "status": "paid",
    "description": "ttttkuytretyujiklmttttttt ",
    "id": 5
}



``



aprés lancement de la commande : stripe listen --forward-to localhost:8000/payments/webhook
Your pairing code is: supple-peppy-zenith-uphold























Etape1 : 
  le client decide de payer : l app doit connaitre montant / qu'est ce qu'on paye? / utilisateur qui fait paiement

Etape2 : 
  le backend crée une intention de paiement : Stripe crée un objet "Payment Intent"

Etape3 : 
  le client ecrit ses informations ds formulaire sécurisé Stripe (Les données carte vont directement à Stripe, pas au backend)

Etape4 : 
  Confirmation du paiement === résultat:succés/refus/en  attentes

Etape5 : 
  Stripe m'envoie un webhook: appelle backend avec un evenement

Etape6 : logique métier : si paiement réussi : marquage comme PAYEE, generer facture , activer notification , ecrit 
                          si echec : informer utilisateur et laisse réessayer

Le flow devient :

payment-service reçoit webhook Stripe
payment-service publie événement :
payment.success
autres services réagissent :
reservation-service → confirme réservation
notification-service → envoie email