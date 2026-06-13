"""Per-job email body + subject + recruiter-email extraction.

Uses TAILOR_MODEL (Sonnet by default) for tone quality.
"""
from __future__ import annotations

from shared import llm
from shared.config import settings
from shared.models import JobPosting

_SYSTEM = """Tu rédiges l'email de candidature qu'Imad enverra avec son CV et
sa lettre de motivation en pièces jointes. Style : direct, professionnel,
français soigné, court (5-8 lignes max).

PROFIL DU CANDIDAT :
- BZIZ Imad — étudiant ingénieur EMI Rabat, fin de cursus juin 2026.
- Email : {email}
- Téléphone : +212 6 24 95 72 50

CONTRAINTES DU MESSAGE :
1. Objet : court, précis, format "Candidature — <intitulé> — <Nom Prénom>" en
   adaptant à la culture de l'offre (CDI/Stage). Pas de ALL CAPS.
2. Corps : appel formel ("Madame, Monsieur" ou nom du recruteur si donné),
   1 phrase d'ouverture qui cite l'offre par son intitulé, 2-3 phrases qui
   relient le profil à l'offre (extrapolation autorisée mais crédible), 1 phrase
   de disponibilité, formule de clôture.
3. Mentionne explicitement que le CV et la lettre sont en pièce jointe.
4. Ne mets PAS d'en-tête email (pas de "From:", pas de signature lourde).
   Le client Gmail s'en occupe. Termine par "Cordialement," sur sa propre ligne
   puis "BZIZ Imad" sur la ligne suivante.

EMAIL DU RECRUTEUR :
1. Si la description mentionne une adresse email de candidature (RH, recrutement),
   extrais-la dans recipient_email. Sinon, recipient_email = "".

Réponds en JSON strict :
{
  "subject": "...",
  "body": "...",
  "recipient_email": "..."   // ou "" si non trouvé
}
"""


def draft_email(job: JobPosting, base_label: str) -> dict[str, str]:
    sys = _SYSTEM.format(email=settings.GMAIL_ADDRESS or "imad37.bziz@gmail.com")
    user = (
        f"OFFRE :\n"
        f"Intitulé : {job.role}\n"
        f"Entreprise : {job.company}\n"
        f"Localisation : {job.location}\n"
        f"Contrat : {job.contract_type}\n"
        f"CV de base utilisé : {base_label}\n\n"
        f"Description complète :\n{job.jd_text[:4000]}"
    )
    data = llm.chat_json(
        [
            {"role": "system", "content": sys},
            {"role": "user", "content": user},
        ],
        task=llm.TASK_EMAIL,
        temperature=0.4,
        max_tokens=900,
    )
    return {
        "subject": str(data.get("subject", "")).strip(),
        "body": str(data.get("body", "")).strip(),
        "recipient_email": str(data.get("recipient_email", "")).strip(),
    }
