import { jsPDF } from 'jspdf';

function sanitizePdfText(val) {
  if (val === null || val === undefined) return '';
  return String(val).replace(/[^\x20-\x7E\n]/g, ' ').replace(/\s+/g, ' ').trim();
}

export function generateFoodSafePdfReport(scan, _nutritionState = null, lang = 'en') {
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
    doc.setTextColor(234, 88, 12);
    doc.text(sanitizePdfText(title), margin, y);
    y += 2;
    doc.setDrawColor(254, 215, 170);
    doc.line(margin, y, pageWidth - margin, y);
    y += 5;
  };

  const addLine = (label, value) => {
    ensureSpace(8);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(9.5);
    doc.setTextColor(55, 65, 81);
    const lbl = sanitizePdfText(`${label}: `);
    doc.text(lbl, margin, y);
    const lw = doc.getTextWidth(lbl);
    doc.setFont('helvetica', 'normal');
    doc.setTextColor(17, 24, 39);
    const wrapped = doc.splitTextToSize(sanitizePdfText(value), Math.max(40, pageWidth - margin * 2 - lw));
    doc.text(wrapped, margin + lw, y);
    y += wrapped.length * 4.5 + 1.5;
  };

  const addParagraph = (text) => {
    ensureSpace(10);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(9);
    doc.setTextColor(75, 85, 99);
    const lines = doc.splitTextToSize(sanitizePdfText(text), pageWidth - margin * 2);
    doc.text(lines, margin, y);
    y += lines.length * 4.3 + 2;
  };

  // Orange-and-white header banner
  doc.setFillColor(234, 88, 12);
  doc.rect(0, 0, pageWidth, 24, 'F');
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(14);
  doc.setTextColor(255, 255, 255);
  doc.text('FoodSafe AI - Analysis Summary Report', margin, 11);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8.5);
  doc.setTextColor(255, 247, 237);
  doc.text(`Scan ID: ${scan._id || 'N/A'} | Generated: ${new Date().toLocaleString()} | Lang: ${lang.toUpperCase()}`, margin, 18);
  y = 32;

  if (typeof scan.image === 'string' && /^data:image\/(jpeg|jpg|png);base64,/i.test(scan.image)) {
    try {
      const fmt = scan.image.includes('png') ? 'PNG' : 'JPEG';
      doc.addImage(scan.image, fmt, margin, y, 44, 34);
      y += 38;
    } catch {
      // ignore image embed failure
    }
  }

  addHeading('1. Core Dish & Quality Summary');
  const dishName = scan.biryaniVariant?.display_name || scan.detectedFood || 'Unknown Dish';
  addLine('Food Name', dishName);

  const hasAiVisual = typeof scan.qualityScore === 'number';
  const tasteStar = scan.customerAssessment?.tasteRating;
  const overallStar = scan.customerAssessment?.overallQualityRating;
  const hasAnyStar = typeof tasteStar === 'number' || typeof overallStar === 'number';

  if (hasAiVisual && hasAnyStar && typeof scan.finalQualityScore === 'number') {
    addLine('Quality Score', `${scan.finalQualityScore}/100 (70% AI Visual ${scan.qualityScore}/100 + 30% User Feedback ${scan.userFeedbackScore}/100)`);
  } else if (hasAiVisual && !hasAnyStar) {
    addLine('Quality Score', `Visual assessment only (${scan.qualityScore}/100)`);
  } else {
    addLine('Quality Score', 'Validated AI visual quality score unavailable');
  }

  if (typeof tasteStar === 'number') addLine('How was the taste?', `${tasteStar} / 5 stars`);
  if (typeof overallStar === 'number') addLine('Overall food quality rating', `${overallStar} / 5 stars`);

  const rice = scan.riceAnalysis?.rice || null;
  if (scan.riceAnalysisEligible || rice) {
    const riceLabel = (!rice || !rice.type || rice.type === 'unknown') ? 'Unknown' : (rice.compact_rice_type || rice.display_name || rice.type);
    addLine('Rice Type', riceLabel);
  }

  const cal100 = scan.nutritionEstimate?.per_100g?.calories_kcal;
  if (typeof cal100 === 'number') {
    addLine('Estimated Calories per 100 g', `~${Math.round(cal100)} kcal / 100 g`);
  }

  if (scan.is_biryani || scan.regionalBiryani?.available) {
    const reg = scan.regionalBiryani;
    const styleLabel = (reg && reg.is_confident && reg.style_name) ? reg.style_name : 'Unknown';
    addLine('Likely Biryani Style', styleLabel);
  }

  const vc = scan.riceChickenVisualCheck;
  if (vc) {
    addHeading('2. Rice and chicken visual check');
    if (vc.rice?.visible) {
      addLine('Rice', `${vc.rice.status} - ${vc.rice.observation || ''}`);
    }
    if (vc.chicken?.visible) {
      addLine('Chicken', `${vc.chicken.status} - ${vc.chicken.observation || ''}`);
    }
    addParagraph(vc.note || 'A photo cannot verify hygiene or detect bacteria.');
  }

  addHeading('3. Scientific Note & Limitations');
  addParagraph(
    scan.limitations ||
      'A photo cannot verify hygiene or detect bacteria. Verify internal chicken temperature reaches 74C using a food thermometer.'
  );

  doc.save(`FoodSafeAI_Report_${String(scan._id || 'scan').slice(-6)}.pdf`);
}
