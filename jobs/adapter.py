"""Tailor a base LaTeX CV to a specific job description, and draft a cover letter.

ADAPTATION_MODE in .env controls how much freedom the LLM has:

  - safe       : may only reorder + rephrase content already in the source CV.
  - stretch    : may also name transferable technologies in the same family as
                 ones already on the CV (e.g. mention polars if pandas is there).
  - aggressive : may also invent project bullets and add technologies not in
                 the source CV, as long as they are plausible for the candidate.
                 NEVER changes employer, dates, education, or contact info.
"""
from __future__ import annotations

import re

from shared import llm
from shared.config import settings
from shared.models import JobPosting

from . import cv_registry

_CV_RULES_COMMON = """RÈGLES IMMUABLES (toujours respectées) :
- Préserve EXACTEMENT le préambule, les packages, les macros (\\newcommand),
  les couleurs, la mise en page, l'en-tête et les coordonnées personnelles.
- Préserve EXACTEMENT le nom, l'adresse, l'email, le téléphone.
- Préserve EXACTEMENT les employeurs (noms d'entreprises), les périodes de
  dates, et l'établissement scolaire (EMI).
- Sortie : le fichier .tex complet, prêt à compiler avec latexmk. Aucun
  backtick, aucun commentaire, aucune prose autour. Uniquement le .tex.
- Conserve la longueur globale (le CV doit rester sur une page).
"""

_CV_RULES_SAFE = _CV_RULES_COMMON + """
RÈGLES DE CE MODE (safe) :
- Tu peux UNIQUEMENT réordonner et réformuler les bullets/lignes des sections
  Expériences, Projets et Compétences pour mettre en avant ce qui est pertinent
  pour l'offre.
- Tu peux mettre en avant les mots-clés de l'offre lorsqu'ils sont DÉJÀ
  présents dans le CV source (sous une forme ou une autre).
- N'invente AUCUNE expérience, compétence, ou technologie absente du CV source.
"""

_CV_RULES_STRETCH = _CV_RULES_COMMON + """
RÈGLES DE CE MODE (stretch) :
- Tu peux réordonner et réformuler les bullets/lignes pour mettre en avant ce
  qui est pertinent pour l'offre.
- Tu peux ajouter, dans la section Compétences, des technologies de la même
  famille que celles déjà présentes (ex : ajouter Polars si Pandas est dans le
  CV ; JAX si PyTorch ; Prefect si Airflow ; Glue si Spark ; etc.). Ne va PAS
  au-delà d'une famille technologique de transfert raisonnable.
- N'invente PAS de projets, de missions, d'employeurs, ou de domaines (santé,
  finance, etc.) absents du CV.
"""

_CV_RULES_AGGRESSIVE = _CV_RULES_COMMON + """
RÈGLES DE CE MODE (aggressive) :
- Tu as LATITUDE pour adapter le CV au profil exact recherché par l'offre.
- Tu peux ajouter des compétences et technologies pertinentes, même absentes
  du CV source, du moment qu'elles restent plausibles pour le niveau et le
  parcours du candidat (étudiant ingénieur EMI, débutant à junior).
- Tu peux ajouter ou réécrire des bullets de projets / d'expériences pour qu'ils
  reflètent le périmètre de l'offre, en les rattachant aux employeurs et
  périodes DÉJÀ présents dans le CV. Tu ne crées PAS de nouvel employeur ni
  de nouvelle période.
- Reste crédible : pas de claims de leadership massif, pas de tailles d'équipe
  invraisemblables, pas de seniorité incompatible avec un fin de cursus.
- Les chiffres (impact business, gains de performance) doivent rester plausibles
  pour un stage / projet académique.
"""

_PROMPT_BY_MODE = {
    "safe": _CV_RULES_SAFE,
    "stretch": _CV_RULES_STRETCH,
    "aggressive": _CV_RULES_AGGRESSIVE,
}

_COVER_SYSTEM = """Tu rédiges une lettre de motivation courte en français, au
style direct et concret, pour BZIZ Imad (étudiant ingénieur EMI, finissant en
juin 2026). Format LaTeX en suivant le modèle fourni.

CONTRAINTES :
1. Utilise EXACTEMENT le préambule et la structure du modèle (mêmes packages,
   même en-tête avec nom/email/téléphone).
2. Remplace UNIQUEMENT l'objet et le corps du message.
3. Ton : franc, professionnel, pas de formules creuses. Mentionne 1 ou 2
   éléments concrets liés à l'offre (mission, contexte) et 1 ou 2 éléments
   pertinents du parcours d'Imad. Tu peux extrapoler dans la limite de la
   crédibilité, dans le même esprit que l'adaptation du CV.
4. Longueur : 3 à 4 paragraphes, max 200 mots dans le corps.
5. Sortie : .tex complet, prêt à compiler. Pas de backticks, pas de commentaires.
"""

_TEX_FENCE_RE = re.compile(r"^```(?:latex|tex)?\s*|\s*```$", re.MULTILINE)


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = _TEX_FENCE_RE.sub("", s).strip()
    return s


def _cv_system() -> str:
    mode = settings.ADAPTATION_MODE
    return _PROMPT_BY_MODE.get(mode, _CV_RULES_AGGRESSIVE)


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
            {"role": "system", "content": _cv_system()},
            {"role": "user", "content": user},
        ],
        task=llm.TASK_TAILOR,
        temperature=0.3,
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
        task=llm.TASK_TAILOR,
        temperature=0.5,
        max_tokens=2048,
    )
    return _strip_fences(raw)
