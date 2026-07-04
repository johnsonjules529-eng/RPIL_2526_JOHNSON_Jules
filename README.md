# IFRI_MentorLink — Rattrapage (version simplifiée)

Application mono-page permettant à un mentoré de rechercher des mentors
compatibles, sans authentification.

## Fonctionnalités

- Base de données pré-remplie avec **7 mentors** (un par filière IFRI :
  GL, IA, SI, Réseaux, Cyber, Data + un mentor "Tronc Commun" pour les
  matières transversales), chacun avec matières, compétences,
  disponibilités (jour + tranche horaire) et capacité (30 places).
- **Recherche par compatibilité** : matières + jour/tranche horaire
  (obligatoires), compétences, filière, niveau (optionnels).
- **Recherche par nom** : barre dédiée dans le bandeau du haut pour
  retrouver directement un mentor précis.
- **Demande de mentorat** : bouton sous chaque résultat pour envoyer une
  demande ; validée automatiquement si le mentor a encore des places
  disponibles (sinon refusée), avec confirmation visuelle immédiate.
- Matching côté serveur, fusionné avec l'algorithme du vrai projet
  IFRI_MentorLink (voir ci-dessous).

## Stack

- Frontend : HTML / CSS / JavaScript + Bootstrap 5
- Backend : Python / Flask + Flask-SQLAlchemy
- Base de données : SQLite par défaut (dev), PostgreSQL en définissant `DATABASE_URL`

## Lancer en local

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Puis ouvrir : http://127.0.0.1:5000

## Utiliser PostgreSQL (conforme à la consigne)

```bash
export DATABASE_URL=postgresql://user:password@localhost:5432/mentorlink
python app.py
```

## Algorithme de matching

Fusionné avec `calculer_compatibilite()` du vrai projet IFRI_MentorLink
(`mentorat/views.py`). Le critère "Centres d'intérêt" a été retiré (le
mentoré n'a pas à le renseigner) ; son poids d'origine (10%) est
redistribué proportionnellement sur les autres critères.

| Critère              | Poids | Calcul                                                        |
|-----------------------|-------|-----------------------------------------------------------------|
| Matières               | 27.8% | intersection / nb de matières du mentor                         |
| Compétences            | 22.2% | intersection / nb de compétences du mentor                      |
| Niveau d'étude         | 11.1% | +11.1 si le niveau demandé == niveau du mentor                  |
| Filière                | 5.6%  | +5.6 si la filière demandée == filière du mentor                 |
| Disponibilités          | 33.3% | proportion de chevauchement entre la tranche demandée et un créneau du mentor (même jour) |

Deux contraintes restent **obligatoires**, indépendamment du score :
1. au moins une matière en commun,
2. au moins un créneau du mentor qui chevauche le jour + la tranche horaire demandés.

**Disponibilités** : le mentoré indique un jour (optionnel, sinon tous
les jours sont considérés) et une tranche horaire (de/à, obligatoire).
Chaque mentor a plusieurs créneaux, chacun avec son propre jour, comme
le modèle `Disponibilite` (jour, heure_début, heure_fin) du projet complet.

**Différence avec le projet original :** pas de compte utilisateur ici (la
consigne du Rattrapage exige explicitement "sans authentification"). Les
critères optionnels sont donc saisis directement dans le formulaire, et
la demande de mentorat se fait via un simple nom saisi au moment de la
demande plutôt qu'un compte connecté.

## Déploiement / soumission

- Dépôt GitHub attendu : `RPIL_2526_nom_prenom`
- Deadline : samedi 04 juillet 2026, 15h
- Présentation : lundi 06 juillet 2026, 16h
