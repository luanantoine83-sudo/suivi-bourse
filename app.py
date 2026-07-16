import json
import re
import time
from datetime import date
from html import unescape
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import streamlit as st
from bs4 import BeautifulSoup

st.set_page_config(
    page_title="Suivi boursier",
    page_icon="📈",
    layout="wide"
)

URL_AXA = "https://www.boursorama.com/cours/1rPCS/"
URL_FDJ = "https://www.boursorama.com/cours/1rPFDJU/"
URL_SANOFI = "https://www.boursorama.com/cours/1rPSAN/"
URL_AIR_LIQUIDE = "https://www.boursorama.com/cours/1rPAI/"
URL_TOTAL_ENERGIES = "https://www.boursorama.com/cours/1rPTTE/"
URL_VINCI = "https://www.boursorama.com/cours/1rPDG/"
URL_LVMH = "https://www.boursorama.com/cours/1rPMC/"
URL_SCHNEIDER_ELECTRICS = "https://www.boursorama.com/cours/1rPSU/"


def nettoyer_page_html(html_page):
    texte_page = re.sub(r"<[^>]+>", " ", html_page)
    texte_page = unescape(texte_page)
    texte_page = texte_page.replace("\xa0", " ")
    texte_page = texte_page.replace("&nbsp;", " ")
    texte_page = re.sub(r"\s+", " ", texte_page)

    return texte_page


def telecharger_page_boursorama(url, nombre_tentatives=3):
    # On se fait passer pour un vrai navigateur (Chrome sur Windows) pour
    # limiter le risque d'être bloqué ou de recevoir une page dégradée.
    en_tetes = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    derniere_erreur = None

    for tentative in range(nombre_tentatives):
        try:
            requete = Request(url, headers=en_tetes)

            with urlopen(requete, timeout=10) as response:
                html_page = response.read().decode("utf-8", errors="ignore")

            # Si la page reçue est anormalement courte, on considère que le
            # site n'a pas renvoyé la vraie page (bocage / erreur temporaire)
            # et on retente.
            if len(html_page) < 5000:
                raise ValueError("Page reçue trop courte, probablement invalide")

            return html_page

        except (HTTPError, URLError, TimeoutError, ValueError) as erreur:
            derniere_erreur = erreur
            # Petite pause avant de retenter, pour ne pas enchaîner les
            # requêtes trop vite (ce qui peut déclencher un blocage).
            time.sleep(0.6 * (tentative + 1))

    raise derniere_erreur if derniere_erreur else RuntimeError("Échec du téléchargement")


@st.cache_data(ttl=300, show_spinner=False)
def recuperer_donnees_bitcoin():
    """
    Récupère le cours actuel du Bitcoin en USD et sa variation YTD via
    l'API CoinGecko (gratuite, sans clé requise). On préfère cette API à
    du scraping Boursorama : c'est une source pensée pour donner des
    données au format JSON, donc bien plus stable et fiable qu'une page
    web faite pour être lue par des humains.
    """
    en_tetes = {"User-Agent": "Mozilla/5.0"}

    try:
        # 1. Cours actuel
        requete_prix = Request(
            "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
            headers=en_tetes
        )
        with urlopen(requete_prix, timeout=10) as reponse:
            prix_actuel = json.loads(reponse.read())["bitcoin"]["usd"]

        # 2. Cours au 1er janvier de l'année en cours (pour calculer le YTD)
        premier_janvier = date(date.today().year, 1, 1).strftime("%d-%m-%Y")
        requete_historique = Request(
            f"https://api.coingecko.com/api/v3/coins/bitcoin/history"
            f"?date={premier_janvier}&localization=false",
            headers=en_tetes
        )
        with urlopen(requete_historique, timeout=10) as reponse:
            prix_premier_janvier = json.loads(reponse.read())["market_data"]["current_price"]["usd"]

        variation_ytd = (prix_actuel - prix_premier_janvier) / prix_premier_janvier * 100

        cours_affiche = f"{prix_actuel:,.0f} $".replace(",", " ")
        variation_affichee = f"{'+' if variation_ytd >= 0 else ''}{variation_ytd:.2f}%".replace(".", ",")

        return cours_affiche, variation_affichee

    except Exception:
        return "N/D", "N/D"


@st.cache_data(ttl=300, show_spinner=False)
def recuperer_page_boursorama(url):
    """
    Télécharge la page Boursorama UNE SEULE FOIS pour cette URL, et garde
    le résultat en cache 5 minutes. Avant, le cours, la variation et le
    consensus déclenchaient chacun leur propre téléchargement (3 requêtes
    par action, 24 au total pour 8 actions à chaque actualisation), ce qui
    ralentissait tout et augmentait fortement le risque d'être bloqué par
    Boursorama. Désormais : 1 requête par action, réutilisée pour tout, et
    mise en cache pour éviter de re-scraper à chaque clic.

    On garde à la fois le HTML brut (nécessaire pour cibler précisément
    l'élément du cours) et le texte nettoyé (utilisé pour la variation et
    le consensus).
    """
    html_page = telecharger_page_boursorama(url)
    texte_page = nettoyer_page_html(html_page)
    return html_page, texte_page


def recuperer_cours_boursorama(html_page):
    """
    Le cours est désormais récupéré en ciblant directement l'élément HTML
    que Boursorama utilise pour l'afficher (une balise <span> avec la
    classe "c-instrument--last"), au lieu de chercher un nombre suivi de
    "EUR" n'importe où dans le texte de la page. L'ancienne méthode
    pouvait accidentellement capturer un autre nombre présent ailleurs
    sur la page (une variation, un ratio, etc.), ce qui donnait un cours
    tronqué ou incorrect.
    """
    try:
        soupe = BeautifulSoup(html_page, "html.parser")

        element_cours = soupe.select_one(
            "span.c-instrument--last, span.c-instrument.c-instrument--last"
        )

        if element_cours and element_cours.get_text(strip=True):
            valeur = element_cours.get_text(strip=True)
            valeur = valeur.replace("\xa0", "").replace(" ", "")
            return valeur + " €"

        # Solution de secours si la structure de la page a changé et que
        # l'élément ci-dessus n'a pas été trouvé : on retente avec la
        # méthode par texte, mais en exigeant un nombre complet (au moins
        # un chiffre avant la virgule et jusqu'à 3 chiffres après), pour
        # éviter d'attraper un nombre tronqué.
        texte_page = nettoyer_page_html(html_page)
        recherche = re.search(
            r"Cours\s+.*?([0-9]{1,4}[\s\u00a0]?[0-9]{0,3},[0-9]{2,3})\s*(?:\(c\))?\s*EUR",
            texte_page,
            re.IGNORECASE
        )

        if recherche:
            return recherche.group(1).replace(" ", "").replace("\xa0", "") + " €"

        return "N/D"

    except Exception:
        return "N/D"


def recuperer_variation_ytd_boursorama(texte_page):
    try:
        recherche = re.search(
            r"1\s*er\s*Janvier\s*([+-]?[0-9]{1,3},[0-9]{1,2}\s*%)",
            texte_page,
            re.IGNORECASE
        )

        if recherche:
            return recherche.group(1).replace(" ", "")

        return "N/D"

    except Exception:
        return "N/D"


def consensus_non_disponible():
    return {
        "note": "N/D",
        "libelle": "N/D",
        "classe": "empty-cell"
    }


def construire_consensus_depuis_note(note):
    note_nombre = float(note.replace(",", "."))

    if 1 <= note_nombre < 2:
        libelle = "Acheter"
        classe = "consensus-buy"
    elif 2 <= note_nombre < 3:
        libelle = "Renforcer"
        classe = "consensus-reinforce"
    elif 3 <= note_nombre < 4:
        libelle = "Conserver"
        classe = "consensus-hold"
    elif 4 <= note_nombre < 5:
        libelle = "Alléger"
        classe = "consensus-reduce"
    elif 5 <= note_nombre <= 6:
        libelle = "Vendre"
        classe = "consensus-sell"
    else:
        return consensus_non_disponible()

    return {
        "note": note,
        "libelle": libelle,
        "classe": classe
    }


def extraire_section_consensus(texte_page):
    texte_minuscule = texte_page.lower()

    positions = [
        match.start()
        for match in re.finditer(
            r"consensus des analystes",
            texte_minuscule,
            re.IGNORECASE
        )
    ]

    if not positions:
        return texte_page

    marqueurs_fin = [
        "évolution des prévisions",
        "evolution des prévisions",
        "evolution des previsions",
        "dernières recommandations",
        "dernieres recommandations",
        "dernières actualités",
        "dernieres actualites",
        "actualités",
        "actualites",
        "données financières",
        "donnees financieres",
        "analyse technique",
        "historique"
    ]

    for debut_section in reversed(positions):
        fin_section = len(texte_page)

        for marqueur in marqueurs_fin:
            position_fin = texte_minuscule.find(marqueur, debut_section + 1)

            if position_fin != -1 and position_fin < fin_section:
                fin_section = position_fin

        section = texte_page[debut_section:fin_section]

        contient_echelle = (
            re.search(r"1\.\s*Acheter", section, re.IGNORECASE)
            and re.search(r"5\.\s*Vendre", section, re.IGNORECASE)
        )

        if contient_echelle:
            return section

    return texte_page[positions[-1]:]


def normaliser_note(note):
    try:
        note_nombre = float(note.replace(",", "."))

        if 1 <= note_nombre <= 6:
            return f"{note_nombre:.2f}".replace(".", ",")

    except Exception:
        pass

    return None


def extraire_note_depuis_zone(zone):
    modeles_precis = [
        r"([1-6],[0-9]{1,2})\s*1\.\s*Acheter",
        r"1\.\s*Acheter\s*([1-6],[0-9]{1,2})\s*2\.\s*Renforcer",
        r"2\.\s*Renforcer\s*([1-6],[0-9]{1,2})\s*3\.\s*Conserver",
        r"3\.\s*Conserver\s*([1-6],[0-9]{1,2})\s*4\.\s*Alléger",
        r"4\.\s*Alléger\s*([1-6],[0-9]{1,2})\s*5\.\s*Vendre",
        r"5\.\s*Vendre\s*([1-6],[0-9]{1,2})"
    ]

    for modele in modeles_precis:
        recherche = re.search(modele, zone, re.IGNORECASE)

        if recherche:
            note = normaliser_note(recherche.group(1))

            if note:
                return note

    notes_trouvees = re.findall(
        r"(?<![\d,])([1-6],[0-9]{1,2})(?!\s*%)(?![\d,])",
        zone
    )

    for note_trouvee in notes_trouvees:
        note = normaliser_note(note_trouvee)

        if note:
            return note

    return None


def extraire_note_consensus(section_consensus):
    zones_a_tester = []

    potentiels = list(
        re.finditer(
            r"Potentiel\s*:\s*[+-]?[0-9]{1,3},[0-9]{1,2}\s*%",
            section_consensus,
            re.IGNORECASE
        )
    )

    for potentiel in potentiels:
        debut_zone = potentiel.end()

        recherche_fin_echelle = re.search(
            r"5\.\s*Vendre",
            section_consensus[debut_zone:],
            re.IGNORECASE
        )

        if recherche_fin_echelle:
            fin_zone = debut_zone + recherche_fin_echelle.end() + 150
        else:
            fin_zone = min(len(section_consensus), debut_zone + 1000)

        zones_a_tester.append(section_consensus[debut_zone:fin_zone])

    recherche_echelle_complete = re.search(
        r"1\.\s*Acheter.*?5\.\s*Vendre",
        section_consensus,
        re.IGNORECASE
    )

    if recherche_echelle_complete:
        debut_zone = max(0, recherche_echelle_complete.start() - 200)
        fin_zone = min(len(section_consensus), recherche_echelle_complete.end() + 150)
        zones_a_tester.append(section_consensus[debut_zone:fin_zone])

    zones_a_tester.append(section_consensus[:1800])

    for zone in zones_a_tester:
        note = extraire_note_depuis_zone(zone)

        if note:
            return note

    return None


def recuperer_consensus_boursorama(texte_page):
    try:
        section_consensus = extraire_section_consensus(texte_page)
        note = extraire_note_consensus(section_consensus)

        if not note:
            return consensus_non_disponible()

        return construire_consensus_depuis_note(note)

    except Exception:
        return consensus_non_disponible()


def classe_variation(variation):
    if variation.startswith("-"):
        return "variation-negative"

    if variation.startswith("+"):
        return "variation-positive"

    return "empty-cell"


def afficher_consensus(consensus):
    return (
        f'<span class="{consensus["classe"]}">'
        f'{consensus["note"]} · {consensus["libelle"]}'
        f'</span>'
    )


ACTIONS = [
    ("axa", "AXA", URL_AXA),
    ("fdj", "FDJ", URL_FDJ),
    ("sanofi", "Sanofi", URL_SANOFI),
    ("air_liquide", "Air Liquide", URL_AIR_LIQUIDE),
    ("total_energies", "Total Energies", URL_TOTAL_ENERGIES),
    ("vinci", "Vinci", URL_VINCI),
    ("lvmh", "LVMH", URL_LVMH),
    ("schneider_electrics", "Schneider Electrics", URL_SCHNEIDER_ELECTRICS),
]

donnees = {}

# On télécharge chaque page UNE SEULE FOIS (au lieu de 3 fois avant), puis
# on en extrait le cours, la variation et le consensus. Si le téléchargement
# échoue malgré les tentatives automatiques, on affiche "N/D" proprement
# au lieu de faire planter toute la page.
for cle, nom_affiche, url in ACTIONS:
    try:
        html_page, texte_page = recuperer_page_boursorama(url)
        cours = recuperer_cours_boursorama(html_page)
        variation_ytd = recuperer_variation_ytd_boursorama(texte_page)
        consensus = recuperer_consensus_boursorama(texte_page)
    except Exception:
        cours = "N/D"
        variation_ytd = "N/D"
        consensus = consensus_non_disponible()

    donnees[cle] = {
        "nom": nom_affiche,
        "cours": cours,
        "variation_ytd": variation_ytd,
        "consensus_html": afficher_consensus(consensus),
    }

    # Petite pause entre deux actions pour rester "poli" avec le site et
    # éviter de déclencher un blocage anti-robot.
    time.sleep(0.4)

# Bitcoin : cours et variation YTD via CoinGecko (voir fonction dédiée
# plus haut). Pas de consensus pour une crypto, donc case laissée vide
# et grisée comme pour les cas "N/D".
cours_bitcoin, variation_ytd_bitcoin = recuperer_donnees_bitcoin()

donnees["bitcoin"] = {
    "nom": "Bitcoin",
    "cours": cours_bitcoin,
    "variation_ytd": variation_ytd_bitcoin,
    "consensus_html": '<span class="empty-cell">—</span>',
}

st.markdown(
    """
    <style>
        .main {
            background-color: #f7f8fa;
        }

        .block-container {
            padding-top: 3rem;
            padding-left: 4rem;
            padding-right: 4rem;
            max-width: 1100px;
        }

        .page-title {
            font-size: 42px;
            font-weight: 700;
            color: #111827;
            margin-bottom: 8px;
        }

        .page-subtitle {
            font-size: 16px;
            color: #6b7280;
            margin-bottom: 32px;
        }

        .table-card {
            background: white;
            border-radius: 18px;
            padding: 24px;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.06);
        }

        table {
            width: 100%;
            border-collapse: collapse;
            font-size: 15px;
        }

        th {
            text-align: left;
            color: #6b7280;
            font-weight: 600;
            padding: 14px 16px;
            background-color: #f9fafb;
        }

        td {
            padding: 16px;
            color: #111827;
            border-top: 1px solid #f1f5f9;
        }

        tr:hover td {
            background-color: #f9fafb;
        }

        .empty-cell {
            color: #9ca3af;
        }

        .company-name {
            font-weight: 600;
            color: #111827;
        }

        .price-cell {
            font-weight: 600;
            color: #111827;
        }

        .variation-positive {
            font-weight: 600;
            color: #047857;
        }

        .variation-negative {
            font-weight: 600;
            color: #b91c1c;
        }

        .consensus-buy {
            display: inline-block;
            font-weight: 700;
            color: white;
            background-color: #047857;
            border-radius: 999px;
            padding: 6px 12px;
        }

        .consensus-reinforce {
            display: inline-block;
            font-weight: 700;
            color: #14532d;
            background-color: #bbf7d0;
            border-radius: 999px;
            padding: 6px 12px;
        }

        .consensus-hold {
            display: inline-block;
            font-weight: 700;
            color: #713f12;
            background-color: #fde68a;
            border-radius: 999px;
            padding: 6px 12px;
        }

        .consensus-reduce {
            display: inline-block;
            font-weight: 700;
            color: #7c2d12;
            background-color: #fdba74;
            border-radius: 999px;
            padding: 6px 12px;
        }

        .consensus-sell {
            display: inline-block;
            font-weight: 700;
            color: white;
            background-color: #dc2626;
            border-radius: 999px;
            padding: 6px 12px;
        }

        div.stButton > button {
            border-radius: 999px;
            border: 1px solid #e5e7eb;
            background-color: white;
            color: #111827;
            font-weight: 600;
            padding: 0.5rem 1rem;
        }

        div.stButton > button:hover {
            border-color: #111827;
            color: #111827;
        }
    </style>
    """,
    unsafe_allow_html=True
)

col_titre, col_bouton = st.columns([3, 1])

with col_titre:
    st.markdown('<div class="page-title">Suivi boursier</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="page-subtitle">Tableau de suivi des valeurs sélectionnées.</div>',
        unsafe_allow_html=True
    )

with col_bouton:
    st.write("")
    st.write("")
    bouton_actualiser = st.button("Actualiser les cours", use_container_width=True)

if bouton_actualiser:
    st.rerun()

# On construit les lignes du tableau à part, sans indentation ni saut de
# ligne parasite. Avant, ces lignes étaient générées directement à
# l'intérieur du bloc HTML avec des espaces d'indentation : Streamlit
# (via son moteur Markdown) interprétait ça comme un bloc de code brut
# au lieu de l'afficher comme du HTML, d'où le texte brut affiché à
# l'écran au lieu du tableau.
lignes_tableau = ""
for d in donnees.values():
    lignes_tableau += (
        "<tr>"
        f'<td class="company-name">{d["nom"]}</td>'
        f'<td class="price-cell">{d["cours"]}</td>'
        f'<td class="{classe_variation(d["variation_ytd"])}">{d["variation_ytd"]}</td>'
        f"<td>{d['consensus_html']}</td>"
        "</tr>"
    )

tableau_html = (
    '<div class="table-card"><table><thead><tr>'
    "<th>Entreprise</th><th>Cours</th><th>Variation YTD</th><th>Consensus</th>"
    f"</tr></thead><tbody>{lignes_tableau}</tbody></table></div>"
)

st.markdown(tableau_html, unsafe_allow_html=True)
