"""Tailor a base LaTeX CV to a specific job description, and draft a cover letter."""
from __future__ import annotations

import re

from shared import llm
from shared.models import JobPosting

from . import cv_registry

_CV_SYSTEM = """Tu adaptes un CV LaTeX existant à une offre d'emploi spécifique.

RÈGLES STRICTES (à respecter absolument) :
1. Préserve EXACTEMENT le préambule, les packages, les macros (\\newcommand),
   les couleurs, la mise en page, l'en-tête et les coordonnées personnelles.
2. N'invente AUCUNE expérience, compétence, technologie, école, employeur ou date
   qui n'apparaît pas déjà dans le CV source.
3. Tu peux UNIQUEMENT :
   - Réécrire le contenu de la section "Profil Professionnel" pour refléter
     l'intitulé du poste et le vocabulaire de l'offre.
   - Réordonner et réformuler les bullets/lignes des sections Expériences,
     Projets et Compétences pour mettre en avant ce qui est pertinent pour
     l'offre, sans inventer de contenu.
   - Mettre en avant les mots-clés de l'offre lorsqu'ils sont déjà présents
     (sous une forme ou une autre) dans le CV source.
4. Conserve la longueur globale (le CV doit rester sur une page).
5. Sortie : le fichier .tex complet, prêt à compiler avec latexmk. Pas de
   backticks, pas de commentaires, pas de prose autour. Uniquement le .tex.
"""

_COVER_SYSTEM = """Tu rédiges une lettre de motivation courte en français, au
style direct et concret, pour BZIZ Imad (étudiant ingénieur EMI, finissant en
juin 2026). Format LaTeX en suivant le modèle fourni.

CONTRAINTES :
1. Utilise EXACTEMENT le préambule et la structure du modèle (mêmes packages,
   même en-tête avec nom/email/téléphone).
2. Remplace UNIQUEMENT l'objet et le corps du message.
3. Ton : franc, professionnel, pas de formules creuses. Mentionne 1 ou 2
   éléments concrets liés à l'offre (mission, contexte) et 1 ou 2 éléments
   pertinents du parcours d'Imad (sans inventer).
4. Longueur : 3 à 4 paragraphes, max 200 mots dans le corps.
5. Sortie : .tex complet, prêt à compiler. Pas de backticks, pas de commentaires.
"""

_TEX_FENCE_RE = re.compile(r"^```(?:latex|tex)?\s*|\s*```$", re.MULTILINE)


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = _TEX_FENCE_RE.sub("", s).strip()
    return s


def tailor_cv(job: JobPosting, base_label: str) -> str:
    base = cv_registry.get(base_label)
    base_tex = base.read()
    user = (
        f"OFFRE :\nIntitulé : {job.role}\n"
        f"Entreprise : {job.company}\n"
        f"Localisation : {job.location}\n"
        f"Contrat : {job.contract_type}\n\n"
        f"Description complète :\n{job.jd_text}\n\n"
        f"---\nCV SOURCE (.tex) :\n{base_tex}"
    )
    raw = llm.chat(
        [
            {"role": "system", "content": _CV_SYSTEM},
            {"role": "user", "content": user},
        ],
        quality=True,
        temperature=0.2,
        max_tokens=8192,
    )
    return _strip_fences(raw)


def tailor_cover_letter(job: JobPosting, cover_template: str) -> str:
    user = (
        f"OFFRE :\nIntitulé : {job.role}\n"
        f"Entreprise : {job.company}\n"
        f"Localisation : {job.location}\n"
        f"Contrat : {job.contract_type}\n\n"
        f"Description :\n{job.jd_text[:3500]}\n\n"
        f"---\nMODÈLE DE LETTRE (.tex) à adapter :\n{cover_template}"
    )
    raw = llm.chat(
        [
            {"role": "system", "content": _COVER_SYSTEM},
            {"role": "user", "content": user},
        ],
        quality=True,
        temperature=0.4,
        max_tokens=2048,
    )
    return _strip_fences(raw)
