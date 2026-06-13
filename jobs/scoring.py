"""Score a JD's fit against the user's profile (1..5)."""
from __future__ import annotations

from shared import llm
from shared.models import JobPosting

_SYSTEM = """Tu évalues l'adéquation entre une offre d'emploi et le profil
suivant :

PROFIL :
- BZIZ Imad, ingénieur en fin de cursus à l'EMI Rabat (Modélisation &
  Informatique Scientifique), diplôme juin 2026.
- Recherche un CDI au Maroc (ou remote ouvert au Maroc).
- 3 CV de base : IA/ML, Data Engineering, Data/Analytics.
- Maîtrise : Python, SQL, ML/Deep Learning, LLMs/RAG, pipelines data,
  cloud (Azure/AWS), Docker, Git.
- Junior à mid-junior. Pas de séniorité technique avancée, pas de management.

Score de 1 à 5 :
  1 = totalement hors profil (ex : développeur Cobol senior, médecin)
  2 = secteur lointain (ex : développeur PHP backend pur sans data)
  3 = adjacent (ex : ingé soft data-adjacent, BI classique)
  4 = bon match (ex : data engineer junior, ML engineer junior, AI dev)
  5 = excellent match (ex : ML/AI engineer junior IA générative, exactement le profil)

Pénalise si l'offre demande >3 ans d'expérience, ou un domaine inconnu
(finance quantitative, biomédical pointu) sans mention de profil débutant.

Réponds en JSON strict : {"score": 1-5, "reason": "..."} (reason max 200 chars)."""


def score_job(job: JobPosting) -> tuple[int, str]:
    user = (
        f"Intitulé : {job.role}\n"
        f"Entreprise : {job.company}\n"
        f"Contrat : {job.contract_type}\n"
        f"Localisation : {job.location}\n"
        f"Résumé : {job.jd_summary}\n\n"
        f"Description : {job.jd_text[:2500]}"
    )
    try:
        data = llm.chat_json(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user},
            ],
            task=llm.TASK_DISCOVER,
            max_tokens=300,
        )
        score = int(data.get("score", 0))
        reason = str(data.get("reason", "")).strip()
        return max(1, min(5, score)) if score else 0, reason
    except Exception as e:
        print(f"[scoring] failed: {e}")
        return 0, f"scoring error: {e}"
