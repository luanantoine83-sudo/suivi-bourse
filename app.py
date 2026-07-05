import re
from html import unescape
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import streamlit as st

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


def telecharger_page_boursorama(url):
    requete = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0"
        }
    )

    with urlopen(requete, timeout=10) as response:
        html_page = response.read().decode("utf-8", errors="ignore")

    return html_page


def recuperer_cours_boursorama(url):
    try:
        html_page = telecharger_page_boursorama(url)
        texte_page = nettoyer_page_html(html_page)

        recherche = re.search(
            r"Cours\s+.*?([0-9]{1,4},[0-9]{2,3})\s*(?:\(c\))?\s*EUR",
            texte_page,
            re.IGNORECASE
        )

        if recherche:
            return recherche.group(1) + " €"

        return "N/D"

    except (HTTPError, URLError, TimeoutError):
        return "N/D"

    except Exception:
        return "N/D"


def recuperer_variation_ytd_boursorama(url):
    try:
        html_page = telecharger_page_boursorama(url)
        texte_page = nettoyer_page_html(html_page)

        recherche = re.search(
            r"1\s*er\s*Janvier\s*([+-]?[0-9]{1,3},[0-9]{1,2}\s*%)",
            texte_page,
            re.IGNORECASE
        )

        if recherche:
            return recherche.group(1).replace(" ", "")

        return "N/D"

    except (HTTPError, URLError, TimeoutError):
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


def recuperer_consensus_boursorama(url):
    try:
        html_page = telecharger_page_boursorama(url)
        texte_page = nettoyer_page_html(html_page)

        section_consensus = extraire_section_consensus(texte_page)
        note = extraire_note_consensus(section_consensus)

        if not note:
            return consensus_non_disponible()

        return construire_consensus_depuis_note(note)

    except (HTTPError, URLError, TimeoutError):
        return consensus_non_disponible()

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


cours_axa = recuperer_cours_boursorama(URL_AXA)
cours_fdj = recuperer_cours_boursorama(URL_FDJ)
cours_sanofi = recuperer_cours_boursorama(URL_SANOFI)
cours_air_liquide = recuperer_cours_boursorama(URL_AIR_LIQUIDE)
cours_total_energies = recuperer_cours_boursorama(URL_TOTAL_ENERGIES)
cours_vinci = recuperer_cours_boursorama(URL_VINCI)
cours_lvmh = recuperer_cours_boursorama(URL_LVMH)
cours_schneider_electrics = recuperer_cours_boursorama(URL_SCHNEIDER_ELECTRICS)

variation_ytd_axa = recuperer_variation_ytd_boursorama(URL_AXA)
variation_ytd_fdj = recuperer_variation_ytd_boursorama(URL_FDJ)
variation_ytd_sanofi = recuperer_variation_ytd_boursorama(URL_SANOFI)
variation_ytd_air_liquide = recuperer_variation_ytd_boursorama(URL_AIR_LIQUIDE)
variation_ytd_total_energies = recuperer_variation_ytd_boursorama(URL_TOTAL_ENERGIES)
variation_ytd_vinci = recuperer_variation_ytd_boursorama(URL_VINCI)
variation_ytd_lvmh = recuperer_variation_ytd_boursorama(URL_LVMH)
variation_ytd_schneider_electrics = recuperer_variation_ytd_boursorama(URL_SCHNEIDER_ELECTRICS)

consensus_axa = recuperer_consensus_boursorama(URL_AXA)
consensus_fdj = recuperer_consensus_boursorama(URL_FDJ)
consensus_sanofi = recuperer_consensus_boursorama(URL_SANOFI)
consensus_air_liquide = recuperer_consensus_boursorama(URL_AIR_LIQUIDE)
consensus_total_energies = recuperer_consensus_boursorama(URL_TOTAL_ENERGIES)
consensus_vinci = recuperer_consensus_boursorama(URL_VINCI)
consensus_lvmh = recuperer_consensus_boursorama(URL_LVMH)
consensus_schneider_electrics = recuperer_consensus_boursorama(URL_SCHNEIDER_ELECTRICS)

consensus_axa_html = afficher_consensus(consensus_axa)
consensus_fdj_html = afficher_consensus(consensus_fdj)
consensus_sanofi_html = afficher_consensus(consensus_sanofi)
consensus_air_liquide_html = afficher_consensus(consensus_air_liquide)
consensus_total_energies_html = afficher_consensus(consensus_total_energies)
consensus_vinci_html = afficher_consensus(consensus_vinci)
consensus_lvmh_html = afficher_consensus(consensus_lvmh)
consensus_schneider_electrics_html = afficher_consensus(consensus_schneider_electrics)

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

st.markdown(
    f"""
    <div class="table-card">
        <table>
            <thead>
                <tr>
                    <th>Entreprise</th>
                    <th>Cours</th>
                    <th>Variation YTD</th>
                    <th>Consensus</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td class="company-name">AXA</td>
                    <td class="price-cell">{cours_axa}</td>
                    <td class="{classe_variation(variation_ytd_axa)}">{variation_ytd_axa}</td>
                    <td>{consensus_axa_html}</td>
                </tr>
                <tr>
                    <td class="company-name">FDJ</td>
                    <td class="price-cell">{cours_fdj}</td>
                    <td class="{classe_variation(variation_ytd_fdj)}">{variation_ytd_fdj}</td>
                    <td>{consensus_fdj_html}</td>
                </tr>
                <tr>
                    <td class="company-name">Sanofi</td>
                    <td class="price-cell">{cours_sanofi}</td>
                    <td class="{classe_variation(variation_ytd_sanofi)}">{variation_ytd_sanofi}</td>
                    <td>{consensus_sanofi_html}</td>
                </tr>
                <tr>
                    <td class="company-name">Air Liquide</td>
                    <td class="price-cell">{cours_air_liquide}</td>
                    <td class="{classe_variation(variation_ytd_air_liquide)}">{variation_ytd_air_liquide}</td>
                    <td>{consensus_air_liquide_html}</td>
                </tr>
                <tr>
                    <td class="company-name">Total Energies</td>
                    <td class="price-cell">{cours_total_energies}</td>
                    <td class="{classe_variation(variation_ytd_total_energies)}">{variation_ytd_total_energies}</td>
                    <td>{consensus_total_energies_html}</td>
                </tr>
                <tr>
                    <td class="company-name">Vinci</td>
                    <td class="price-cell">{cours_vinci}</td>
                    <td class="{classe_variation(variation_ytd_vinci)}">{variation_ytd_vinci}</td>
                    <td>{consensus_vinci_html}</td>
                </tr>
                <tr>
                    <td class="company-name">LVMH</td>
                    <td class="price-cell">{cours_lvmh}</td>
                    <td class="{classe_variation(variation_ytd_lvmh)}">{variation_ytd_lvmh}</td>
                    <td>{consensus_lvmh_html}</td>
                </tr>
                <tr>
                    <td class="company-name">Schneider Electrics</td>
                    <td class="price-cell">{cours_schneider_electrics}</td>
                    <td class="{classe_variation(variation_ytd_schneider_electrics)}">{variation_ytd_schneider_electrics}</td>
                    <td>{consensus_schneider_electrics_html}</td>
                </tr>
            </tbody>
        </table>
    </div>
    """,
    unsafe_allow_html=True
)
