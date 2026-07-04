"""
IFRI_MentorLink - Rattrapage
Version simplifiée : recherche de mentors compatibles, sans authentification.

Lancement local (SQLite par défaut) :
    pip install -r requirements.txt
    python app.py
Puis ouvrir http://127.0.0.1:5000

Pour utiliser PostgreSQL (conforme à la consigne) au lieu de SQLite,
définir la variable d'environnement DATABASE_URL avant de lancer, ex :
    export DATABASE_URL=postgresql://user:password@localhost:5432/mentorlink
"""

import os
from flask import Flask, render_template, request, jsonify
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///mentorlink.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

JOURS_VALIDES = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]

# Liste imposée d'aptitudes (qualités humaines/pédagogiques), distincte des
# compétences techniques. Choisies pour être concrètement utiles à un
# mentoré qui cherche un mentor (au-delà du simple savoir technique).
APTITUDES_VALIDES = [
    "Pédagogie",
    "Patience",
    "Ponctualité",
    "Communication claire",
    "Bienveillance",
    "Rigueur",
    "Sens de l'écoute",
    "Motivation",
    "Adaptabilité",
    "Disponibilité",
]


# ---------------------------------------------------------------------------
# Modèles
# ---------------------------------------------------------------------------
class Mentor(db.Model):
    __tablename__ = "mentors"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(120), nullable=False)
    matieres = db.Column(db.String(255), nullable=False)          # "Python, SQL, Web"
    competences = db.Column(db.String(255), nullable=False, default="")   # techniques : "Débogage, Docker"
    aptitudes = db.Column(db.String(255), nullable=False, default="")     # humaines : "Pédagogie, Patience"
    centres_interet = db.Column(db.String(255), nullable=False, default="")  # affichage seulement
    # Format : "Jour HH:MM-HH:MM;Jour HH:MM-HH:MM" ex: "Lundi 09:00-11:00;Mercredi 14:00-16:00"
    disponibilites = db.Column(db.String(255), nullable=False)
    filiere = db.Column(db.String(120), nullable=False)
    niveau = db.Column(db.String(20), nullable=False)
    format_mentorat = db.Column(db.String(20), nullable=False)    # presentiel | en_ligne | les_deux
    capacite_max = db.Column(db.Integer, nullable=False, default=30)

    def matieres_list(self):
        return [m.strip() for m in self.matieres.split(",") if m.strip()]

    def competences_list(self):
        return [c.strip() for c in self.competences.split(",") if c.strip()]

    def aptitudes_list(self):
        return [a.strip() for a in self.aptitudes.split(",") if a.strip()]

    def centres_interet_list(self):
        return [c.strip() for c in self.centres_interet.split(",") if c.strip()]

    def dispo_slots(self):
        """Renvoie [{'jour': 'Lundi', 'debut': '09:00', 'fin': '11:00'}, ...]"""
        slots = []
        for token in self.disponibilites.split(";"):
            token = token.strip()
            if not token:
                continue
            try:
                jour, plage = token.split(" ", 1)
                debut, fin = plage.split("-")
                slots.append({"jour": jour.strip(), "debut": debut.strip(), "fin": fin.strip()})
            except Exception:
                continue
        return slots

    def dispo_display(self):
        return [f"{s['jour']} {s['debut']}-{s['fin']}" for s in self.dispo_slots()]

    def places_restantes(self):
        acceptees = Demande.query.filter_by(mentor_id=self.id, statut="acceptee").count()
        return max(0, self.capacite_max - acceptees)

    def note_moyenne(self):
        """Moyenne des avis anonymes (1 à 10), arrondie à 1 décimale. 0 si aucun avis."""
        avis = self.avis
        if not avis:
            return 0.0
        return round(sum(a.note for a in avis) / len(avis), 1)

    def nb_avis(self):
        return len(self.avis)

    def commentaires_recents(self, limite=2):
        avis_tries = sorted(self.avis, key=lambda a: a.id, reverse=True)
        return [a.commentaire for a in avis_tries[:limite] if a.commentaire]


class Avis(db.Model):
    """
    Avis anonyme laissé sur un mentor. Le mentor n'a aucune interface pour
    les consulter ou les gérer (pas de compte/login dans cette version) :
    ils ne servent qu'à informer les mentorés qui consultent sa fiche.
    Fusionné avec le modèle Avis du vrai projet IFRI_MentorLink (note sur 10).
    """
    __tablename__ = "avis"

    id = db.Column(db.Integer, primary_key=True)
    mentor_id = db.Column(db.Integer, db.ForeignKey("mentors.id"), nullable=False)
    note = db.Column(db.Integer, nullable=False)  # 1 à 10
    commentaire = db.Column(db.String(300), nullable=True)

    mentor = db.relationship("Mentor", backref="avis")


class Demande(db.Model):
    __tablename__ = "demandes"

    id = db.Column(db.Integer, primary_key=True)
    mentor_id = db.Column(db.Integer, db.ForeignKey("mentors.id"), nullable=False)
    nom_etudiant = db.Column(db.String(120), nullable=False)
    statut = db.Column(db.String(20), nullable=False, default="acceptee")  # acceptee | refusee | annulee
    date_creation = db.Column(db.DateTime, server_default=db.func.now())

    mentor = db.relationship("Mentor", backref="demandes")


# ---------------------------------------------------------------------------
# Algorithme de matching
#
# Fusion avec calculer_compatibilite() du vrai projet IFRI_MentorLink
# (mentorat/views.py), enrichi d'un critère "Aptitude" propre à cette
# version (le mentoré choisit UNE qualité humaine/pédagogique prioritaire
# dans une liste imposée — voir APTITUDES_VALIDES).
#
#   Matières            25%
#   Compétences (tech.) 15%
#   Aptitude recherchée 10%
#   Niveau d'étude       10%
#   Filière               5%
#   Disponibilités       35%
#
# Contraintes obligatoires (indépendantes du score) :
#   - au moins une matière en commun
#   - au moins un créneau (jour + tranche horaire) qui se chevauche
#
# La note moyenne (avis anonymes) est affichée à titre informatif mais
# n'entre pas dans le score : ce n'est pas un critère de compatibilité,
# c'est un signal de confiance laissé à l'appréciation du mentoré.
# ---------------------------------------------------------------------------
def _to_minutes(hh_mm: str) -> int:
    h, m = hh_mm.split(":")
    return int(h) * 60 + int(m)


def _chevauchement_minutes(debut1, fin1, debut2, fin2) -> int:
    return max(0, min(fin1, fin2) - max(debut1, debut2))


def _score_disponibilite(jours_recherches: list[str], debut_str: str, fin_str: str, slots: list[dict]):
    try:
        debut_dem = _to_minutes(debut_str)
        fin_dem = _to_minutes(fin_str)
    except Exception:
        return False, 0.0

    if fin_dem <= debut_dem:
        return False, 0.0

    jours_norm = [j.strip().lower() for j in jours_recherches if j.strip()]
    duree_demandee = fin_dem - debut_dem

    meilleur_score = 0.0
    compatible = False

    for slot in slots:
        if jours_norm and slot["jour"].lower() not in jours_norm:
            continue
        try:
            debut_m = _to_minutes(slot["debut"])
            fin_m = _to_minutes(slot["fin"])
        except Exception:
            continue

        overlap = _chevauchement_minutes(debut_dem, fin_dem, debut_m, fin_m)
        if overlap > 0:
            compatible = True
            score = min(100.0, (overlap / duree_demandee) * 100.0)
            meilleur_score = max(meilleur_score, score)

    return compatible, round(meilleur_score, 1)


def _ratio_commun(demandes: list[str], propose_par_mentor: list[str]) -> tuple[list[str], float]:
    demandes_norm = [d.strip().lower() for d in demandes if d.strip()]
    if not propose_par_mentor:
        return [], 0.0
    communs = [m for m in propose_par_mentor if m.lower() in demandes_norm]
    ratio = len(communs) / len(propose_par_mentor) if propose_par_mentor else 0.0
    return communs, ratio


def matcher_mentors(
    matieres_recherchees: list[str],
    jours_recherches: list[str],
    heure_debut: str,
    heure_fin: str,
    filiere: str | None = None,
    competences_recherchees: list[str] | None = None,
    niveau_souhaite: str | None = None,
    aptitude_recherchee: str | None = None,
):
    resultats = []
    competences_recherchees = competences_recherchees or []

    mentors = Mentor.query.all()
    for mentor in mentors:
        matieres_communes, ratio_matieres = _ratio_commun(matieres_recherchees, mentor.matieres_list())
        if not matieres_communes:
            continue  # au moins une matière en commun : obligatoire

        dispo_ok, score_dispo_pct = _score_disponibilite(
            jours_recherches, heure_debut, heure_fin, mentor.dispo_slots()
        )
        if not dispo_ok:
            continue  # au moins un chevauchement jour+horaire : obligatoire

        competences_communes, ratio_competences = _ratio_commun(
            competences_recherchees, mentor.competences_list()
        )

        aptitude_ok = bool(
            aptitude_recherchee
            and aptitude_recherchee.strip().lower() in [a.lower() for a in mentor.aptitudes_list()]
        )

        score = 0.0
        score += 25 * ratio_matieres
        score += 15 * ratio_competences
        if aptitude_ok:
            score += 10
        if niveau_souhaite and niveau_souhaite.strip().lower() == mentor.niveau.strip().lower():
            score += 10
        if filiere and filiere.strip().lower() == mentor.filiere.strip().lower():
            score += 5
        score += 35 * (score_dispo_pct / 100)

        resultats.append({
            "id": mentor.id,
            "nom": mentor.nom,
            "matieres_communes": matieres_communes,
            "competences_communes": competences_communes,
            "aptitudes": mentor.aptitudes_list(),
            "aptitude_correspond": aptitude_ok,
            "centres_interet": mentor.centres_interet_list(),
            "disponibilites": mentor.dispo_display(),
            "filiere": mentor.filiere,
            "niveau": mentor.niveau,
            "format_mentorat": mentor.format_mentorat,
            "places_restantes": mentor.places_restantes(),
            "note_moyenne": mentor.note_moyenne(),
            "nb_avis": mentor.nb_avis(),
            "commentaires": mentor.commentaires_recents(),
            "score": round(min(100, score), 1),
        })

    resultats.sort(key=lambda r: r["score"], reverse=True)
    return resultats


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    total_mentors = Mentor.query.count()
    return render_template("index.html", total_mentors=total_mentors, aptitudes=APTITUDES_VALIDES)


@app.route("/api/search", methods=["POST"])
def api_search():
    data = request.get_json(silent=True) or {}

    matieres_raw = data.get("matieres", "")
    jours_raw = data.get("jours", "")
    heure_debut = data.get("heure_debut", "")
    heure_fin = data.get("heure_fin", "")
    filiere = data.get("filiere", "")
    competences_raw = data.get("competences", "")
    niveau = data.get("niveau", "")
    aptitude = data.get("aptitude", "")

    matieres = [m for m in matieres_raw.split(",")] if matieres_raw else []
    jours = [j for j in jours_raw.split(",")] if jours_raw else []
    competences = [c for c in competences_raw.split(",")] if competences_raw else []

    if not matieres or not heure_debut or not heure_fin:
        return jsonify({
            "error": "Veuillez indiquer au moins une matière et une tranche horaire (début et fin)."
        }), 400

    resultats = matcher_mentors(
        matieres_recherchees=matieres,
        jours_recherches=jours,
        heure_debut=heure_debut,
        heure_fin=heure_fin,
        filiere=filiere,
        competences_recherchees=competences,
        niveau_souhaite=niveau,
        aptitude_recherchee=aptitude,
    )
    return jsonify({"count": len(resultats), "resultats": resultats})


@app.route("/api/mentors/search-name", methods=["GET"])
def api_search_name():
    q = (request.args.get("q") or "").strip().lower()
    if not q:
        return jsonify({"count": 0, "resultats": []})

    like = f"%{q}%"
    mentors = Mentor.query.filter(
        db.or_(
            Mentor.nom.ilike(like),
            Mentor.niveau.ilike(like),
            Mentor.competences.ilike(like),
            Mentor.aptitudes.ilike(like),
            Mentor.centres_interet.ilike(like),
            Mentor.matieres.ilike(like),
            Mentor.filiere.ilike(like),
        )
    ).all()
    resultats = [{
        "id": m.id,
        "nom": m.nom,
        "matieres": m.matieres_list(),
        "competences": m.competences_list(),
        "aptitudes": m.aptitudes_list(),
        "centres_interet": m.centres_interet_list(),
        "disponibilites": m.dispo_display(),
        "filiere": m.filiere,
        "niveau": m.niveau,
        "format_mentorat": m.format_mentorat,
        "places_restantes": m.places_restantes(),
        "note_moyenne": m.note_moyenne(),
        "nb_avis": m.nb_avis(),
        "commentaires": m.commentaires_recents(),
    } for m in mentors]

    return jsonify({"count": len(resultats), "resultats": resultats})


@app.route("/api/demander/<int:mentor_id>", methods=["POST"])
def api_demander(mentor_id):
    mentor = Mentor.query.get_or_404(mentor_id)
    data = request.get_json(silent=True) or {}
    nom_etudiant = (data.get("nom_etudiant") or "").strip()

    if not nom_etudiant:
        return jsonify({"error": "Merci d'indiquer votre nom pour faire une demande."}), 400

    places = mentor.places_restantes()
    statut = "acceptee" if places > 0 else "refusee"

    demande = Demande(mentor_id=mentor.id, nom_etudiant=nom_etudiant, statut=statut)
    db.session.add(demande)
    db.session.commit()

    if statut == "acceptee":
        message = "Votre demande a bien été envoyée !"
    else:
        message = f"Votre demande n'a pas pu être envoyée : {mentor.nom} a atteint sa capacité maximale ({mentor.capacite_max}/{mentor.capacite_max})."

    return jsonify({
        "demande_id": demande.id,
        "mentor_id": mentor.id,
        "mentor_nom": mentor.nom,
        "statut": statut,
        "message": message,
        "places_restantes": mentor.places_restantes(),
    })


@app.route("/api/demande/<int:demande_id>/annuler", methods=["POST"])
def api_annuler_demande(demande_id):
    demande = Demande.query.get_or_404(demande_id)
    demande.statut = "annulee"
    db.session.commit()
    return jsonify({
        "demande_id": demande.id,
        "statut": "annulee",
        "message": "Votre demande a été annulée.",
        "places_restantes": demande.mentor.places_restantes(),
    })


@app.route("/api/demandes/etat", methods=["GET"])
def api_demandes_etat():
    ids_raw = request.args.get("ids", "")
    try:
        ids = [int(i) for i in ids_raw.split(",") if i.strip()]
    except ValueError:
        return jsonify({"error": "Liste d'identifiants invalide."}), 400

    demandes = Demande.query.filter(Demande.id.in_(ids)).all() if ids else []
    resultats = [{
        "demande_id": d.id,
        "mentor_id": d.mentor_id,
        "mentor_nom": d.mentor.nom,
        "statut": d.statut,
    } for d in demandes]

    return jsonify({"resultats": resultats})


# ---------------------------------------------------------------------------
# Seed de la base (au moins 3 mentors imposés par la consigne, on en met 13)
# ---------------------------------------------------------------------------
def seed_db():
    if Mentor.query.count() > 0:
        return

    mentors_data = [
        dict(
            nom="Excel ADJOVI",
            matieres="Génie Logiciel, UML, Architecture logicielle, Django, Python, JavaScript, Développement Web, SQL, Langage C",
            competences="Revue de code, Tests unitaires, Refactoring",
            aptitudes="Rigueur, Communication claire",
            centres_interet="Open source, Musique",
            disponibilites="Lundi 09:00-11:00;Mercredi 14:00-16:00",
            filiere="Génie Logiciel", niveau="L3", format_mentorat="presentiel",
        ),
        dict(
            nom="Chimène AHOYO",
            matieres="Machine Learning, Réseaux de neurones, Python, Probabilité, Algèbre, Théorie des graphes",
            competences="Modélisation, Prétraitement de données",
            aptitudes="Pédagogie, Sens de l'écoute",
            centres_interet="Robotique, Échecs",
            disponibilites="Mardi 10:00-12:00;Jeudi 17:00-19:00",
            filiere="Intelligence Artificielle", niveau="M1", format_mentorat="en_ligne",
        ),
        dict(
            nom="Roméo DOSSOU-YOVO",
            matieres="Architecture des systèmes, Systèmes d'exploitation, Virtualisation, Outils de base et gestion Windows/Linux, Réseaux informatiques, Langage C",
            competences="Administration Linux, Docker",
            aptitudes="Patience, Disponibilité",
            centres_interet="Gaming, Bricolage électronique",
            disponibilites="Lundi 08:00-10:00;Vendredi 15:00-17:00",
            filiere="Systèmes Informatiques", niveau="L2", format_mentorat="les_deux",
        ),
        dict(
            nom="Nadège ZOUNON",
            matieres="Réseaux, Protocoles TCP/IP, Administration Cisco, Réseaux informatiques, Anglais, Outils de base et gestion Windows/Linux",
            competences="Configuration de routeurs, Sécurité réseau",
            aptitudes="Ponctualité, Rigueur",
            centres_interet="Cyclisme, Photographie",
            disponibilites="Mercredi 13:00-15:00;Samedi 18:00-20:00",
            filiere="Réseaux et Télécommunications", niveau="L3", format_mentorat="presentiel",
        ),
        dict(
            nom="Idriss BABA-MOUSSA",
            matieres="Cybersécurité, Cryptographie, Ethical Hacking, Réseaux informatiques, Langage C, Outils de base et gestion Windows/Linux",
            competences="Tests d'intrusion, Analyse de vulnérabilités",
            aptitudes="Rigueur, Motivation",
            centres_interet="CTF (Capture The Flag), Cinéma",
            disponibilites="Mardi 11:00-13:00;Jeudi 19:00-21:00",
            filiere="Cybersécurité", niveau="M1", format_mentorat="en_ligne",
        ),
        dict(
            nom="Prisca HOUNSOU",
            matieres="Data Science, Statistiques, SQL, Python, Probabilité, Analyse, Suites et fonctions numériques",
            competences="Visualisation de données, Nettoyage de données",
            aptitudes="Communication claire, Bienveillance",
            centres_interet="Lecture, Basket-ball",
            disponibilites="Lundi 09:00-12:00;Samedi 16:00-18:00",
            filiere="Data Science", niveau="L3", format_mentorat="les_deux",
        ),
        dict(
            nom="Bertrand KPADONOU",
            matieres="Analyse, Suites et fonctions numériques, Équations différentielles, Algèbre, Probabilité, Théorie des graphes, Français, Anglais",
            competences="Résolution d'exercices",
            aptitudes="Pédagogie, Patience",
            centres_interet="Lecture, Débats",
            disponibilites="Mercredi 14:00-16:00;Dimanche 19:00-21:00",
            filiere="Tronc Commun", niveau="L2", format_mentorat="les_deux",
        ),
        # --- Nouveaux mentors (promotion IFRI, mix IA / Informatique-Maths) ---
        dict(
            nom="Cossi Alain GOHOUE",
            matieres="Analyse, Probabilité, Python",
            competences="Modélisation mathématique, Prétraitement de données",
            aptitudes="Patience, Pédagogie",
            centres_interet="Football, Cinéma",
            disponibilites="Lundi 10:00-12:00;Jeudi 15:00-17:00",
            filiere="Intelligence Artificielle", niveau="L2", format_mentorat="en_ligne",
        ),
        dict(
            nom="Vernon D. KUISOPA MANTE",
            matieres="Suites et fonctions numériques, Théorie des graphes, JavaScript",
            competences="Algorithmes d'apprentissage, Structuration de données",
            aptitudes="Rigueur, Sens de l'écoute",
            centres_interet="Échecs, Musique",
            disponibilites="Mardi 09:00-11:00;Samedi 14:00-16:00",
            filiere="Intelligence Artificielle", niveau="L2", format_mentorat="presentiel",
        ),
        dict(
            nom="Fabien E. DJOGBENOU",
            matieres="Python, SQL, Analyse",
            competences="Nettoyage de données, Visualisation",
            aptitudes="Communication claire, Motivation",
            centres_interet="Basket-ball, Lecture",
            disponibilites="Mercredi 11:00-13:00;Vendredi 18:00-20:00",
            filiere="Intelligence Artificielle", niveau="L3", format_mentorat="les_deux",
        ),
        dict(
            nom="Elvine S. ASSOGBA",
            matieres="Algèbre, Équations différentielles, Langage C",
            competences="Résolution d'exercices, Preuves mathématiques",
            aptitudes="Patience, Bienveillance",
            centres_interet="Danse, Lecture",
            disponibilites="Lundi 15:00-17:00;Samedi 10:00-12:00",
            filiere="Informatique et Mathématiques", niveau="L2", format_mentorat="presentiel",
        ),
        dict(
            nom="Andy Pierre BIOKOU",
            matieres="Théorie des graphes, Algèbre, SQL",
            competences="Modélisation, Optimisation",
            aptitudes="Rigueur, Ponctualité",
            centres_interet="Jeux vidéo, Sport",
            disponibilites="Jeudi 09:00-11:00;Dimanche 16:00-18:00",
            filiere="Informatique et Mathématiques", niveau="L2", format_mentorat="en_ligne",
        ),
        dict(
            nom="Mahougnon Jacob FAGBEDJI",
            matieres="Développement Web, JavaScript, Outils de base et gestion Windows/Linux",
            competences="Intégration frontend, Déploiement",
            aptitudes="Adaptabilité, Communication claire",
            centres_interet="Design, Musique",
            disponibilites="Mardi 14:00-16:00;Vendredi 09:00-11:00",
            filiere="Informatique et Mathématiques", niveau="L3", format_mentorat="les_deux",
        ),
    ]

    mentors = [Mentor(**d) for d in mentors_data]
    db.session.add_all(mentors)
    db.session.commit()

    # --- Avis anonymes (2 à 3 par mentor), attribués sans identité visible ---
    avis_par_mentor = {
        "Excel ADJOVI": [(9, "Explique très clairement, revue de code très utile."),
                          (8, "Sérieux et rigoureux, un peu pressé parfois.")],
        "Chimène AHOYO": [(10, "Extrêmement pédagogue, prend le temps d'expliquer."),
                           (9, "A rendu le Machine Learning compréhensible enfin.")],
        "Roméo DOSSOU-YOVO": [(7, "Compétent mais parfois difficile à joindre."),
                               (8, "Bonnes explications sur Linux et Docker.")],
        "Nadège ZOUNON": [(9, "Très ponctuelle, séances bien structurées."),
                           (8, "Solide en réseaux, explications concrètes.")],
        "Idriss BABA-MOUSSA": [(9, "Passionné, donne envie d'aller plus loin en cybersécu."),
                                (7, "Un peu exigeant mais on progresse vite.")],
        "Prisca HOUNSOU": [(10, "Bienveillante et très claire, jamais de jugement."),
                            (9, "Rend la data science accessible, super mentor.")],
        "Bertrand KPADONOU": [(9, "Patient, reprend depuis la base sans problème."),
                               (8, "Bon pédagogue pour l'analyse et l'algèbre.")],
        "Cossi Alain GOHOUE": [(8, "Sympa et disponible, bonnes bases en probabilité.")],
        "Vernon D. KUISOPA MANTE": [(7, "Rigoureux, un peu direct dans ses retours.")],
        "Fabien E. DJOGBENOU": [(9, "Très motivant, donne confiance rapidement.")],
        "Elvine S. ASSOGBA": [(9, "Patiente, explique les maths sans complexe.")],
        "Andy Pierre BIOKOU": [(8, "Ponctuel et carré, bon pour la théorie des graphes.")],
        "Mahougnon Jacob FAGBEDJI": [(8, "S'adapte bien au niveau de chacun.")],
    }

    for mentor in mentors:
        for note, commentaire in avis_par_mentor.get(mentor.nom, []):
            db.session.add(Avis(mentor_id=mentor.id, note=note, commentaire=commentaire))

    db.session.commit()
    print(f"[seed] {len(mentors)} mentors insérés avec leurs avis.")


with app.app_context():
    db.create_all()
    seed_db()


if __name__ == "__main__":
    app.run(debug=True)
