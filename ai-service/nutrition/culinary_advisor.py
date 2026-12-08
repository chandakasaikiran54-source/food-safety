"""Regional Biryani Knowledge Base & Scientific Culinary Suitability Advisor.

Separates observed visual computer-vision evidence from documented regional culinary
traditions, evaluates all five suitability tiers cleanly, and avoids claiming that
aroma or taste can be measured directly from RGB photographs.
"""

from __future__ import annotations

from typing import Any

# Complete 12-style IIIT-H + target Biryani knowledge base (with Telugu display names)
REGIONAL_BIRYANI_KNOWLEDGE: dict[str, dict[str, Any]] = {
    "hyderabadi": {
        "style_name": "Hyderabadi Dum Biryani",
        "te_name": "హైదరాబాదీ దమ్ బిర్యానీ",
        "region": "Telangana (Hyderabad / Nizami tradition)",
        "preferred_rice": "Aged Extra-Long Slender Basmati",
        "preferred_rice_keys": ("basmati", "other_long_grain"),
        "cooking_style": "Kachchi Dum (raw marinated meat sealed below 70% parboiled rice) or Pakki Dum",
        "visual_signature": "Tri-toned white, saffron-gold, and deep amber rice layers with crisp caramelized birista onions and mint garnish.",
        "visual_signature_te": "తెలుపు, కుంకుమపువ్వు పసుపు మరియు నారింజ రంగు పొరలు, వేయించిన ఉల్లిపాయలు మరియు పుదీనా ఆకులు.",
        "traditional_accompaniments": "Mirchi ka Salan, Cucumber/Boondi Raita",
        "typical_kcal_per_100g": "155–185 kcal/100g (depends on ghee and meat ratio)",
    },
    "kolkata": {
        "style_name": "Kolkata Biryani",
        "te_name": "కోల్‌కతా బిర్యానీ",
        "region": "West Bengal (Awadhi-influenced Nawab legacy)",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati", "other_long_grain"),
        "cooking_style": "Subtle fragrant dum infused with kewra, rose water, meetha atar, golden spiced potato halves, and boiled egg",
        "visual_signature": "Pale cream and golden saffron long grains paired noticeably with halved golden potatoes and often a boiled egg.",
        "visual_signature_te": "లేత బంగారు మరియు తెలుపు బాస్మతి గింజలతో పాటు పసుపు రంగు ఉడికించిన బంగాళాదుంపలు మరియు ఉడికించిన గుడ్డు.",
        "traditional_accompaniments": "Aloo, Boiled Egg, Burhani / Salad",
        "typical_kcal_per_100g": "150–180 kcal/100g",
    },
    "awadhi": {
        "style_name": "Lucknowi / Awadhi Biryani",
        "te_name": "లక్నోవి / అవధి బిర్యానీ",
        "region": "Uttar Pradesh (Lucknow / Awadh royal kitchens)",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati", "other_long_grain"),
        "cooking_style": "Pakki Dum cooked gently in strained seasoned yakhni broth without heavy surface masala paste",
        "visual_signature": "Delicate ivory and subtle saffron-tipped grains with minimal thick masala coating and glossy light separation.",
        "visual_signature_te": "తక్కువ మసాలా పూతతో విడివిడిగా కనిపించే లేత తెలుపు మరియు కుంకుమపువ్వు రంగు బాస్మతి గింజలు.",
        "traditional_accompaniments": "Galouti Kabab, Boondi Raita",
        "typical_kcal_per_100g": "148–178 kcal/100g",
    },
    "ambur": {
        "style_name": "Ambur Biryani",
        "te_name": "ఆంబూరు బిర్యానీ",
        "region": "Tamil Nadu (Arcot / Vellore corridor)",
        "preferred_rice": "Seeraga Samba (Jeerakasala short-grain aromatic rice)",
        "preferred_rice_keys": ("seeraga_samba", "sona_masoori", "ponni"),
        "cooking_style": "Slow firewood-style dum balancing dried red chili paste, curd, and tomato tang with plump Seeraga Samba grains",
        "visual_signature": "Warm terracotta / reddish-orange tinted short grains coated evenly in soft spiced masala.",
        "visual_signature_te": "ఎర్ర మిర్చి పేస్ట్ మరియు పెరుగుతో ఎరుపు-నారింజ రంగులో ఉండే చిన్న పొట్టి జీలకర్ర సాంబ గింజలు.",
        "traditional_accompaniments": "Ennai Kathirikai (brinjal gravy), Onion Raita",
        "typical_kcal_per_100g": "152–180 kcal/100g",
    },
    "dindigul": {
        "style_name": "Dindigul Biryani",
        "te_name": "దిండిగల్ బిర్యానీ",
        "region": "Tamil Nadu (Dindigul / Thalappakatti tradition)",
        "preferred_rice": "Seeraga Samba (short aromatic grain)",
        "preferred_rice_keys": ("seeraga_samba",),
        "cooking_style": "Pepper-forward and curd-lemon tangy masala slow-cooked directly with small Seeraga Samba rice",
        "visual_signature": "Rich dark amber-brown petite grains studded with coarsely crushed black pepper and small meat cuts.",
        "visual_signature_te": "నల్ల మిరియాల ఘాటుతో ముదురు గోధుమ-నారింజ రంగులో ఉండే చిన్న సీరగ సాంబ గింజలు.",
        "traditional_accompaniments": "Dalcha, Onion Pachadi",
        "typical_kcal_per_100g": "155–185 kcal/100g",
    },
    "thalassery": {
        "style_name": "Thalassery Biryani",
        "te_name": "తలస్సేరి బిర్యానీ",
        "region": "Kerala (North Malabar / Kannur)",
        "preferred_rice": "Jeerakasala / Kaima (tiny short aromatic grain)",
        "preferred_rice_keys": ("seeraga_samba",),
        "cooking_style": "Fragrant ghee-sautéed Kaima rice layered separately over tender Malabar spiced chicken/mutton, cashews & raisins",
        "visual_signature": "Petite ivory/golden Kaima rice distinctly separated from rich brown caramelized masala base with cashews, raisins, and birista.",
        "visual_signature_te": "చిన్న కైమా / జీరకసాల బియ్యం, జీడిపప్పు, కిస్మిస్ మరియు వేయించిన ఉల్లిపాయలతో అలంకరించబడిన పొరలు.",
        "traditional_accompaniments": "Date Pickle, Coconut Chammanthi, Beetroot Pachadi",
        "typical_kcal_per_100g": "165–195 kcal/100g (higher if cashew/ghee heavy)",
    },
    "malabar": {
        "style_name": "Malabar Biryani",
        "te_name": "మలబార్ బిర్యానీ",
        "region": "Kerala (Kozhikode / Coastal Malabar)",
        "preferred_rice": "Jeerakasala / Khyma (short grain) or Basmati",
        "preferred_rice_keys": ("seeraga_samba", "basmati"),
        "cooking_style": "Ghee-cooked spice rice layered with green-chili ginger-garlic coastal masala and dry-fruit garnish",
        "visual_signature": "Glossy warm yellow-and-white grains flecked with roasted cashews, raisins, and aromatic Malabar spice pockets.",
        "visual_signature_te": "నెయ్యి మెరుపుతో కూడిన పసుపు-తెలుపు గింజలు, జీడిపప్పు మరియు కిస్మిస్ అలంకరణ.",
        "traditional_accompaniments": "Date Pickle, Pappadam, Onion-Curd Salad",
        "typical_kcal_per_100g": "162–192 kcal/100g",
    },
    "donne": {
        "style_name": "Donne Biryani",
        "te_name": "దొన్నె బిర్యానీ",
        "region": "Karnataka (Bengaluru / Military Hotel style)",
        "preferred_rice": "Seeraga Samba or Sona Masoori medium/short grain",
        "preferred_rice_keys": ("seeraga_samba", "sona_masoori"),
        "cooking_style": "Simmered in freshly ground mint, coriander, and green chili herb paste; traditionally served in dried leaf cups (donne)",
        "visual_signature": "Distinctive herb-green hue across tightly infused short/medium grains without white-and-saffron layering.",
        "visual_signature_te": "పుదీనా, కొత్తిమీర మరియు పచ్చిమిర్చి పేస్ట్ వల్ల స్పష్టమైన ఆకుపచ్చ రంగులో కనిపించే బియ్యం.",
        "traditional_accompaniments": "Sherva gravy, Onion Raita",
        "typical_kcal_per_100g": "155–182 kcal/100g",
    },
    "bombay": {
        "style_name": "Bombay Biryani",
        "te_name": "బాంబే బిర్యానీ",
        "region": "Maharashtra (Mumbai)",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati", "other_long_grain"),
        "cooking_style": "Sweet-spicy tomato-based masala with fried potato wedges, dried plums (aloo bukhara), and kewra fragrance",
        "visual_signature": "Multi-hued Basmati grains accompanied by pan-browned potato chunks, birista, and tangy red-gold gravy patches.",
        "visual_signature_te": "వేయించిన బంగాళాదుంప ముక్కలు, బ్రౌన్ ఆనియన్ మరియు నారింజ-తెలుపు బాస్మతి గింజలు.",
        "traditional_accompaniments": "Kachumber, Raita",
        "typical_kcal_per_100g": "158–186 kcal/100g",
    },
    "sindhi": {
        "style_name": "Sindhi Biryani",
        "te_name": "సింధీ బిర్యానీ",
        "region": "Sindh / Western Subcontinent culinary tradition",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati", "other_long_grain"),
        "cooking_style": "Intensely spiced masala incorporating yogurt, potatoes, green chilies, dried plums (aloo bukhara), and mint leaves",
        "visual_signature": "Vibrant orange-red gravy contrast beneath fluffy white rice streaks, diced potatoes, and visible mint/green chilies.",
        "visual_signature_te": "ఘాటైన ఎరుపు-నారింజ మసాలా, బంగాళాదుంప ముక్కలు, పుదీనా మరియు పచ్చిమిర్చితో కూడిన బాస్మతి గింజలు.",
        "traditional_accompaniments": "Mint Raita, Kachumber",
        "typical_kcal_per_100g": "160–188 kcal/100g",
    },
    "kashmiri": {
        "style_name": "Kashmiri Biryani",
        "te_name": "కాశ్మీరీ బిర్యానీ",
        "region": "Jammu & Kashmir",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati",),
        "cooking_style": "Mild aromatic saffron, fennel, dry ginger, and asafoetida preparation enriched with fried nuts and dried fruits",
        "visual_signature": "Lustrous golden-saffron grains visibly garnished with almonds, cashews, and golden raisins.",
        "visual_signature_te": "కుంకుమపువ్వు బంగారు వర్ణంతో బాదం, జీడిపప్పు మరియు కిస్మిస్ అలంకరణ గల పొడవైన గింజలు.",
        "traditional_accompaniments": "Walnut Chutney, Muji Chetinn",
        "typical_kcal_per_100g": "165–195 kcal/100g",
    },
    "mughlai": {
        "style_name": "Mughlai Biryani",
        "te_name": "మొఘలాయి బిర్యానీ",
        "region": "Delhi / Northern India",
        "preferred_rice": "Aged Long-Grain Basmati",
        "preferred_rice_keys": ("basmati",),
        "cooking_style": "Rich royal dum simmered with yogurt, cream/almond paste, saffron milk, and whole warm spices",
        "visual_signature": "Soft ivory and creamy saffron-gold grains garnished with almond slivers, coriander, and rich spiced gravy coating.",
        "visual_signature_te": "క్రీమీ కుంకుమపువ్వు రంగు బాస్మతి గింజలు మరియు బాదం-మసాలా అలంకరణ.",
        "traditional_accompaniments": "Burani Raita, Korma Gravy",
        "typical_kcal_per_100g": "170–200 kcal/100g",
    },
}


def evaluate_biryani_suitability(
    morphology_metrics: dict[str, Any] | None,
    rice_variety: str = "unknown",
    regional_style: str | None = None,
    is_cooked_dish: bool = True,
) -> dict[str, Any]:
    """Assesses rice suitability for biryani using documented culinary properties & visual morphology."""
    rv = (rice_variety or "unknown").lower()
    rs_key = (regional_style or "").strip().lower()
    reg_profile = REGIONAL_BIRYANI_KNOWLEDGE.get(rs_key)

    m = morphology_metrics or {}
    ar = m.get("median_aspect_ratio")
    elong = m.get("elongation_label") or m.get("grain_shape")
    separation = m.get("grain_separation", "undetermined")
    broken = m.get("broken_grain_percentage")
    clumping = m.get("clumping_level", "undetermined")

    if not m and rv in ("unknown", "uncertain", ""):
        return {
            "category": "Insufficient information",
            "score_label": "Insufficient visual evidence",
            "simple_explanation": (
                "Visible grains are heavily occluded by masala, shadows, or image blur, so biryani rice suitability "
                "cannot be graded reliably from this photo alone."
            ),
            "why_preferred": "Biryani style determines ideal rice grain structure (long slender Basmati vs aromatic short-grain Seeraga Samba).",
            "advantages": [],
            "disadvantages": [],
            "alternatives": ["Aged Extra-Long Basmati (for Hyderabadi/Awadhi/Kolkata styles)", "Seeraga Samba / Jeerakasala (for Ambur/Dindigul/Thalassery styles)"],
            "compatible_styles": [],
            "observed_vs_documented_note": "No observable single-grain geometry exceeded confidence limits; no culinary performance claim fabricated.",
        }

    is_basmati = "basmati" in rv or "long" in str(elong).lower() or (isinstance(ar, (int, float)) and ar >= 3.0)
    is_short_aromatic = "seeraga" in rv or "jeera_samba" in rv
    is_medium = "sona" in rv or "ponni" in rv or "medium" in str(elong).lower() or (isinstance(ar, (int, float)) and 2.3 <= ar < 3.0)
    is_jeera = "jeera" in rv

    # Regional preference matching
    short_grain_styles = {"ambur", "dindigul", "donne", "thalassery", "malabar"}
    prefers_short = rs_key in short_grain_styles

    # Default classification
    category = "Moderately suitable"
    advantages: list[str] = []
    disadvantages: list[str] = []
    alternatives: list[str] = []
    compatible: list[str] = []

    if is_basmati:
        if clumping == "high" or (isinstance(broken, (int, float)) and broken > 20.0):
            category = "Moderately suitable" if not is_cooked_dish else "Suitable"
            explanation = (
                "Long slender Basmati-class grains were observed, though visible clustering or fragmented segments "
                "suggest slightly softened moisture or tight packing."
            )
        else:
            category = "Suitable" if prefers_short else "Highly suitable"
            explanation = (
                "Long slender rice grains with clean visual distinction align well with traditional layered dum biryanis."
                if not prefers_short
                else f"Long-grain Basmati is broadly suitable, though authentic {reg_profile['style_name']} traditionally uses aromatic short-grain Seeraga Samba / Jeerakasala."
            )
        why_preferred = "Documented culinary science notes aged Basmati elongates predominantly lengthwise (1.8–2.0x) with intermediate-high amylose (~20–24%), resisting sogginess under slow dum steaming."
        advantages = [
            "Lower sticky amylopectin leaching keeps grains visually separated in layered preparations.",
            "Holds structural shape during parboiling (~70%) and sealed dum finishing.",
        ]
        disadvantages = [
            "Freshly harvested un-aged Basmati can split or clump if boiled too long or overloaded with water.",
            "Lower absorption of Southern-style wet spice pastes compared with porous Seeraga Samba.",
        ]
        alternatives = ["Aged Sella / Parboiled Basmati (higher resilience for commercial bulk cooking)", "Sona Masoori (for lighter home-style biryani)"]
        compatible = ["Hyderabadi Dum Biryani", "Lucknowi / Awadhi Biryani", "Kolkata Biryani", "Bombay Biryani", "Sindhi Biryani", "Kashmiri Biryani", "Mughlai Biryani"]

    elif is_short_aromatic:
        if clumping == "high" and isinstance(broken, (int, float)) and broken > 20.0:
            category = "Moderately suitable"
        else:
            category = "Highly suitable" if prefers_short else "Suitable"
        explanation = (
            f"Short plump aromatic grains match traditional South Indian biryani styles such as {reg_profile['style_name'] if reg_profile else 'Ambur, Dindigul, Donne, or Thalassery'}."
        )
        why_preferred = "Culinary tradition across Tamil Nadu, Bengaluru, and North Malabar prizes Seeraga Samba / Jeerakasala because its porous starch matrix absorbs rich meat broth, mint masala, and whole spices."
        advantages = [
            "Exceptional spice and broth infusion per grain.",
            "Authentic regional mouthfeel for South Indian coastal and Arcot/Kongu biryanis.",
        ]
        disadvantages = [
            "Lacks the dramatic extra-long grain elongation expected in Hyderabadi or Lucknowi dum plating.",
            "Shorter water-tolerance window; can turn dense or clump if steamed beyond par-doneness.",
        ]
        alternatives = ["Kaima / Jeerakasala", "Aged Long-Grain Basmati (for Hyderabadi/Northern dum)"]
        compatible = ["Ambur Biryani", "Dindigul Biryani", "Donne Biryani", "Thalassery Biryani", "Malabar Biryani"]

    elif is_medium or is_jeera:
        category = "Moderately suitable"
        explanation = (
            "Medium-grain rice works cleanly for lighter home-style or quick one-pot biryanis, though it shows softer "
            "grain structure and less dramatic elongation than aged Basmati under deep dum steaming."
        )
        why_preferred = "Popular in everyday South Indian households (Sona Masoori / Ponni / Jeera preparations) for light texture and subtle neutral carrier balance."
        advantages = [
            "Lighter palate feel and faster cooking hydration.",
            "Easily accessible for daily one-pot pressure-cooked or homestyle preparations.",
        ]
        disadvantages = [
            "Prone to moderate grain adhesion/clumping under heavy gravy dum layers.",
            "Does not produce authentic restaurant-grade extra-long grain loft.",
        ]
        alternatives = ["Aged Extra-Long Basmati", "Seeraga Samba (for Tamil/Karnataka/Kerala styles)"]
        compatible = ["Donne Biryani (homestyle)", "Quick Homestyle Pressure-Cooker Biryani"]

    elif separation == "poor" or clumping == "high" or (isinstance(broken, (int, float)) and broken > 25.0):
        category = "Less suitable"
        explanation = (
            "Short bold grains with elevated clustering, surface stickiness, or high broken ratios tend to fuse together "
            "when simmered in spiced dum gravy."
        )
        why_preferred = "High-amylopectin short/bold rice works better for khichdi, curd rice, pongal, or creamy dishes than separated layered biryani."
        advantages = ["Cohesive soft texture well suited for comfort rice dishes requiring creamy viscosity."]
        disadvantages = [
            "High clumping tendency reduces layered grain separation.",
            "Broken or short kernels break down rapidly during layered dum steaming.",
        ]
        alternatives = ["Aged Basmati", "Seeraga Samba / Jeerakasala"]
        compatible = ["Curd Rice", "Pongal / Khichdi (better match than Dum Biryani)"]
    else:
        category = "Insufficient information"
        explanation = (
            "Exposed cooked rice regions could not conclusively separate varietal grain geometry due to spice coverage or dense layering."
        )
        why_preferred = "Clear single-grain separation is required to benchmark varietal suitability optically."
        alternatives = ["Aged Long-Grain Basmati", "Seeraga Samba (regional South Indian)"]

    return {
        "category": category,
        "regional_context": reg_profile["style_name"] if reg_profile else "General Biryani Standards",
        "simple_explanation": explanation,
        "why_preferred": why_preferred,
        "advantages": advantages,
        "disadvantages": disadvantages,
        "alternatives": alternatives,
        "compatible_styles": compatible,
        "observed_vs_documented_note": (
            f"Visual observation: elongation={elong or 'clustered'}, separation={separation}, clumping={clumping}. "
            "Varietal elongation multipliers, amylose percentages, and aroma/flavor profiles come from documented culinary literature "
            "— RGB photographs cannot directly measure volatile aroma compounds or taste."
        ),
    }
