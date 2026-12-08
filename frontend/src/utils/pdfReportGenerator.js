import { jsPDF } from 'jspdf';
import { RESULT_TRANSLATIONS } from '../i18n/resultTranslations';

function sanitizePdfText(val) {
  if (val === null || val === undefined) return '';
  // jsPDF core Helvetica handles ASCII cleanly; fallback nicely for Telugu / Unicode script
  return String(val).replace(/[^\x20-\x7E\n]/g, ' ').replace(/\s+/g, ' ').trim();
}

export function generateFoodSafePdfReport(scan, nutritionState = null, lang = 'en') {
  const t = RESULT_TRANSLATIONS[lang] || RESULT_TRANSLATIONS.en;
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 14;
  let y = 16;

  const ensureSpace = (needed = 16) => {
    if (y + needed > pageHeight - 14) {
      doc.addPage();
      y = 16;
    }
  };

  const addHeading = (title) => {
    ensureSpace(14);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(11);
    doc.setTextColor(30, 64, 175);
    doc.text(sanitizePdfText(title), margin, y);
    y += 2;
    doc.setDrawColor(203, 213, 225);
    doc.line(margin, y, pageWidth - margin, y);
    y += 5;
  };

  const addLine = (label, value) => {
    ensureSpace(8);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(9.2);
    doc.setTextColor(51, 65, 85);
    const lbl = sanitizePdfText(`${label}: `);
    doc.text(lbl, margin, y);
    const lw = doc.getTextWidth(lbl);
    doc.setFont('helvetica', 'normal');
    doc.setTextColor(15, 23, 42);
    const wrapped = doc.splitTextToSize(sanitizePdfText(value), Math.max(40, pageWidth - margin * 2 - lw));
    doc.text(wrapped, margin + lw, y);
    y += wrapped.length * 4.5 + 1.5;
  };

  const addParagraph = (text) => {
    ensureSpace(10);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(9);
    doc.setTextColor(30, 41, 59);
    const lines = doc.splitTextToSize(sanitizePdfText(text), pageWidth - margin * 2);
    doc.text(lines, margin, y);
    y += lines.length * 4.3 + 2;
  };

  // Header Banner
  doc.setFillColor(15, 23, 42);
  doc.rect(0, 0, pageWidth, 26, 'F');
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(15);
  doc.setTextColor(255, 255, 255);
  doc.text('FoodSafe AI — Food, Rice, Regional Biryani & Nutrition Report', margin, 12);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8.5);
  doc.setTextColor(148, 163, 184);
  doc.text(`Scan ID: ${scan._id || 'N/A'} | Generated: ${new Date().toLocaleString()} | Report Language Base: ${lang.toUpperCase()}`, margin, 20);
  y = 33;

  // Embedded Dish Photo if inline JPEG/PNG data URL
  if (typeof scan.image === 'string' && /^data:image\/(jpeg|jpg|png);base64,/i.test(scan.image)) {
    try {
      const fmt = scan.image.includes('png') ? 'PNG' : 'JPEG';
      doc.addImage(scan.image, fmt, margin, y, 48, 36);
      y += 40;
    } catch {
      // ignore image embed issues cleanly
    }
  }

  // 1 & 2. Dish & Biryani Variant Identification
  addHeading('1. Dish & Biryani Variant Identification');
  addLine('Identified Food', scan.detectedFood || 'Unknown Dish');
  if (scan.biryaniVariant?.display_name || scan.biryaniVariant?.variant) {
    addLine(
      'Biryani Variant',
      `${scan.biryaniVariant.display_name || scan.biryaniVariant.variant} (${Math.round((scan.biryaniVariant.confidence || 0) * 100)}% confidence)`
    );
  }
  addLine('Category', scan.category || 'N/A');
  addLine('Overall Confidence', scan.confidence != null ? `${Math.round(scan.confidence * 100)}%` : 'N/A');

  // Regional Biryani Style
  if (scan.regionalBiryani) {
    addHeading('2. Regional Biryani Style Analysis');
    const reg = scan.regionalBiryani;
    addLine('Predicted Style', `${reg.style_name || reg.regional_style || 'Uncertain'} (${Math.round((reg.confidence || 0) * 100)}%)`);
    if (reg.region) addLine('Culinary Tradition Region', reg.region);
    if (reg.preferred_rice) addLine('Traditional Rice Variety', reg.preferred_rice);
    if (reg.cooking_style) addLine('Cooking Method', reg.cooking_style);
    if (Array.isArray(reg.supporting_visual_evidence) && reg.supporting_visual_evidence.length > 0) {
      addLine('Supporting Visual Evidence', reg.supporting_visual_evidence.join('; '));
    }
    if (Array.isArray(reg.alternatives) && reg.alternatives.length > 0) {
      addLine('Alternative Candidates', reg.alternatives.map((a) => `${a.style} (${Math.round((a.confidence || 0) * 100)}%)`).join(', '));
    }
    addParagraph(t.regionalOriginDisclaimer);
  }

  // 3 & 4. Rice Variety & Watershed Grain Measurements
  const rice = scan.riceAnalysis?.rice || scan.riceAnalysis;
  if (rice && (rice.type || rice.visual_characteristics)) {
    addHeading('3. Cooked Rice Variety & Grain Morphometry');
    addLine('Estimated Rice Variety', `${rice.display_name || rice.type || 'Unknown'} (${Math.round((rice.confidence || 0) * 100)}%)`);
    if (rice.grain_description) addLine('Grain Morphological Description', rice.grain_description);
    const vc = rice.visual_characteristics || {};
    if (vc.grain_length_px != null) addLine('Median Length / Width (px)', `${vc.grain_length_px} px x ${vc.grain_width_px} px (L/W Ratio: ${vc.aspect_ratio || 'N/A'})`);
    if (vc.grain_length_mm != null) addLine('Calibrated Length / Width (mm)', `${vc.grain_length_mm} mm x ${vc.grain_width_mm} mm`);
    if (vc.grain_separation) addLine('Grain Separation / Clumping', `${vc.grain_separation} separation (Clumping: ${vc.clumping_level || 'N/A'}, ${vc.apparent_stickiness || ''})`);
    if (rice.quality?.broken_grains != null) addLine('Broken Grains (Isolated Raw)', `${rice.quality.broken_grains}%`);
    if (vc.calibration_note) addParagraph(vc.calibration_note);
  }

  // 5. Biryani Suitability
  const suit = rice?.biryani_suitability || scan.biryaniSuitability;
  if (suit) {
    addHeading('4. Biryani Rice Suitability');
    addLine('Suitability Tier', suit.category || suit.rating || 'Insufficient information');
    if (suit.simple_explanation || suit.reason) addParagraph(suit.simple_explanation || suit.reason);
    if (suit.observed_vs_documented_note) addParagraph(suit.observed_vs_documented_note);
  }

  // 6 & 7 & 8. Nutrition & Pros/Cons
  const nut = nutritionState || scan.nutritionEstimate;
  if (nut && nut.per_serving) {
    addHeading(`5. Estimated Calories & Nutrition (${nut.serving_weight_g || 250}g Serving)`);
    addLine('Calories / 100g', `${nut.per_100g?.calories_kcal ?? 'N/A'} kcal`);
    addLine('Estimated Serving Calories', `${nut.per_serving.calories_kcal} kcal (Range: ${nut.estimated_calorie_range_kcal?.min ?? ''} - ${nut.estimated_calorie_range_kcal?.max ?? ''} kcal)`);
    addLine('Macronutrients', `Carbs ${nut.per_serving.carbohydrates_g}g | Protein ${nut.per_serving.protein_g}g | Fat ${nut.per_serving.fat_g}g (Sat. Fat ${nut.per_serving.saturated_fat_g}g) | Fiber ${nut.per_serving.dietary_fiber_g}g | Sodium ${nut.per_serving.sodium_mg}mg`);
    if (nut.assumptions) addLine('Recipe Assumptions', nut.assumptions);
    if (nut.data_sources) addLine('Sources', nut.data_sources.join(' + '));
    const pc = nut.advantages_disadvantages;
    if (pc) {
      if (pc.advantages?.length) addLine('Nutritional Advantages', pc.advantages.join(' '));
      if (pc.disadvantages?.length) addLine('Watchpoints / Disadvantages', pc.disadvantages.join(' '));
      if (pc.portion_suggestions?.length) addLine('Balanced Portion Guidance', pc.portion_suggestions.join(' '));
    }
  }

  // 9. Chicken Appearance Analysis
  if (scan.chickenAppearance && scan.chickenAppearance.chicken_detected) {
    const ch = scan.chickenAppearance;
    addHeading('6. Chicken Surface Appearance Analysis');
    addLine('Visual Summary', ch.summary);
    if (ch.browning_distribution_pct) {
      const b = ch.browning_distribution_pct;
      addLine('Browning Distribution', `Light ${b.light_surface_pct}% | Golden-Brown ${b.golden_brown_pct}% | Dark Brown ${b.dark_brown_pct}% | Very Dark/Charred ${b.very_dark_charred_pct}%`);
    }
    addLine('Texture & Coating', `${ch.surface_texture || ''} | ${ch.visible_coating || ''} | ${ch.apparent_oiliness || ''}`);
    addParagraph(ch.thermometer_safety_message || RESULT_TRANSLATIONS.en.chickenTempWarning);
  }

  // Limitations
  addHeading('7. Scientific Limitations');
  addParagraph(
    scan.limitations ||
      'Optical RGB photography cannot detect bacteria (such as Salmonella or Bacillus cereus), chemical toxins, exact weight, or internal meat temperature. Verify chicken internal temperature (74C) using a food thermometer.'
  );

  doc.save(`FoodSafeAI_Report_${String(scan._id || 'scan').slice(-6)}.pdf`);
}
