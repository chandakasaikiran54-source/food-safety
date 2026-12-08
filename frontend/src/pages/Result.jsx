import React, { useEffect, useState, useCallback } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  FiAlertTriangle,
  FiCheckCircle,
  FiInfo,
  FiCamera,
  FiCpu,
  FiDownload,
  FiGlobe,
  FiAward,
  FiShield,
  FiThermometer,
} from 'react-icons/fi';
import api, { resolveAssetUrl } from '../utils/api';
import ExpandableSection from '../components/ExpandableSection';
import NutritionInteractiveCard from '../components/NutritionInteractiveCard';
import {
  RESULT_TRANSLATIONS,
  DISH_TE_MAP,
  SUITABILITY_TE_MAP,
} from '../i18n/resultTranslations';
import { generateFoodSafePdfReport } from '../utils/pdfReportGenerator';

const Result = () => {
  const { id } = useParams();
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [lang, setLang] = useState('en');
  const [activeOverlay, setActiveOverlay] = useState('original');
  const [expandOverride, setExpandOverride] = useState(null);
  const [liveNutrition, setLiveNutrition] = useState(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  // Customer Rating State
  const [quality, setQuality] = useState('');
  const [taste, setTaste] = useState('');
  const [comment, setComment] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const t = RESULT_TRANSLATIONS[lang] || RESULT_TRANSLATIONS.en;

  useEffect(() => {
    const fetchResult = async () => {
      try {
        const res = await api.get(`/scans/${id}`);
        const d = res.data.data;
        setResult(d);
        if (d.nutritionEstimate) setLiveNutrition(d.nutritionEstimate);
        if (d.customerAssessment?.quality) {
          setQuality(d.customerAssessment.quality);
          setTaste(d.customerAssessment.taste);
          setComment(d.customerAssessment.comment);
        }
      } catch (_err) {
        setError('Result not found or error loading result.');
      }
      setLoading(false);
    };
    fetchResult();
  }, [id]);

  const handleNutritionChange = useCallback((updated) => {
    setLiveNutrition(updated);
  }, []);

  const handleSubmitAssessment = async () => {
    if (!quality || !taste) {
      alert('Please select both Quality and Taste');
      return;
    }
    setIsSubmitting(true);
    try {
      const res = await api.post(`/scans/${id}/customer-assessment`, { quality, taste, comment });
      setResult(res.data.data);
    } catch (err) {
      alert(err.response?.data?.message || 'Error submitting assessment');
    }
    setIsSubmitting(false);
  };

  const handleDownloadPdf = () => {
    if (!result) return;
    setDownloadingPdf(true);
    try {
      generateFoodSafePdfReport(result, liveNutrition, lang);
    } finally {
      setDownloadingPdf(false);
    }
  };

  const getStatusBadgeStyle = (status) => {
    switch (status) {
      case 'DISH_CLASSIFIED':
        return { background: 'rgba(56, 189, 248, 0.15)', color: '#38bdf8', border: '1px solid #38bdf8' };
      case 'POTENTIAL_VISUAL_CONCERN':
        return { background: 'rgba(245, 158, 11, 0.2)', color: '#f59e0b', border: '1px solid #f59e0b' };
      case 'LOW_IMAGE_QUALITY':
      case 'UNCERTAIN':
        return { background: 'rgba(245, 158, 11, 0.18)', color: '#fbbf24', border: '1px solid #f59e0b' };
      case 'NOT_FOOD':
      default:
        return { background: 'rgba(239, 68, 68, 0.2)', color: '#ef4444', border: '1px solid #ef4444' };
    }
  };

  if (loading) return <div style={{ textAlign: 'center', marginTop: '50px' }}>Loading analysis result...</div>;
  if (error) return <div className="text-error text-center mt-4">{error}</div>;
  if (!result) return null;

  // Case 1: STAGE-1 REJECTION VIEW (NOT_FOOD / UNCERTAIN / LOW_IMAGE_QUALITY)
  if (
    result.isFood === false ||
    ['NOT_FOOD', 'UNCERTAIN', 'LOW_IMAGE_QUALITY'].includes(result.visualAssessmentStatus)
  ) {
    const rejStatus = result.visualAssessmentStatus || result.status || 'NOT_FOOD';
    const isUncertainOrBlurry = rejStatus === 'UNCERTAIN' || rejStatus === 'LOW_IMAGE_QUALITY';
    const isBlurry = result.reasonCode === 'BLURRY_IMAGE' || result.stage1?.isBlurry;
    const accentColor = isUncertainOrBlurry ? '#f59e0b' : 'var(--error-color)';
    const bgTint = isUncertainOrBlurry ? 'rgba(245, 158, 11, 0.08)' : 'rgba(239, 68, 68, 0.08)';
    const badgeTint = isUncertainOrBlurry ? 'rgba(245, 158, 11, 0.16)' : 'rgba(239, 68, 68, 0.15)';
    const titleText = lang === 'te'
      ? (isUncertainOrBlurry ? t.unclearTitle : t.noFoodTitle)
      : (isBlurry ? 'Image Too Blurry / Unclear' : isUncertainOrBlurry ? 'Unable to Identify Food Clearly' : 'No Food Detected');
    const displayMessage =
      result.message ||
      (isUncertainOrBlurry
        ? 'Unable to identify food clearly. Please retake the photo.'
        : 'No food detected. Please upload a clear food image.');

    return (
      <div className="animate-fade-in" style={{ padding: '40px 5%', maxWidth: '750px', margin: '0 auto' }}>
        <div
          data-testid="stage1-rejection-card"
          className="glass-card text-center"
          style={{ border: `2px solid ${accentColor}`, background: bgTint, padding: '36px' }}
        >
          <div style={{ display: 'inline-flex', padding: '16px', background: badgeTint, borderRadius: '50%', marginBottom: '20px' }}>
            {isUncertainOrBlurry ? <FiInfo size={48} color="#f59e0b" /> : <FiAlertTriangle size={48} color="var(--error-color)" />}
          </div>
          <h2 style={{ color: accentColor, marginBottom: '12px', fontSize: '1.8rem' }}>{titleText}</h2>
          <p data-testid="stage1-rejection-message" style={{ fontSize: '1.15rem', color: '#f1f5f9', fontWeight: '500', marginBottom: '16px' }}>
            {displayMessage}
          </p>
          <p style={{ fontSize: '0.95rem', color: '#94a3b8', lineHeight: '1.6', maxWidth: '580px', margin: '0 auto 24px auto' }}>
            {isUncertainOrBlurry
              ? 'Stage 1 food detection could not confirm a clear food dish from this photo. Further food classification, regional style, rice morphometry, nutrition, chicken appearance, and customer assessment were stopped.'
              : 'Stage 1 food detection found a non-food subject (such as people, laptops, vehicles, animals, buildings, or empty tableware). Food classification, regional style, rice analysis, nutrition estimation, chicken appearance, and customer assessment are hidden for rejected uploads.'}
          </p>
          {resolveAssetUrl(result.image) && (
            <div style={{ maxWidth: '320px', margin: '0 auto 28px auto', borderRadius: '10px', overflow: 'hidden', border: '1px solid rgba(255,255,255,0.1)' }}>
              <img
                src={resolveAssetUrl(result.image)}
                alt="Uploaded Scan"
                style={{ width: '100%', height: '220px', objectFit: 'cover' }}
                onError={(e) => { e.currentTarget.style.display = 'none'; }}
              />
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'center', gap: '16px', flexWrap: 'wrap' }}>
            <Link to="/scan" className="btn btn-primary" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', padding: '12px 24px' }}>
              <FiCamera /> Upload a Food Photo
            </Link>
            <Link to="/history" className="btn btn-secondary">View History</Link>
            <Link to="/dashboard" className="btn btn-secondary" style={{ border: 'none', textDecoration: 'underline' }}>Dashboard</Link>
          </div>
        </div>
      </div>
    );
  }

  // Case 2: ADVANCED 12-SECTION VALID FOOD ASSESSMENT DASHBOARD
  const status = result.visualAssessmentStatus || 'DISH_CLASSIFIED';
  const variant = result.biryaniVariant;
  const regional = result.regionalBiryani;
  const riceRoot = result.riceAnalysis;
  const rice = riceRoot?.rice || null;
  const metrics = rice?.visual_characteristics || null;
  const suitability = result.biryaniSuitability || rice?.biryani_suitability || null;
  const nutrition = result.nutritionEstimate || null;
  const prosCons = result.advantagesDisadvantages || nutrition?.advantages_disadvantages || null;
  const chicken = result.chickenAppearance || null;

  const dishDisplay = variant?.display_name || result.detectedFood || 'Food Item';
  const dishTranslated = lang === 'te' ? (DISH_TE_MAP[dishDisplay] || dishDisplay) : dishDisplay;
  const riceOverlayUrl = rice?.overlay_data_url || null;
  const chickenOverlayUrl = chicken?.chicken_detected ? chicken.overlay_data_url : null;
  const displayedImgSrc =
    activeOverlay === 'rice' && riceOverlayUrl
      ? riceOverlayUrl
      : activeOverlay === 'chicken' && chickenOverlayUrl
        ? chickenOverlayUrl
        : resolveAssetUrl(result.image);

  return (
    <div className="animate-fade-in" style={{ padding: '28px 5% 60px', maxWidth: '1160px', margin: '0 auto' }}>
      {/* Top Toolbar: Page Title, Language Switch (EN/TE), Expand All, PDF Export */}
      <div className="glass-card" style={{ marginBottom: '22px', padding: '18px 24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '14px' }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.45rem', color: '#f8fafc' }}>{t.pageTitle}</h2>
          <span style={{ fontSize: '0.84rem', color: '#94a3b8' }}>
            {new Date(result.createdAt).toLocaleString()} · Status: <strong style={{ color: '#38bdf8' }}>{status}</strong>
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <div style={{ display: 'inline-flex', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--glass-border)' }}>
            <button
              type="button"
              data-testid="lang-en-btn"
              onClick={() => setLang('en')}
              style={{
                padding: '7px 12px',
                border: 'none',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '0.84rem',
                background: lang === 'en' ? 'var(--primary-color)' : 'rgba(255,255,255,0.05)',
                color: '#fff',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '5px',
              }}
            >
              <FiGlobe size={14} /> EN
            </button>
            <button
              type="button"
              data-testid="lang-te-btn"
              onClick={() => setLang('te')}
              style={{
                padding: '7px 12px',
                border: 'none',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '0.84rem',
                background: lang === 'te' ? 'var(--primary-color)' : 'rgba(255,255,255,0.05)',
                color: '#fff',
              }}
            >
              తెలుగు
            </button>
          </div>

          <button
            type="button"
            className="btn btn-secondary"
            style={{ padding: '7px 12px', fontSize: '0.84rem' }}
            onClick={() => setExpandOverride((prev) => (prev === false ? true : false))}
          >
            {expandOverride === false ? 'Expand All' : 'Collapse All'}
          </button>

          <button
            type="button"
            data-testid="download-pdf-btn"
            className="btn btn-primary"
            style={{ padding: '8px 16px', fontSize: '0.88rem', display: 'inline-flex', alignItems: 'center', gap: '7px' }}
            onClick={handleDownloadPdf}
            disabled={downloadingPdf}
          >
            <FiDownload /> {downloadingPdf ? t.generatingPdf : t.downloadPdf}
          </button>
        </div>
      </div>

      {/* Warning Banner ONLY when real irregularity is present */}
      {status === 'POTENTIAL_VISUAL_CONCERN' && (
        <div style={{ marginBottom: '22px', padding: '16px 20px', background: 'rgba(245, 158, 11, 0.12)', borderLeft: '6px solid #f59e0b', borderRadius: '0 10px 10px 0', display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
          <FiAlertTriangle size={28} color="#f59e0b" style={{ flexShrink: 0 }} />
          <div>
            <h3 style={{ color: '#f59e0b', margin: '0 0 4px 0' }}>Potential Visual Irregularity Observed</h3>
            <p style={{ margin: 0, color: '#f8fafc', fontSize: '0.94rem' }}>
              {result.reason || 'Noticeable dark or uneven surface region observed. Physical inspection is advised.'}
            </p>
          </div>
        </div>
      )}

      {/* Main Responsive Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '22px', alignItems: 'start' }}>

        {/* Column A */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>

          {/* 1. Uploaded Image & Segmentation Overlays */}
          {displayedImgSrc && (
            <ExpandableSection title={t.uploadedImageSection} accentColor="#38bdf8" forceOpen={expandOverride} testId="section-uploaded-image">
              <div style={{ borderRadius: '10px', overflow: 'hidden', border: '1px solid var(--glass-border)', marginBottom: '12px', background: '#020617' }}>
                <img
                  src={displayedImgSrc}
                  alt="Analyzed Food Scan"
                  style={{ width: '100%', maxHeight: '340px', objectFit: 'contain', display: 'block', margin: '0 auto' }}
                  onError={(e) => { e.currentTarget.style.display = 'none'; }}
                />
              </div>
              {(riceOverlayUrl || chickenOverlayUrl) && (
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    data-testid="overlay-btn-original"
                    className={`btn ${activeOverlay === 'original' ? 'btn-primary' : 'btn-secondary'}`}
                    style={{ padding: '6px 12px', fontSize: '0.82rem' }}
                    onClick={() => setActiveOverlay('original')}
                  >
                    {t.viewOriginal}
                  </button>
                  {riceOverlayUrl && (
                    <button
                      type="button"
                      data-testid="overlay-btn-rice"
                      className={`btn ${activeOverlay === 'rice' ? 'btn-primary' : 'btn-secondary'}`}
                      style={{ padding: '6px 12px', fontSize: '0.82rem' }}
                      onClick={() => setActiveOverlay('rice')}
                    >
                      {t.viewRiceOverlay}
                    </button>
                  )}
                  {chickenOverlayUrl && (
                    <button
                      type="button"
                      data-testid="overlay-btn-chicken"
                      className={`btn ${activeOverlay === 'chicken' ? 'btn-primary' : 'btn-secondary'}`}
                      style={{ padding: '6px 12px', fontSize: '0.82rem' }}
                      onClick={() => setActiveOverlay('chicken')}
                    >
                      {t.viewChickenOverlay}
                    </button>
                  )}
                </div>
              )}
            </ExpandableSection>
          )}

          {/* 2. Identified Food & Biryani Variant */}
          <ExpandableSection
            title={t.identifiedFoodSection}
            accentColor="#38bdf8"
            forceOpen={expandOverride}
            testId="section-identified-food"
            badge={<span style={{ fontSize: '0.78rem', padding: '3px 9px', borderRadius: '999px', ...getStatusBadgeStyle(status) }}>{status}</span>}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '12px', flexWrap: 'wrap' }}>
              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', textTransform: 'uppercase', display: 'block' }}>{t.variantLabel}</span>
                <strong style={{ fontSize: '1.35rem', color: '#f8fafc' }}>{dishTranslated}</strong>
                {variant?.available && result.detectedFood && result.detectedFood !== dishDisplay && (
                  <span style={{ display: 'block', fontSize: '0.82rem', color: '#94a3b8' }}>
                    {t.stage2BinaryLabel}: {result.detectedFood} ({Math.round((result.confidence || 0) * 100)}%)
                  </span>
                )}
              </div>
              <div style={{ textAlign: 'right' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', textTransform: 'uppercase', display: 'block' }}>{t.confidence}</span>
                <strong style={{ fontSize: '1.35rem', color: '#38bdf8' }}>
                  {variant?.confidence != null
                    ? `${Math.round(variant.confidence * 100)}%`
                    : (result.confidence != null ? `${Math.round(result.confidence * 100)}%` : 'N/A')}
                </strong>
              </div>
            </div>

            {result.stage1?.foodProbability !== undefined && (
              <div style={{ padding: '10px 12px', borderRadius: '8px', background: 'rgba(16, 185, 129, 0.08)', border: '1px solid rgba(16, 185, 129, 0.25)', marginBottom: '10px', fontSize: '0.84rem', color: '#6ee7b7' }}>
                <FiCheckCircle style={{ verticalAlign: 'middle', marginRight: '6px' }} />
                {t.stage1Label}: {(result.stage1.foodProbability * 100).toFixed(1)}% ({result.stage1.foodCategory})
              </div>
            )}

            {Array.isArray(variant?.candidates) && variant.candidates.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '10px' }}>
                {variant.candidates.slice(0, 3).map((c) => (
                  <div key={c.key || c.variant} style={{ fontSize: '0.8rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', color: '#cbd5e1', marginBottom: '2px' }}>
                      <span>{c.variant}</span>
                      <span>{(c.confidence * 100).toFixed(1)}%</span>
                    </div>
                    <div style={{ height: '6px', background: 'rgba(255,255,255,0.08)', borderRadius: '999px', overflow: 'hidden' }}>
                      <div style={{ width: `${Math.min(100, c.confidence * 100)}%`, height: '100%', background: '#38bdf8' }} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </ExpandableSection>

          {/* Regional Biryani Analysis Card (shown strictly when available) */}
          {regional && regional.available && (
            <ExpandableSection
              title={t.regionalBiryaniSection}
              icon={<FiAward />}
              accentColor="#f59e0b"
              forceOpen={expandOverride}
              testId="section-regional-biryani"
              badge={<span style={{ fontSize: '0.78rem', padding: '3px 9px', borderRadius: '999px', background: 'rgba(245,158,11,0.18)', color: '#fbbf24' }}>{Math.round((regional.confidence || 0) * 100)}%</span>}
            >
              {!regional.is_confident ? (
                <div style={{ padding: '12px', borderRadius: '8px', background: 'rgba(245, 158, 11, 0.1)', border: '1px solid rgba(245, 158, 11, 0.3)', marginBottom: '12px' }}>
                  <strong style={{ color: '#fbbf24', display: 'block', marginBottom: '4px' }}>
                    {lang === 'te' ? t.regionalUncertainMsg : (regional.message || t.regionalUncertainMsg)}
                  </strong>
                  <span style={{ fontSize: '0.82rem', color: '#cbd5e1' }}>
                    Classification: Other / Unknown Biryani (below {(regional.threshold * 100).toFixed(0)}% threshold)
                  </span>
                </div>
              ) : (
                <div style={{ marginBottom: '12px' }}>
                  <strong style={{ fontSize: '1.25rem', color: '#fbbf24', display: 'block' }}>
                    {lang === 'te' && regional.te_name ? `${regional.te_name} (${regional.style_name})` : regional.style_name}
                  </strong>
                  {regional.region && <span style={{ fontSize: '0.84rem', color: '#94a3b8' }}>Region: {regional.region}</span>}
                </div>
              )}

              {regional.preferred_rice && (
                <p style={{ fontSize: '0.85rem', color: '#cbd5e1', margin: '0 0 6px 0' }}>
                  <strong>Traditional Rice:</strong> {regional.preferred_rice}
                </p>
              )}
              {regional.cooking_style && (
                <p style={{ fontSize: '0.85rem', color: '#cbd5e1', margin: '0 0 8px 0' }}>
                  <strong>Preparation Tradition:</strong> {regional.cooking_style}
                </p>
              )}
              {(lang === 'te' ? regional.visual_signature_te || regional.visual_signature : regional.visual_signature) && (
                <p style={{ fontSize: '0.83rem', color: '#94a3b8', margin: '0 0 10px 0' }}>
                  {lang === 'te' ? regional.visual_signature_te || regional.visual_signature : regional.visual_signature}
                </p>
              )}

              {Array.isArray(regional.supporting_visual_evidence) && regional.supporting_visual_evidence.length > 0 && (
                <div style={{ marginBottom: '10px' }}>
                  <span style={{ fontSize: '0.76rem', color: '#94a3b8', textTransform: 'uppercase', display: 'block', marginBottom: '4px' }}>
                    Detected Supporting Visual Cues
                  </span>
                  <ul style={{ paddingLeft: '18px', margin: 0, fontSize: '0.82rem', color: '#e2e8f0', lineHeight: 1.5 }}>
                    {regional.supporting_visual_evidence.map((ev, i) => <li key={i}>{ev}</li>)}
                  </ul>
                </div>
              )}

              {Array.isArray(regional.alternatives) && regional.alternatives.length > 0 && (
                <div style={{ marginBottom: '10px' }}>
                  <span style={{ fontSize: '0.76rem', color: '#94a3b8', textTransform: 'uppercase', display: 'block', marginBottom: '4px' }}>
                    Top Candidate Matches
                  </span>
                  {regional.alternatives.slice(0, 3).map((alt) => (
                    <div key={alt.key || alt.style} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', color: '#cbd5e1' }}>
                      <span>{alt.style}</span>
                      <span>{(alt.confidence * 100).toFixed(1)}%</span>
                    </div>
                  ))}
                </div>
              )}

              <p style={{ margin: 0, fontSize: '0.75rem', color: '#94a3b8', fontStyle: 'italic' }}>
                {t.regionalOriginDisclaimer}
              </p>
            </ExpandableSection>
          )}

          {/* 3. Rice Variety Identification (Hidden if unavailable) */}
          {rice && (
            <ExpandableSection title={t.riceVarietySection} accentColor="#10b981" forceOpen={expandOverride} testId="section-rice-variety">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', marginBottom: '10px' }}>
                <div>
                  <strong style={{ fontSize: '1.18rem', color: '#34d399', display: 'block' }}>
                    {rice.display_name || rice.type?.replace(/_/g, ' ')}
                  </strong>
                  {rice.grain_description && (
                    <span style={{ fontSize: '0.84rem', color: '#cbd5e1', display: 'block' }}>{rice.grain_description}</span>
                  )}
                  {rice.scientific_label && (
                    <span style={{ fontSize: '0.78rem', fontStyle: 'italic', color: '#94a3b8' }}>{rice.scientific_label}</span>
                  )}
                </div>
                <strong style={{ fontSize: '1.15rem', color: '#10b981' }}>{Math.round((rice.confidence || 0) * 100)}%</strong>
              </div>
              {rice.variety_notice && (
                <p style={{ fontSize: '0.83rem', color: '#e2e8f0', lineHeight: 1.5, margin: 0, padding: '10px', borderRadius: '8px', background: 'rgba(255,255,255,0.03)' }}>
                  {rice.variety_notice}
                </p>
              )}
            </ExpandableSection>
          )}

          {/* 4. Rice Grain Measurements (Hidden if unavailable) */}
          {metrics && (
            <ExpandableSection title={t.riceMeasurementsSection} accentColor="#60a5fa" forceOpen={expandOverride} testId="section-rice-measurements">
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: '0.85rem', marginBottom: '12px' }}>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Grain Shape & Elongation</span>
                  <strong>{metrics.grain_shape || 'N/A'}</strong>
                </div>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Median Length × Width</span>
                  <strong>
                    {metrics.grain_length_px != null ? `${metrics.grain_length_px} × ${metrics.grain_width_px} px` : 'Clustered'}
                  </strong>
                  {metrics.physical_scale_calibrated && metrics.grain_length_mm != null && (
                    <span style={{ display: 'block', fontSize: '0.76rem', color: '#38bdf8' }}>
                      {metrics.grain_length_mm} × {metrics.grain_width_mm} mm
                    </span>
                  )}
                </div>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Aspect Ratio (L/W)</span>
                  <strong>{metrics.aspect_ratio != null ? `${metrics.aspect_ratio} : 1 (p75 ${metrics.p75_aspect_ratio ?? '-'})` : 'Clustered'}</strong>
                </div>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Separation & Clumping</span>
                  <strong style={{ textTransform: 'capitalize' }}>
                    {metrics.grain_separation || 'N/A'} ({metrics.clumping_level || '-'} clumping)
                  </strong>
                </div>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Size Uniformity</span>
                  <strong style={{ textTransform: 'capitalize' }}>{metrics.uniformity || 'N/A'}</strong>
                </div>
                <div style={{ padding: '8px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: '6px' }}>
                  <span style={{ color: '#94a3b8', display: 'block', fontSize: '0.74rem' }}>Visible Broken Grains</span>
                  <strong>{rice.quality?.broken_grains != null ? `${rice.quality.broken_grains}%` : 'Occluded in cooked dish'}</strong>
                </div>
              </div>

              {metrics.colour_distribution && (
                <div style={{ fontSize: '0.8rem', color: '#cbd5e1', marginBottom: '8px' }}>
                  <strong>Colour Distribution:</strong> White/Ivory {metrics.colour_distribution.white_ivory_pct}% · Saffron/Gold {metrics.colour_distribution.saffron_gold_pct}% · Masala Amber {metrics.colour_distribution.masala_amber_pct}% · Green Herb {metrics.colour_distribution.herb_green_pct}%
                </div>
              )}
              {metrics.visible_texture?.label && (
                <div style={{ fontSize: '0.8rem', color: '#cbd5e1', marginBottom: '6px' }}>
                  <strong>Visible Texture:</strong> {metrics.visible_texture.label}
                </div>
              )}
              <p style={{ margin: 0, fontSize: '0.75rem', color: '#94a3b8', fontStyle: 'italic' }}>{t.pixelScaleNote}</p>
            </ExpandableSection>
          )}

          {/* 5. Biryani Suitability (Hidden if unavailable) */}
          {suitability && (
            <ExpandableSection title={t.biryaniSuitabilitySection} accentColor="#a78bfa" forceOpen={expandOverride} testId="section-biryani-suitability">
              <div style={{ marginBottom: '10px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                <strong style={{ fontSize: '1.15rem', color: '#c4b5fd' }}>
                  {lang === 'te' ? (SUITABILITY_TE_MAP[suitability.category] || suitability.category || suitability.rating) : (suitability.category || suitability.rating)}
                </strong>
                {suitability.regional_context && (
                  <span style={{ fontSize: '0.78rem', color: '#94a3b8' }}>Context: {suitability.regional_context}</span>
                )}
              </div>
              <p style={{ fontSize: '0.88rem', color: '#e2e8f0', lineHeight: 1.5, margin: '0 0 8px 0' }}>
                {suitability.simple_explanation || suitability.reason}
              </p>
              {suitability.why_preferred && (
                <p style={{ fontSize: '0.82rem', color: '#cbd5e1', margin: '0 0 8px 0' }}>
                  <strong>Why Preferred:</strong> {suitability.why_preferred}
                </p>
              )}
              {Array.isArray(suitability.compatible_styles) && suitability.compatible_styles.length > 0 && (
                <p style={{ fontSize: '0.82rem', color: '#93c5fd', margin: '0 0 8px 0' }}>
                  <strong>Compatible Styles:</strong> {suitability.compatible_styles.join(', ')}
                </p>
              )}
              {suitability.observed_vs_documented_note && (
                <p style={{ fontSize: '0.75rem', color: '#94a3b8', margin: 0, fontStyle: 'italic' }}>
                  {suitability.observed_vs_documented_note}
                </p>
              )}
            </ExpandableSection>
          )}

        </div>

        {/* Column B */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>

          {/* 7 & 8. Estimated Calories, Serving Calculator & Nutrition Breakdown */}
          {nutrition && (
            <ExpandableSection title={`${t.caloriesSection} & ${t.nutritionSection}`} accentColor="#fbbf24" forceOpen={expandOverride} testId="section-nutrition-calculator">
              <NutritionInteractiveCard
                baseEstimate={nutrition}
                t={t}
                onNutritionChange={handleNutritionChange}
              />
              {Array.isArray(nutrition.key_micronutrients) && nutrition.key_micronutrients.length > 0 && (
                <div style={{ marginTop: '12px', paddingTop: '10px', borderTop: '1px solid var(--glass-border)', fontSize: '0.82rem', color: '#cbd5e1' }}>
                  <strong>Documented Micronutrients:</strong> {nutrition.key_micronutrients.join(', ')}
                </div>
              )}
            </ExpandableSection>
          )}

          {/* 6. Advantages and Disadvantages (Hidden if unavailable) */}
          {prosCons && ((prosCons.advantages?.length > 0) || (prosCons.disadvantages?.length > 0)) && (
            <ExpandableSection title={t.prosConsSection} accentColor="#34d399" forceOpen={expandOverride} testId="section-pros-cons">
              {prosCons.advantages?.length > 0 && (
                <div style={{ marginBottom: '12px' }}>
                  <strong style={{ color: '#34d399', fontSize: '0.88rem', display: 'block', marginBottom: '4px' }}>{t.advantagesTitle}</strong>
                  <ul style={{ paddingLeft: '18px', margin: 0, fontSize: '0.84rem', color: '#e2e8f0', lineHeight: 1.5 }}>
                    {prosCons.advantages.map((a, idx) => <li key={idx} style={{ marginBottom: '4px' }}>{a}</li>)}
                  </ul>
                </div>
              )}
              {prosCons.disadvantages?.length > 0 && (
                <div>
                  <strong style={{ color: '#fbbf24', fontSize: '0.88rem', display: 'block', marginBottom: '4px' }}>{t.disadvantagesTitle}</strong>
                  <ul style={{ paddingLeft: '18px', margin: 0, fontSize: '0.84rem', color: '#e2e8f0', lineHeight: 1.5 }}>
                    {prosCons.disadvantages.map((d, idx) => <li key={idx} style={{ marginBottom: '4px' }}>{d}</li>)}
                  </ul>
                </div>
              )}
            </ExpandableSection>
          )}

          {/* 9. Chicken Surface Appearance (Strictly hidden unless chicken is detected) */}
          {chicken && chicken.chicken_detected && (
            <ExpandableSection
              title={t.chickenSection}
              icon={<FiThermometer />}
              accentColor="#fb923c"
              forceOpen={expandOverride}
              testId="section-chicken-appearance"
              badge={<span style={{ fontSize: '0.78rem', padding: '3px 9px', borderRadius: '999px', background: 'rgba(251,146,60,0.18)', color: '#fdba74' }}>{Math.round((chicken.confidence || 0) * 100)}%</span>}
            >
              <p style={{ fontSize: '0.96rem', fontWeight: 600, color: '#fed7aa', margin: '0 0 12px 0' }}>
                {chicken.summary}
              </p>

              {chicken.browning_distribution_pct && (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', fontSize: '0.82rem', marginBottom: '12px' }}>
                  <div>Light Surface: <strong>{chicken.browning_distribution_pct.light_surface_pct}%</strong></div>
                  <div>Golden-Brown: <strong style={{ color: '#fbbf24' }}>{chicken.browning_distribution_pct.golden_brown_pct}%</strong></div>
                  <div>Dark Brown: <strong style={{ color: '#fb923c' }}>{chicken.browning_distribution_pct.dark_brown_pct}%</strong></div>
                  <div>Very Dark / Charred: <strong style={{ color: '#f87171' }}>{chicken.browning_distribution_pct.very_dark_charred_pct}%</strong></div>
                </div>
              )}

              <div style={{ fontSize: '0.83rem', color: '#cbd5e1', display: 'flex', flexDirection: 'column', gap: '4px', marginBottom: '12px' }}>
                <span><strong>Texture:</strong> {chicken.surface_texture}</span>
                <span><strong>Coating:</strong> {chicken.visible_coating}</span>
                <span><strong>Apparent Oiliness:</strong> {chicken.apparent_oiliness}</span>
                {chicken.marinade_or_lighting_caveat && <span style={{ color: '#94a3b8' }}>{chicken.marinade_or_lighting_caveat}</span>}
              </div>

              <div data-testid="chicken-thermometer-warning" style={{ padding: '10px 12px', borderRadius: '8px', background: 'rgba(239, 68, 68, 0.12)', border: '1px solid rgba(239, 68, 68, 0.35)', fontSize: '0.82rem', color: '#fecaca', lineHeight: 1.5 }}>
                <strong>74°C Thermometer Safety Check:</strong> {lang === 'te' ? t.chickenTempWarning : (chicken.thermometer_safety_message || t.chickenTempWarning)}
              </div>
            </ExpandableSection>
          )}

          {/* 10. Visual Observations & AI Model Diagnostics */}
          <ExpandableSection title={t.visualObsSection} icon={<FiCpu />} accentColor="#818cf8" forceOpen={expandOverride} testId="section-visual-observations">
            {result.positiveIndicators?.length > 0 && (
              <ul style={{ paddingLeft: '18px', margin: '0 0 12px 0', fontSize: '0.85rem', color: '#e2e8f0', lineHeight: 1.55 }}>
                {result.positiveIndicators.map((ind, idx) => <li key={idx} style={{ marginBottom: '4px' }}>{ind}</li>)}
              </ul>
            )}
            <div style={{ padding: '10px 12px', borderRadius: '8px', background: 'rgba(255,255,255,0.03)', fontSize: '0.8rem', color: '#cbd5e1' }}>
              <div><strong>Checkpoint:</strong> {result.modelInfo?.checkpoint || 'biryani_classifier.tflite'}</div>
              <div><strong>Architecture:</strong> {result.modelInfo?.architecture || result.modelVersion || 'MobileNetV2 LiteRT'}</div>
              {result.analysisStages?.length > 0 && (
                <div style={{ marginTop: '4px', color: '#94a3b8' }}>
                  Executed Stages: {result.analysisStages.join(' → ')}
                </div>
              )}
            </div>
          </ExpandableSection>

          {/* 11. Recommendations */}
          {result.howToEat?.length > 0 && (
            <ExpandableSection title={t.recommendationsSection} accentColor="#10b981" forceOpen={expandOverride} testId="section-recommendations">
              <ul style={{ paddingLeft: '18px', margin: 0, fontSize: '0.86rem', color: '#e2e8f0', lineHeight: 1.55 }}>
                {result.howToEat.map((tip, idx) => <li key={idx} style={{ marginBottom: '6px' }}>{tip}</li>)}
              </ul>
            </ExpandableSection>
          )}

          {/* 12. Scientific Limitations */}
          <ExpandableSection title={t.limitationsSection} icon={<FiShield />} accentColor="#8b5cf6" forceOpen={expandOverride} testId="section-limitations">
            <p style={{ margin: 0, fontSize: '0.85rem', color: '#cbd5e1', lineHeight: 1.6 }}>
              {result.limitations || 'RGB photography cannot detect bacterial pathogens (e.g. Bacillus cereus, Salmonella), toxins, physical serving weight, hidden oil, or internal meat temperature.'}
            </p>
            {lang === 'te' && (
              <p style={{ marginTop: '8px', marginBottom: 0, fontSize: '0.82rem', color: '#94a3b8', lineHeight: 1.6 }}>
                {t.chickenTempWarning} {t.nutritionEstimateDisclaimer}
              </p>
            )}
          </ExpandableSection>

          {/* Preserved Customer Assessment Card */}
          <ExpandableSection title={t.customerAssessmentSection} accentColor="#38bdf8" forceOpen={expandOverride} testId="section-customer-assessment">
            {!result.customerAssessment?.quality ? (
              <>
                <div style={{ marginBottom: '12px' }}>
                  <label style={{ display: 'block', marginBottom: '6px', color: '#cbd5e1', fontSize: '0.88rem' }}>Overall Experience / Quality:</label>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {['Excellent', 'Good', 'Average', 'Poor', 'Very Poor'].map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        className={`btn ${quality === opt ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => setQuality(opt)}
                        style={{ padding: '6px 12px', fontSize: '0.85rem' }}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
                <div style={{ marginBottom: '12px' }}>
                  <label style={{ display: 'block', marginBottom: '6px', color: '#cbd5e1', fontSize: '0.88rem' }}>Taste (If eaten):</label>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {['Excellent', 'Good', 'Average', 'Poor', 'Very Poor'].map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        className={`btn ${taste === opt ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => setTaste(opt)}
                        style={{ padding: '6px 12px', fontSize: '0.85rem' }}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
                <textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Optional customer feedback..."
                  className="input-field"
                  style={{ minHeight: '72px', marginBottom: '10px' }}
                />
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ width: '100%' }}
                  onClick={handleSubmitAssessment}
                  disabled={isSubmitting}
                >
                  {isSubmitting ? 'Submitting...' : 'Submit Assessment'}
                </button>
              </>
            ) : (
              <div style={{ display: 'grid', gap: '8px', fontSize: '0.88rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px' }}>
                  <span>Experience Quality:</span><strong>{result.customerAssessment.quality}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px' }}>
                  <span>Taste:</span><strong>{result.customerAssessment.taste}</strong>
                </div>
                {result.customerAssessment.comment && (
                  <div style={{ padding: '10px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px', fontStyle: 'italic' }}>
                    "{result.customerAssessment.comment}"
                  </div>
                )}
              </div>
            )}
          </ExpandableSection>

        </div>
      </div>

      {/* Footer Actions */}
      <div style={{ display: 'flex', justifyContent: 'center', gap: '16px', marginTop: '32px', flexWrap: 'wrap' }}>
        <Link to="/scan" className="btn btn-primary">{t.scanAnother}</Link>
        <Link to="/history" className="btn btn-secondary">{t.viewHistory}</Link>
        <Link to="/dashboard" className="btn btn-secondary" style={{ border: 'none', textDecoration: 'underline' }}>{t.backDashboard}</Link>
      </div>
    </div>
  );
};

export default Result;
