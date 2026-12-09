import React, { useEffect, useState, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  FiAlertTriangle,
  FiInfo,
  FiCamera,
  FiDownload,
  FiGlobe,
  FiStar,
  FiCpu,
} from 'react-icons/fi';
import api, { resolveAssetUrl } from '../utils/api';
import ExpandableSection from '../components/ExpandableSection';
import { RESULT_TRANSLATIONS, DISH_TE_MAP } from '../i18n/resultTranslations';
import { generateFoodSafePdfReport } from '../utils/pdfReportGenerator';

const getVisualStatusBadge = (status) => {
  if (status === 'Visible concern') {
    return { bg: '#fff7ed', color: '#c2410c', border: '1px solid #fb923c' };
  }
  if (status === 'Unable to assess') {
    return { bg: '#fefce8', color: '#a16207', border: '1px solid #facc15' };
  }
  return { bg: '#f0fdf4', color: '#15803d', border: '1px solid #86efac' };
};

const StarRow = ({ label, value, onChange, testPrefix, disabled }) => {
  return (
    <div
      data-testid={testPrefix}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        padding: '12px 14px',
        borderRadius: '10px',
        background: '#fffaf5',
        border: '1px solid #fed7aa',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 600, fontSize: '0.94rem', color: '#1f2937' }}>{label}</span>
        <button
          type="button"
          data-testid={`skip-${testPrefix}-btn`}
          disabled={disabled || value === null}
          onClick={() => onChange(null)}
          style={{
            background: 'none',
            border: 'none',
            fontSize: '0.8rem',
            fontWeight: 600,
            color: value === null ? '#9ca3af' : '#ea580c',
            cursor: value === null ? 'default' : 'pointer',
            textDecoration: value !== null ? 'underline' : 'none',
          }}
        >
          {value === null ? 'Skipped' : 'Skip'}
        </button>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
        {[1, 2, 3, 4, 5].map((star) => {
          const active = typeof value === 'number' && star <= value;
          return (
            <button
              key={star}
              type="button"
              disabled={disabled}
              data-testid={`${testPrefix}-star-${star}`}
              aria-label={`${star} star${star > 1 ? 's' : ''}`}
              aria-pressed={active}
              onClick={() => onChange(value === star ? null : star)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                width: '38px',
                height: '36px',
                borderRadius: '8px',
                border: active ? '1.5px solid #ea580c' : '1px solid #d1d5db',
                background: active ? '#ea580c' : '#ffffff',
                color: active ? '#ffffff' : '#9ca3af',
                cursor: disabled ? 'wait' : 'pointer',
                fontSize: '1rem',
                transition: 'all 0.15s ease',
              }}
            >
              <FiStar style={{ fill: active ? '#ffffff' : 'none' }} />
            </button>
          );
        })}
        <span style={{ fontSize: '0.84rem', color: '#4b5563', marginLeft: '6px', fontWeight: 600 }}>
          {typeof value === 'number' ? `${value} / 5` : 'Not rated'}
        </span>
      </div>
    </div>
  );
};

const Result = () => {
  const { id } = useParams();
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [lang, setLang] = useState('en');
  const [activeOverlay, setActiveOverlay] = useState('original');
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  const [tasteRating, setTasteRating] = useState(null);
  const [overallRating, setOverallRating] = useState(null);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [feedbackError, setFeedbackError] = useState('');
  const [feedbackSavedNote, setFeedbackSavedNote] = useState('');
  const ratingsRef = useRef({ taste: null, overall: null });
  const inFlightSaveRef = useRef(false);
  const dirtySaveRef = useRef(false);

  const t = RESULT_TRANSLATIONS[lang] || RESULT_TRANSLATIONS.en;

  useEffect(() => {
    const fetchResult = async () => {
      try {
        const res = await api.get(`/scans/${id}`);
        const d = res.data.data;
        setResult(d);
        const tr = d.customerAssessment?.tasteRating ?? null;
        const or = d.customerAssessment?.overallQualityRating ?? null;
        ratingsRef.current = { taste: tr, overall: or };
        setTasteRating(tr);
        setOverallRating(or);
      } catch (_err) {
        setError('Result not found or error loading result.');
      }
      setLoading(false);
    };
    fetchResult();
  }, [id]);

  const flushFeedbackQueue = async () => {
    if (inFlightSaveRef.current) {
      dirtySaveRef.current = true;
      return;
    }
    inFlightSaveRef.current = true;
    setSavingFeedback(true);
    setFeedbackError('');
    setFeedbackSavedNote('');
    try {
      do {
        dirtySaveRef.current = false;
        const payload = {
          tasteRating: ratingsRef.current.taste,
          overallQualityRating: ratingsRef.current.overall,
        };
        const res = await api.patch(`/scans/${id}/customer-assessment`, payload);
        if (!dirtySaveRef.current && res.data?.success && res.data?.data) {
          setResult(res.data.data);
          const tr = res.data.data.customerAssessment?.tasteRating ?? null;
          const or = res.data.data.customerAssessment?.overallQualityRating ?? null;
          ratingsRef.current = { taste: tr, overall: or };
          setTasteRating(tr);
          setOverallRating(or);
          setFeedbackSavedNote('Saved to scan');
        }
      } while (dirtySaveRef.current);
    } catch (err) {
      setFeedbackError(err.response?.data?.message || 'Unable to save feedback.');
    } finally {
      inFlightSaveRef.current = false;
      setSavingFeedback(false);
    }
  };

  const handleTasteChange = (val) => {
    ratingsRef.current = { ...ratingsRef.current, taste: val };
    setTasteRating(val);
    flushFeedbackQueue();
  };

  const handleOverallChange = (val) => {
    ratingsRef.current = { ...ratingsRef.current, overall: val };
    setOverallRating(val);
    flushFeedbackQueue();
  };

  const handleDownloadPdf = () => {
    if (!result) return;
    setDownloadingPdf(true);
    try {
      generateFoodSafePdfReport(result, null, lang);
    } finally {
      setDownloadingPdf(false);
    }
  };

  if (loading) return <div style={{ textAlign: 'center', marginTop: '50px', color: '#4b5563' }}>Loading analysis result...</div>;
  if (error) return <div className="text-error text-center mt-4">{error}</div>;
  if (!result) return null;

  // STAGE-1 REJECTION VIEW (NOT_FOOD / UNCERTAIN / LOW_IMAGE_QUALITY)
  if (
    result.isFood === false ||
    ['NOT_FOOD', 'UNCERTAIN', 'LOW_IMAGE_QUALITY'].includes(result.visualAssessmentStatus)
  ) {
    const rejStatus = result.visualAssessmentStatus || result.status || 'NOT_FOOD';
    const isUncertainOrBlurry = rejStatus === 'UNCERTAIN' || rejStatus === 'LOW_IMAGE_QUALITY';
    const isBlurry = result.reasonCode === 'BLURRY_IMAGE' || result.stage1?.isBlurry;
    const accentColor = isUncertainOrBlurry ? '#d97706' : '#dc2626';
    const titleText = lang === 'te'
      ? (isUncertainOrBlurry ? t.unclearTitle : t.noFoodTitle)
      : (isBlurry ? 'Image Too Blurry / Unclear' : isUncertainOrBlurry ? 'Unable to Identify Food Clearly' : 'No Food Detected');
    const displayMessage =
      result.message ||
      (isUncertainOrBlurry
        ? 'Unable to identify food clearly. Please retake the photo.'
        : 'No food detected. Please upload a clear food image.');

    return (
      <div className="animate-fade-in" style={{ padding: '32px 5%', maxWidth: '680px', margin: '0 auto' }}>
        <div
          data-testid="stage1-rejection-card"
          className="glass-card text-center"
          style={{ border: `2px solid ${accentColor}`, borderTop: `5px solid ${accentColor}`, padding: '32px' }}
        >
          <div
            style={{
              display: 'inline-flex',
              padding: '14px',
              background: isUncertainOrBlurry ? '#fef3c7' : '#fee2e2',
              borderRadius: '50%',
              marginBottom: '16px',
            }}
          >
            {isUncertainOrBlurry ? <FiInfo size={40} color="#d97706" /> : <FiAlertTriangle size={40} color="#dc2626" />}
          </div>
          <h2 style={{ color: accentColor, marginBottom: '10px', fontSize: '1.6rem' }}>{titleText}</h2>
          <p data-testid="stage1-rejection-message" style={{ fontSize: '1.08rem', color: '#111827', fontWeight: 600, marginBottom: '14px' }}>
            {displayMessage}
          </p>
          <p style={{ fontSize: '0.92rem', color: '#4b5563', lineHeight: 1.55, maxWidth: '520px', margin: '0 auto 22px auto' }}>
            {isUncertainOrBlurry
              ? 'Please retake the photo in clearer light and steady focus.'
              : 'No food subject was confirmed in this photo.'}
          </p>
          {resolveAssetUrl(result.image) && (
            <div style={{ maxWidth: '280px', margin: '0 auto 22px auto', borderRadius: '10px', overflow: 'hidden', border: '1px solid #fed7aa' }}>
              <img
                src={resolveAssetUrl(result.image)}
                alt="Uploaded Scan"
                style={{ width: '100%', height: '180px', objectFit: 'cover' }}
                onError={(e) => { e.currentTarget.style.display = 'none'; }}
              />
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'center', gap: '12px', flexWrap: 'wrap' }}>
            <Link to="/scan" className="btn btn-primary" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
              <FiCamera /> Upload a Food Photo
            </Link>
            <Link to="/history" className="btn btn-secondary">View History</Link>
            <Link to="/dashboard" className="btn btn-secondary">Dashboard</Link>
          </div>
        </div>
      </div>
    );
  }

  // COMPACT FOOD ASSESSMENT VIEW
  const variant = result.biryaniVariant;
  const regional = result.regionalBiryani;
  const rice = result.riceAnalysis?.rice || null;
  const nutrition = result.nutritionEstimate || null;
  const chicken = result.chickenAppearance || null;

  const dishDisplay = variant?.display_name || result.detectedFood || 'Food Item';
  const dishTranslated = lang === 'te' ? (DISH_TE_MAP[dishDisplay] || dishDisplay) : dishDisplay;

  const hasAiVisual = typeof result.qualityScore === 'number';
  const inspectorReview = result.inspectorReview || {
    status: result.inspectorReviewStatus || 'Not requested',
  };
  const reviewStatus = inspectorReview.status || 'Not requested';
  const savedTaste = result.customerAssessment?.tasteRating ?? null;
  const savedOverall = result.customerAssessment?.overallQualityRating ?? null;
  const hasAnyRating = typeof savedTaste === 'number' || typeof savedOverall === 'number';
  const combinedScore = hasAiVisual && hasAnyRating && typeof result.finalQualityScore === 'number'
    ? result.finalQualityScore
    : null;

  const riceVisible = Boolean(
    result.riceChickenVisualCheck?.rice?.visible ?? (result.riceAnalysisEligible || (rice && rice.type))
  );
  const riceTypeLabel = (!rice || !rice.type || rice.type === 'unknown')
    ? 'Unknown'
    : (rice.compact_rice_type || rice.display_name || rice.type.replace(/_/g, ' '));

  const cal100 = nutrition?.per_100g?.calories_kcal ?? null;

  const showBiryaniStyle = Boolean(result.is_biryani || regional?.available);
  const biryaniStyleLabel = (regional && regional.is_confident && regional.style_name)
    ? (lang === 'te' && regional.te_name ? `${regional.te_name} (${regional.style_name})` : regional.style_name)
    : 'Unknown';

  // Build "Rice and chicken visual check" object strictly from stored AI inspection
  const visualCheck = result.riceChickenVisualCheck || {
    sectionTitle: 'Rice and chicken visual check',
    note: result.hygieneNote || 'A photo cannot verify hygiene or detect bacteria.',
    rice: {
      visible: riceVisible,
      status: riceVisible ? 'No obvious visible concern in this photo' : null,
      observation: riceVisible ? 'Visible cooked rice grains inspected (appearance observation only).' : null,
    },
    chicken: {
      visible: Boolean(chicken?.chicken_detected),
      status: chicken?.chicken_detected ? 'No obvious visible concern in this photo' : null,
      observation: chicken?.summary || null,
    },
  };

  const riceOverlayUrl = rice?.overlay_data_url || null;
  const chickenOverlayUrl = chicken?.chicken_detected ? chicken.overlay_data_url : null;
  const displayedImgSrc =
    activeOverlay === 'rice' && riceOverlayUrl
      ? riceOverlayUrl
      : activeOverlay === 'chicken' && chickenOverlayUrl
        ? chickenOverlayUrl
        : resolveAssetUrl(result.image);

  return (
    <div className="animate-fade-in" style={{ padding: '24px 5% 56px', maxWidth: '880px', margin: '0 auto' }}>
      {/* Top Toolbar */}
      <div
        className="glass-card"
        style={{
          marginBottom: '18px',
          padding: '16px 20px',
          borderTop: '4px solid var(--primary-color)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: '1.35rem', color: '#111827', fontWeight: 800 }}>{t.pageTitle}</h2>
          <span style={{ fontSize: '0.82rem', color: '#4b5563' }}>
            {new Date(result.createdAt).toLocaleString()}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <div style={{ display: 'inline-flex', borderRadius: '8px', overflow: 'hidden', border: '1px solid #fed7aa' }}>
            <button
              type="button"
              data-testid="lang-en-btn"
              onClick={() => setLang('en')}
              style={{
                padding: '6px 11px',
                border: 'none',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '0.82rem',
                background: lang === 'en' ? 'var(--primary-color)' : '#ffffff',
                color: lang === 'en' ? '#ffffff' : '#374151',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '4px',
              }}
            >
              <FiGlobe size={13} /> EN
            </button>
            <button
              type="button"
              data-testid="lang-te-btn"
              onClick={() => setLang('te')}
              style={{
                padding: '6px 11px',
                border: 'none',
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: '0.82rem',
                background: lang === 'te' ? 'var(--primary-color)' : '#ffffff',
                color: lang === 'te' ? '#ffffff' : '#374151',
              }}
            >
              తెలుగు
            </button>
          </div>

          <button
            type="button"
            data-testid="download-pdf-btn"
            className="btn btn-primary"
            style={{ padding: '7px 14px', fontSize: '0.85rem', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
            onClick={handleDownloadPdf}
            disabled={downloadingPdf}
          >
            <FiDownload /> {downloadingPdf ? t.generatingPdf : t.downloadPdf}
          </button>
        </div>
      </div>

      {/* Compact Core Food Card */}
      <div className="glass-card" data-testid="compact-food-card" style={{ marginBottom: '18px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: displayedImgSrc ? 'minmax(180px, 240px) 1fr' : '1fr', gap: '20px', alignItems: 'start' }}>
          {displayedImgSrc && (
            <div>
              <div style={{ borderRadius: '10px', overflow: 'hidden', border: '1px solid #fed7aa', background: '#fff7ed' }}>
                <img
                  src={displayedImgSrc}
                  alt="Analyzed Food Scan"
                  style={{ width: '100%', height: '200px', objectFit: 'cover', display: 'block' }}
                  onError={(e) => { e.currentTarget.style.display = 'none'; }}
                />
              </div>
              {(riceOverlayUrl || chickenOverlayUrl) && (
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '8px' }}>
                  <button
                    type="button"
                    data-testid="overlay-btn-original"
                    className={`btn ${activeOverlay === 'original' ? 'btn-primary' : 'btn-secondary'}`}
                    style={{ padding: '4px 9px', fontSize: '0.76rem' }}
                    onClick={() => setActiveOverlay('original')}
                  >
                    Original
                  </button>
                  {riceOverlayUrl && (
                    <button
                      type="button"
                      data-testid="overlay-btn-rice"
                      className={`btn ${activeOverlay === 'rice' ? 'btn-primary' : 'btn-secondary'}`}
                      style={{ padding: '4px 9px', fontSize: '0.76rem' }}
                      onClick={() => setActiveOverlay('rice')}
                    >
                      Rice Overlay
                    </button>
                  )}
                  {chickenOverlayUrl && (
                    <button
                      type="button"
                      data-testid="overlay-btn-chicken"
                      className={`btn ${activeOverlay === 'chicken' ? 'btn-primary' : 'btn-secondary'}`}
                      style={{ padding: '4px 9px', fontSize: '0.76rem' }}
                      onClick={() => setActiveOverlay('chicken')}
                    >
                      Chicken Overlay
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {/* Row 1: Food Name + Quality Score */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '14px', flexWrap: 'wrap' }}>
              <div>
                <span style={{ fontSize: '0.76rem', textTransform: 'uppercase', color: '#6b7280', fontWeight: 700, display: 'block' }}>
                  {t.foodNameLabel || 'Food Name'}
                </span>
                <h3 data-testid="result-food-name" style={{ fontSize: '1.55rem', fontWeight: 800, color: '#111827', margin: '2px 0 0' }}>
                  {dishTranslated}
                </h3>
              </div>

              <div
                data-testid="quality-score-display"
                style={{
                  padding: '10px 14px',
                  borderRadius: '10px',
                  background: '#fff7ed',
                  border: '1px solid #fed7aa',
                  minWidth: '175px',
                }}
              >
                <span style={{ fontSize: '0.74rem', textTransform: 'uppercase', color: '#9a3412', fontWeight: 700, display: 'block' }}>
                  {t.qualityScoreLabel || 'Quality Score'}
                </span>
                {hasAiVisual ? (
                  combinedScore !== null ? (
                    <>
                      <strong data-testid="combined-quality-number" style={{ fontSize: '1.5rem', color: '#ea580c', display: 'block' }}>
                        {combinedScore}/100
                      </strong>
                      <span style={{ fontSize: '0.76rem', color: '#4b5563' }}>
                        AI Visual {result.qualityScore}/100 (70%) + Feedback {result.userFeedbackScore}/100 (30%)
                      </span>
                    </>
                  ) : (
                    <>
                      <strong data-testid="quality-status-text" style={{ fontSize: '1.05rem', color: '#c2410c', display: 'block', marginTop: '2px' }}>
                        {t.visualAssessmentOnly || 'Visual assessment only'}
                      </strong>
                      <span style={{ fontSize: '0.82rem', color: '#4b5563', fontWeight: 600 }}>
                        AI visual: {result.qualityScore}/100
                      </span>
                    </>
                  )
                ) : (
                  <>
                    <span data-testid="quality-status-text" style={{ fontSize: '0.92rem', color: '#4b5563', fontWeight: 600, display: 'block', marginTop: '2px' }}>
                      Visual quality score unavailable
                    </span>
                    {hasAnyRating && (
                      <span data-testid="separate-user-ratings" style={{ fontSize: '0.8rem', color: '#ea580c', fontWeight: 600, display: 'block', marginTop: '2px' }}>
                        {typeof savedTaste === 'number' ? `Taste: ${savedTaste}/5 ` : ''}
                        {typeof savedOverall === 'number' ? `Overall quality: ${savedOverall}/5` : ''}
                      </span>
                    )}
                  </>
                )}
              </div>
            </div>

            {/* Row 2: Compact Core Metrics (irrelevant fields omitted cleanly) */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '10px' }}>
              {riceVisible && (
                <div style={{ padding: '10px 12px', borderRadius: '8px', background: '#fffaf5', border: '1px solid #fed7aa' }}>
                  <span style={{ fontSize: '0.74rem', color: '#6b7280', fontWeight: 700, display: 'block', textTransform: 'uppercase' }}>
                    {t.riceTypeLabel || 'Rice Type'}
                  </span>
                  <strong data-testid="result-rice-type" style={{ fontSize: '0.96rem', color: '#1f2937' }}>
                    {riceTypeLabel}
                  </strong>
                </div>
              )}

              {cal100 !== null && (
                <div style={{ padding: '10px 12px', borderRadius: '8px', background: '#fffaf5', border: '1px solid #fed7aa' }}>
                  <span style={{ fontSize: '0.74rem', color: '#6b7280', fontWeight: 700, display: 'block', textTransform: 'uppercase' }}>
                    {t.caloriesPer100gLabel || 'Estimated Calories per 100 g'}
                  </span>
                  <strong data-testid="result-calories-100g" style={{ fontSize: '0.98rem', color: '#ea580c' }}>
                    ~{Math.round(cal100)} kcal / 100 g
                  </strong>
                </div>
              )}

              {showBiryaniStyle && (
                <div style={{ padding: '10px 12px', borderRadius: '8px', background: '#fffaf5', border: '1px solid #fed7aa' }}>
                  <span style={{ fontSize: '0.74rem', color: '#6b7280', fontWeight: 700, display: 'block', textTransform: 'uppercase' }}>
                    {t.biryaniStyleLabel || 'Likely Biryani Style'}
                  </span>
                  <strong data-testid="result-biryani-style" style={{ fontSize: '0.96rem', color: '#1f2937' }}>
                    {biryaniStyleLabel}
                  </strong>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Rice and chicken visual check (Automatic image-based inspection only) */}
      {(visualCheck.rice?.visible || visualCheck.chicken?.visible) && (
        <div
          className="glass-card"
          data-testid="section-rice-chicken-visual-check"
          style={{ marginBottom: '18px', borderLeft: '4px solid var(--primary-color)' }}
        >
          <h3 style={{ margin: '0 0 12px 0', fontSize: '1.1rem', fontWeight: 800, color: '#111827' }}>
            {t.visualCheckSection || 'Rice and chicken visual check'}
          </h3>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '12px' }}>
            {visualCheck.rice?.visible && (
              <div
                data-testid="visual-check-rice"
                style={{ padding: '10px 12px', borderRadius: '8px', background: '#fffaf5', border: '1px solid #fed7aa' }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '4px' }}>
                  <strong style={{ color: '#1f2937', fontSize: '0.92rem' }}>Rice</strong>
                  <span
                    style={{
                      fontSize: '0.78rem',
                      fontWeight: 700,
                      padding: '2px 9px',
                      borderRadius: '999px',
                      background: getVisualStatusBadge(visualCheck.rice.status).bg,
                      color: getVisualStatusBadge(visualCheck.rice.status).color,
                      border: getVisualStatusBadge(visualCheck.rice.status).border,
                    }}
                  >
                    {visualCheck.rice.status}
                  </span>
                </div>
                {visualCheck.rice.observation && (
                  <p style={{ margin: 0, fontSize: '0.86rem', color: '#4b5563', lineHeight: 1.45 }}>
                    {visualCheck.rice.observation}
                  </p>
                )}
              </div>
            )}

            {visualCheck.chicken?.visible && (
              <div
                data-testid="visual-check-chicken"
                style={{ padding: '10px 12px', borderRadius: '8px', background: '#fffaf5', border: '1px solid #fed7aa' }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '4px' }}>
                  <strong style={{ color: '#1f2937', fontSize: '0.92rem' }}>Chicken</strong>
                  <span
                    style={{
                      fontSize: '0.78rem',
                      fontWeight: 700,
                      padding: '2px 9px',
                      borderRadius: '999px',
                      background: getVisualStatusBadge(visualCheck.chicken.status).bg,
                      color: getVisualStatusBadge(visualCheck.chicken.status).color,
                      border: getVisualStatusBadge(visualCheck.chicken.status).border,
                    }}
                  >
                    {visualCheck.chicken.status}
                  </span>
                </div>
                {visualCheck.chicken.observation && (
                  <p style={{ margin: 0, fontSize: '0.86rem', color: '#4b5563', lineHeight: 1.45 }}>
                    {visualCheck.chicken.observation}
                  </p>
                )}
              </div>
            )}
          </div>

          <div
            data-testid="hygiene-limitation-note"
            style={{
              padding: '9px 12px',
              borderRadius: '8px',
              background: '#fff7ed',
              border: '1px solid #fed7aa',
              fontSize: '0.84rem',
              fontWeight: 600,
              color: '#9a3412',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <FiInfo style={{ flexShrink: 0 }} />
            <span>{visualCheck.note || 'A photo cannot verify hygiene or detect bacteria.'}</span>
          </div>
        </div>
      )}

      {/* Bacteria limitation note also shown cleanly when rice & chicken are both hidden (e.g. Other Food like Dosa) */}
      {!(visualCheck.rice?.visible || visualCheck.chicken?.visible) && (
        <div
          className="glass-card"
          data-testid="section-rice-chicken-visual-check"
          style={{ marginBottom: '18px', borderLeft: '4px solid var(--primary-color)' }}
        >
          <h3 style={{ margin: '0 0 8px 0', fontSize: '1.05rem', fontWeight: 800, color: '#111827' }}>
            {t.visualCheckSection || 'Rice and chicken visual check'}
          </h3>
          <p data-testid="hygiene-limitation-note" style={{ margin: 0, fontSize: '0.88rem', color: '#9a3412', fontWeight: 600 }}>
            {visualCheck.note || 'A photo cannot verify hygiene or detect bacteria.'}
          </p>
        </div>
      )}

      {/* Two-Question Optional Star Feedback Card (no texture question, no comment box, no image re-upload) */}
      <div className="glass-card" data-testid="section-user-feedback" style={{ marginBottom: '18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
          <h3 style={{ margin: 0, fontSize: '1.08rem', fontWeight: 800, color: '#111827' }}>
            Quick Feedback (Optional)
          </h3>
          <span style={{ fontSize: '0.78rem', color: savingFeedback ? '#ea580c' : '#15803d', fontWeight: 600 }}>
            {savingFeedback ? 'Updating quality score...' : (feedbackSavedNote || 'Either question can be skipped')}
          </span>
        </div>

        {feedbackError && (
          <div className="text-error mb-4" style={{ fontSize: '0.86rem' }}>{feedbackError}</div>
        )}

        <div style={{ display: 'grid', gap: '12px' }}>
          <StarRow
            label={t.tasteQuestion || 'How was the taste?'}
            value={tasteRating}
            onChange={handleTasteChange}
            testPrefix="taste"
            disabled={false}
          />
          <StarRow
            label={t.overallQuestion || 'How would you rate the overall food quality?'}
            value={overallRating}
            onChange={handleOverallChange}
            testPrefix="overall"
            disabled={false}
          />
        </div>
      </div>

      {/* Collapsible Secondary Model & Reference Trace */}
      <ExpandableSection
        title="Model & Scientific Disclosure"
        icon={<FiCpu />}
        accentColor="#ea580c"
        defaultOpen={false}
        testId="section-technical-disclosure"
      >
        <div style={{ fontSize: '0.84rem', color: '#4b5563', lineHeight: 1.55, display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div><strong>Checkpoint:</strong> {result.modelInfo?.checkpoint || 'biryani_classifier.tflite'}</div>
          <div><strong>Architecture:</strong> {result.modelInfo?.architecture || result.modelVersion || 'MobileNetV2 LiteRT'}</div>
          {nutrition?.data_sources && (
            <div><strong>Calorie Reference:</strong> {nutrition.data_sources.join(' + ')} (single photo provides per-100g reference only)</div>
          )}
          <div>{result.limitations || 'A photo cannot verify hygiene or detect bacteria.'}</div>
        </div>
      </ExpandableSection>

      {/* Compact Inspector Review Row (Customer-facing status & completed finding only; internal notes stay private) */}
      <div
        className="glass-card"
        data-testid="inspector-review-row"
        style={{
          marginTop: '18px',
          padding: '14px 18px',
          borderLeft: `4px solid ${reviewStatus === 'Completed' ? '#16a34a' : '#ea580c'}`,
          background: '#ffffff',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '0.96rem', color: '#111827' }}>Inspector review</strong>
            <span
              data-testid="inspector-review-status"
              style={{
                fontSize: '0.78rem',
                fontWeight: 700,
                padding: '3px 10px',
                borderRadius: '999px',
                background:
                  reviewStatus === 'Completed'
                    ? '#dcfce7'
                    : reviewStatus === 'In Review'
                      ? '#fef3c7'
                      : reviewStatus === 'Pending Review'
                        ? '#ffedd5'
                        : '#f3f4f6',
                color:
                  reviewStatus === 'Completed'
                    ? '#166534'
                    : reviewStatus === 'In Review'
                      ? '#92400e'
                      : reviewStatus === 'Pending Review'
                        ? '#9a3412'
                        : '#4b5563',
                border: `1px solid ${
                  reviewStatus === 'Completed'
                    ? '#86efac'
                    : reviewStatus === 'In Review'
                      ? '#fcd34d'
                      : reviewStatus === 'Pending Review'
                        ? '#fdba74'
                        : '#e5e7eb'
                }`,
              }}
            >
              {reviewStatus}
            </span>
          </div>

          <Link
            to={`/complaints/new?scanId=${id}&dish=${encodeURIComponent(dishDisplay)}`}
            className="btn btn-secondary"
            style={{ padding: '5px 12px', fontSize: '0.8rem' }}
            data-testid="report-concern-link"
          >
            {reviewStatus === 'Not requested' ? 'Report a concern' : 'Add complaint details'}
          </Link>
        </div>

        {reviewStatus === 'Completed' && (
          <div
            data-testid="inspector-review-outcome"
            style={{
              marginTop: '10px',
              paddingTop: '10px',
              borderTop: '1px solid #fed7aa',
              fontSize: '0.88rem',
              color: '#374151',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px',
            }}
          >
            {inspectorReview.finding && (
              <div>
                <strong>Finding:</strong>{' '}
                <span data-testid="inspector-review-finding">{inspectorReview.finding}</span>
              </div>
            )}
            {inspectorReview.followUpAction && (
              <div>
                <strong>Follow-up action:</strong>{' '}
                <span data-testid="inspector-review-followup">{inspectorReview.followUpAction}</span>
              </div>
            )}
            {inspectorReview.bacteriaResult && (
              <div data-testid="inspector-review-bacteria" style={{ color: '#166534' }}>
                <strong>Documented bacteria test ({inspectorReview.bacteriaResult.testType}):</strong>{' '}
                {inspectorReview.bacteriaResult.result || inspectorReview.bacteriaResult.measuredValue}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Footer Actions */}
      <div style={{ display: 'flex', justifyContent: 'center', gap: '12px', marginTop: '24px', flexWrap: 'wrap' }}>
        <Link to="/scan" className="btn btn-primary">{t.scanAnother || 'Scan Another Dish'}</Link>
        <Link to="/history" className="btn btn-secondary">{t.viewHistory || 'View Scan History'}</Link>
        <Link to="/dashboard" className="btn btn-secondary">{t.backDashboard || 'Back to Dashboard'}</Link>
      </div>
    </div>
  );
};

export default Result;
