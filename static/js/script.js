const form = document.getElementById("search-form");
const resultsSection = document.getElementById("results-section");
const resultsGrid = document.getElementById("results-grid");
const resultsCount = document.getElementById("results-count");
const emptyState = document.getElementById("empty-state");
const errorState = document.getElementById("error-state");

const nameSearchForm = document.getElementById("name-search-form");
const nameResultsSection = document.getElementById("name-results");
const nameResultsGrid = document.getElementById("name-results-grid");
const nameQuerySpan = document.getElementById("name-query");
const nameResultsClose = document.getElementById("name-results-close");

const joursCheckRow = document.getElementById("jours-check-row");
const jourToutesCheckbox = document.getElementById("jour-toute-semaine");
const jourCheckboxes = Array.from(joursCheckRow.querySelectorAll('input[type="checkbox"]:not(#jour-toute-semaine)'));

const sidebarList = document.getElementById("sidebar-list");
const sidebarEmpty = document.getElementById("sidebar-empty");
const sidebarCount = document.getElementById("sidebar-count");

const STORAGE_KEY = "mentorlink_mes_demandes";

const FORMAT_LABELS = {
  presentiel: "Présentiel",
  en_ligne: "En ligne",
  les_deux: "Présentiel & En ligne",
};

// --- Cases à cocher : "Toute la semaine" coche/décoche tous les jours ---
jourToutesCheckbox.addEventListener("change", () => {
  jourCheckboxes.forEach(cb => { cb.checked = jourToutesCheckbox.checked; });
});

jourCheckboxes.forEach(cb => {
  cb.addEventListener("change", () => {
    jourToutesCheckbox.checked = jourCheckboxes.every(c => c.checked);
  });
});

function joursSelectionnes() {
  return jourCheckboxes.filter(cb => cb.checked).map(cb => cb.value);
}

// ===========================================================
// Panneau "Mes demandes" (persisté dans le navigateur via localStorage,
// puisque l'application n'a pas d'authentification)
// ===========================================================
function chargerMesDemandes() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || [];
  } catch (e) {
    return [];
  }
}

function sauvegarderMesDemandes(liste) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(liste));
}

function ajouterDemandeLocale(demande) {
  const liste = chargerMesDemandes();
  liste.unshift(demande); // plus récente en premier
  sauvegarderMesDemandes(liste);
  renderSidebar();
}

const STATUT_LABELS = {
  acceptee: "✅ Envoyée",
  refusee: "❌ Refusée (complet)",
  annulee: "✖️ Annulée",
};

function renderSidebar() {
  const liste = chargerMesDemandes();
  sidebarCount.textContent = liste.length;

  const statsAssignes = document.getElementById("stats-mentors-assignes");
  const statsEnvoyees = document.getElementById("stats-demandes-envoyees");
  if (statsAssignes) statsAssignes.textContent = liste.filter(d => d.statut === "acceptee").length;
  if (statsEnvoyees) statsEnvoyees.textContent = liste.length;

  if (liste.length === 0) {
    sidebarList.innerHTML = "";
    sidebarList.appendChild(sidebarEmpty);
    return;
  }

  sidebarList.innerHTML = liste.map(d => `
    <div class="sidebar-item">
      <div class="sidebar-item-name">${d.mentor_nom}</div>
      <span class="sidebar-item-status envoyee-${d.statut}">${STATUT_LABELS[d.statut] || d.statut}</span>
      <button type="button" class="btn-annuler-demande" data-demande-id="${d.demande_id}"
        ${d.statut === "annulee" || d.statut === "refusee" ? "disabled" : ""}>
        ${d.statut === "annulee" ? "Déjà annulée" : "Annuler"}
      </button>
    </div>
  `).join("");
}

// Annulation d'une demande depuis le panneau latéral
sidebarList.addEventListener("click", async (e) => {
  const btn = e.target.closest(".btn-annuler-demande");
  if (!btn || btn.disabled) return;

  const demandeId = btn.dataset.demandeId;
  btn.disabled = true;
  btn.textContent = "Annulation...";

  try {
    const res = await fetch(`/api/demande/${demandeId}/annuler`, { method: "POST" });
    const data = await res.json();

    if (!res.ok) {
      btn.disabled = false;
      btn.textContent = "Annuler";
      return;
    }

    const liste = chargerMesDemandes();
    const item = liste.find(d => String(d.demande_id) === String(demandeId));
    if (item) item.statut = "annulee";
    sauvegarderMesDemandes(liste);
    renderSidebar();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "Annuler";
  }
});

// Resynchronisation avec le serveur au chargement de la page
async function resyncSidebar() {
  const liste = chargerMesDemandes();
  if (liste.length === 0) return;

  const ids = liste.map(d => d.demande_id).join(",");
  try {
    const res = await fetch(`/api/demandes/etat?ids=${encodeURIComponent(ids)}`);
    const data = await res.json();
    const parId = Object.fromEntries((data.resultats || []).map(r => [String(r.demande_id), r]));

    liste.forEach(d => {
      const serveur = parId[String(d.demande_id)];
      if (serveur) d.statut = serveur.statut;
    });
    sauvegarderMesDemandes(liste);
  } catch (err) {
    // pas grave si ça échoue, on garde l'état local
  }
  renderSidebar();
}

renderSidebar();
resyncSidebar();

function scoreRingSVG(score) {
  const radius = 22;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (score / 100) * circumference;
  return `
    <svg class="score-ring" viewBox="0 0 54 54">
      <circle cx="27" cy="27" r="${radius}" fill="none" stroke="rgba(136,153,170,0.2)" stroke-width="4"/>
      <circle cx="27" cy="27" r="${radius}" fill="none" stroke="#1de9b6" stroke-width="4"
        stroke-dasharray="${circumference}" stroke-dashoffset="${offset}"
        stroke-linecap="round" transform="rotate(-90 27 27)"/>
      <text x="27" y="31" text-anchor="middle">${Math.round(score)}%</text>
    </svg>`;
}

function demandeBlockHTML(mentorId) {
  return `
    <button type="button" class="btn-demande" data-mentor-id="${mentorId}">
      Faire une demande de mentorat
    </button>
    <div class="demande-status" id="demande-status-${mentorId}"></div>`;
}

function starsHTML(note) {
  // note est sur 10 dans le modèle (fusionné avec le vrai projet) -> ramené sur 5 étoiles
  const sur5 = note / 2;
  const pleines = Math.round(sur5);
  let html = "";
  for (let i = 1; i <= 5; i++) {
    html += i <= pleines ? "★" : "☆";
  }
  return html;
}

function avisHTML(m) {
  if (!m.nb_avis || m.nb_avis === 0) {
    return `<div class="avis-block avis-vide">Pas encore d'avis</div>`;
  }
  const commentaires = (m.commentaires || [])
    .map(c => `<div class="avis-commentaire">"${c}"</div>`).join("");
  return `
    <div class="avis-block">
      <span class="avis-etoiles">${starsHTML(m.note_moyenne)}</span>
      <span class="avis-note">${m.note_moyenne}/10</span>
      <span class="avis-count">(${m.nb_avis} avis anonyme${m.nb_avis > 1 ? "s" : ""})</span>
      ${commentaires}
    </div>`;
}

function mentorCard(m, index) {
  const chipsMatieres = m.matieres_communes.map(mat => `<span class="chip">${mat}</span>`).join("");
  const chipsAptitudes = (m.aptitudes || [])
    .map(a => `<span class="chip ${m.aptitude_correspond ? 'chip-match' : 'chip-alt'}">${a}</span>`).join("");
  const dispo = m.disponibilites.join(", ");
  const delay = index * 80;

  return `
    <div class="col-md-6 col-lg-4">
      <div class="mentor-card" style="animation-delay:${delay}ms">
        ${scoreRingSVG(m.score)}
        <div class="mentor-name" title="${m.nom}">${m.nom}</div>
        <div class="mentor-meta">${m.filiere} — ${m.niveau}</div>
        ${avisHTML(m)}
        <div class="mentor-detail"><strong>Matières / compétences en commun :</strong></div>
        <div class="chip-row">${chipsMatieres}</div>
        ${chipsAptitudes ? `<div class="mentor-detail"><strong>Aptitudes :</strong></div><div class="chip-row">${chipsAptitudes}</div>` : ""}
        <div class="mentor-detail"><strong>Disponibilités :</strong> ${dispo}</div>
        <div class="mentor-detail mb-2"><strong>Format :</strong></div>
        <span class="format-badge">${FORMAT_LABELS[m.format_mentorat] || m.format_mentorat}</span>
        <div class="mentor-detail mt-2"><strong>Places restantes :</strong> ${m.places_restantes}/30</div>
        ${demandeBlockHTML(m.id)}
      </div>
    </div>`;
}

function mentorDirectoryCard(m, index) {
  const chipsMatieres = (m.matieres || []).map(mat => `<span class="chip">${mat}</span>`).join("");
  const chipsCompetences = (m.competences || []).map(c => `<span class="chip chip-alt">${c}</span>`).join("");
  const chipsAptitudes = (m.aptitudes || []).map(a => `<span class="chip chip-alt">${a}</span>`).join("");
  const dispo = m.disponibilites.join(", ");
  const delay = index * 80;

  return `
    <div class="col-md-6 col-lg-4">
      <div class="mentor-card" style="animation-delay:${delay}ms">
        <div class="mentor-name" title="${m.nom}">${m.nom}</div>
        <div class="mentor-meta">${m.filiere} — ${m.niveau}</div>
        ${avisHTML(m)}
        ${chipsMatieres ? `<div class="mentor-detail"><strong>Matières :</strong></div><div class="chip-row">${chipsMatieres}</div>` : ""}
        ${chipsCompetences ? `<div class="mentor-detail"><strong>Compétences :</strong></div><div class="chip-row">${chipsCompetences}</div>` : ""}
        ${chipsAptitudes ? `<div class="mentor-detail"><strong>Aptitudes :</strong></div><div class="chip-row">${chipsAptitudes}</div>` : ""}
        <div class="mentor-detail"><strong>Disponibilités :</strong> ${dispo}</div>
        <div class="mentor-detail mb-2"><strong>Format :</strong></div>
        <span class="format-badge">${FORMAT_LABELS[m.format_mentorat] || m.format_mentorat}</span>
        <div class="mentor-detail mt-2"><strong>Places restantes :</strong> ${m.places_restantes}/30</div>
        ${demandeBlockHTML(m.id)}
      </div>
    </div>`;
}

// --- Gestion des demandes de mentorat (délégation d'événement) ---
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".btn-demande");
  if (!btn) return;

  const mentorId = btn.dataset.mentorId;
  const statusEl = document.getElementById(`demande-status-${mentorId}`);

  const nom = window.prompt("Quel est votre nom (pour la demande de mentorat) ?");
  if (!nom || !nom.trim()) return;

  btn.disabled = true;
  btn.textContent = "Envoi...";

  try {
    const res = await fetch(`/api/demander/${mentorId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nom_etudiant: nom.trim() }),
    });
    const data = await res.json();

    if (!res.ok) {
      statusEl.textContent = data.error || "Erreur lors de la demande.";
      statusEl.className = "demande-status demande-refusee";
      btn.disabled = false;
      btn.textContent = "Faire une demande de mentorat";
      return;
    }

    statusEl.textContent = data.statut === "acceptee" ? `✅ ${data.message}` : `❌ ${data.message}`;
    statusEl.className = "demande-status " + (data.statut === "acceptee" ? "demande-acceptee" : "demande-refusee");
    btn.textContent = data.statut === "acceptee" ? "Demande envoyée" : "Réessayer plus tard";
    if (data.statut === "acceptee") {
      btn.disabled = true;
      ajouterDemandeLocale({
        demande_id: data.demande_id,
        mentor_id: data.mentor_id,
        mentor_nom: data.mentor_nom,
        statut: data.statut,
      });
    } else {
      btn.disabled = false;
    }
  } catch (err) {
    statusEl.textContent = "Impossible de contacter le serveur.";
    statusEl.className = "demande-status demande-refusee";
    btn.disabled = false;
    btn.textContent = "Faire une demande de mentorat";
  }
});

// --- Recherche par compatibilité ---
form.addEventListener("submit", async (e) => {
  e.preventDefault();

  errorState.classList.add("d-none");
  emptyState.classList.add("d-none");
  resultsSection.classList.add("d-none");

  const submitBtn = form.querySelector(".btn-search");
  const originalLabel = submitBtn.textContent;
  submitBtn.textContent = "Recherche...";
  submitBtn.disabled = true;
  submitBtn.style.opacity = "0.75";

  const payload = {
    matieres: document.getElementById("matieres").value,
    jours: joursSelectionnes().join(","),
    heure_debut: document.getElementById("heure_debut").value,
    heure_fin: document.getElementById("heure_fin").value,
    filiere: document.getElementById("filiere").value,
    competences: document.getElementById("competences").value,
    aptitude: document.getElementById("aptitude").value,
    niveau: document.getElementById("niveau").value,
  };

  try {
    const res = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (!res.ok) {
      errorState.textContent = data.error || "Une erreur est survenue.";
      errorState.classList.remove("d-none");
      return;
    }

    if (data.count === 0) {
      emptyState.classList.remove("d-none");
      return;
    }

    resultsCount.textContent = `${data.count} résultat${data.count > 1 ? "s" : ""}`;
    resultsGrid.innerHTML = data.resultats.map((m, i) => mentorCard(m, i)).join("");
    resultsSection.classList.remove("d-none");
    resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    errorState.textContent = "Impossible de contacter le serveur.";
    errorState.classList.remove("d-none");
  } finally {
    submitBtn.textContent = originalLabel;
    submitBtn.disabled = false;
    submitBtn.style.opacity = "1";
  }
});

// --- Recherche par nom de mentor ---
nameSearchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = document.getElementById("name-search-input").value.trim();
  if (!q) return;

  try {
    const res = await fetch(`/api/mentors/search-name?q=${encodeURIComponent(q)}`);
    const data = await res.json();

    nameQuerySpan.textContent = q;

    if (data.count === 0) {
      nameResultsGrid.innerHTML = `<p class="empty-state">Aucun mentor ne correspond à "${q}".</p>`;
    } else {
      nameResultsGrid.innerHTML = data.resultats.map((m, i) => mentorDirectoryCard(m, i)).join("");
    }
    nameResultsSection.classList.remove("d-none");
    nameResultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    nameResultsGrid.innerHTML = `<p class="error-state">Impossible de contacter le serveur.</p>`;
    nameResultsSection.classList.remove("d-none");
  }
});

nameResultsClose.addEventListener("click", () => {
  nameResultsSection.classList.add("d-none");
  document.getElementById("name-search-input").value = "";
});
