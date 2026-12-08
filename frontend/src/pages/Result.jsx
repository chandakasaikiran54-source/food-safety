import React, { useEffect, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { FiAlertTriangle, FiCheckCircle, FiInfo, FiActivity, FiCamera, FiCpu, FiLayers } from 'react-icons/fi';
import api, { resolveAssetUrl } from '../utils/api';


const Result = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  
  // Customer Rating State
  const [quality, setQuality] = useState('');
  const [taste, setTaste] = useState('');
  const [comment, setComment] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    const fetchResult = async () => {
      try {
        const res = await api.get(`/scans/${id}`);
        setResult(res.data.data);
        if (res.data.data.customerAssessment?.quality) {
          setQuality(res.data.data.customerAssessment.quality);
          setTaste(res.data.data.customerAssessment.taste);
          setComment(res.data.data.customerAssessment.comment);
        }
      } catch (err) {
        setError('Result not found or error loading result.');
      }
      setLoading(false);
    };
    fetchResult();
  }, [id]);

  const handleSubmitAssessment = async () => {
    if (!quality || !taste) {
      alert("Please select both Quality and Taste");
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

  const getStatusBadgeStyle = (status) => {
    switch (status) {
      case 'DISH_CLASSIFIED':
        return { background: 'rgba(56, 189, 248, 0.15)', color: '#38bdf8', border: '1px solid #38bdf8' };
      case 'POTENTIAL_VISUAL_CONCERN':
        return { background: 'rgba(245, 158, 11, 0.2)', color: '#f59e0b', border: '1px solid #f59e0b' };
      case 'NO_OBVIOUS_VISUAL_CONCERN':
        return { background: 'rgba(56, 189, 248, 0.15)', color: '#38bdf8', border: '1px solid #38bdf8' };
      case 'LOW_IMAGE_QUALITY':
      case 'UNCERTAIN':
        return { background: 'rgba(245, 158, 11, 0.18)', color: '#fbbf24', border: '1px solid #f59e0b' };
      case 'NOT_FOOD':
      default:
        return { background: 'rgba(239, 68, 68, 0.2)', color: '#ef4444', border: '1px solid #ef4444' };
    }
  };

  if (loading) return <div style={{ textAlign: 'center', marginTop: '50px' }}>Loading result...</div>;
  if (error) return <div className="text-error text-center mt-4">{error}</div>;
  if (!result) return null;

  // Case 1: STAGE-1 REJECTION VIEW (NOT_FOOD / UNCERTAIN / LOW_IMAGE_QUALITY)
  // Stop further food analysis and hide classification, quality, nutrition, rice analysis, and customer assessment.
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
    const titleText = isBlurry
      ? 'Image Too Blurry / Unclear'
      : (isUncertainOrBlurry ? 'Unable to Identify Food Clearly' : 'No Food Detected');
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
            {isUncertainOrBlurry ? (
              <FiInfo size={48} color="#f59e0b" />
            ) : (
              <FiAlertTriangle size={48} color="var(--error-color)" />
            )}
          </div>

          <h2 style={{ color: accentColor, marginBottom: '12px', fontSize: '1.8rem' }}>
            {titleText}
          </h2>

          <p data-testid="stage1-rejection-message" style={{ fontSize: '1.15rem', color: '#f1f5f9', fontWeight: '500', marginBottom: '16px' }}>
            {displayMessage}
          </p>

          <p style={{ fontSize: '0.95rem', color: '#94a3b8', lineHeight: '1.6', maxWidth: '580px', margin: '0 auto 24px auto' }}>
            {isUncertainOrBlurry
              ? 'Stage 1 food detection could not confirm a clear food dish from this photo. Further food classification, quality evaluation, rice analysis, and customer assessment were skipped.'
              : 'Stage 1 food detection found a non-food subject (such as people, laptops, vehicles, animals, buildings, or empty tableware). Food classification, quality assessment, nutrition, rice analysis, and customer assessment are disabled for rejected uploads.'}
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
            <Link to="/history" className="btn btn-secondary">
              View History
            </Link>
            <Link to="/dashboard" className="btn btn-secondary" style={{ border: 'none', textDecoration: 'underline' }}>
              Dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  // Case 2: VALID FOOD ASSESSMENT VIEW
  const status = result.visualAssessmentStatus || 'DISH_CLASSIFIED';

  return (
    <div className="animate-fade-in" style={{ padding: '40px 5%', maxWidth: '950px', margin: '0 auto' }}>
      
      {/* STATUS VERDICT BANNER (Accurate messaging - No misleading green certification) */}
      {status === 'POTENTIAL_VISUAL_CONCERN' && (
        <div style={{ marginBottom: '24px', padding: '18px 20px', background: 'rgba(245, 158, 11, 0.12)', borderLeft: '6px solid #f59e0b', borderRadius: '0 8px 8px 0', display: 'flex', alignItems: 'flex-start', gap: '16px' }}>
          <FiAlertTriangle size={32} color="#f59e0b" style={{ flexShrink: 0, marginTop: '2px' }} />
          <div>
            <h3 style={{ color: '#f59e0b', margin: '0 0 6px 0', fontSize: '1.25rem' }}>
              ⚠️ Potential Visual Concern Detected
            </h3>
            <p style={{ margin: '0 0 6px 0', color: '#f8fafc', lineHeight: '1.5', fontWeight: '500' }}>
              {result.reason || "Potential visual irregularity detected. Its cause cannot be confirmed from this image. Please inspect the food carefully."}
            </p>
            <p style={{ margin: 0, color: '#94a3b8', fontSize: '0.88rem', lineHeight: '1.4' }}>
              Optical photography cannot confirm whether this area is an over-browned portion, spice cluster, or foreign matter. Physical inspection is recommended before consumption.
            </p>
          </div>
        </div>
      )}

      {status === 'UNCERTAIN' && (
        <div style={{ marginBottom: '24px', padding: '18px 20px', background: 'rgba(148, 163, 184, 0.12)', borderLeft: '6px solid #94a3b8', borderRadius: '0 8px 8px 0', display: 'flex', alignItems: 'flex-start', gap: '16px' }}>
          <FiInfo size={32} color="#94a3b8" style={{ flexShrink: 0, marginTop: '2px' }} />
          <div>
            <h3 style={{ color: '#94a3b8', margin: '0 0 6px 0', fontSize: '1.25rem' }}>
              ℹ️ Unable to Assess Reliably from this Image
            </h3>
            <p style={{ margin: 0, color: '#f8fafc', lineHeight: '1.5' }}>
              {result.reason || "Unable to determine visual quality conclusively. Please take a clearer photo in balanced lighting."}
            </p>
          </div>
        </div>
      )}

      {status === 'DISH_CLASSIFIED' && (
        <div style={{ marginBottom: '24px', padding: '18px 20px', background: 'rgba(56, 189, 248, 0.10)', borderLeft: '6px solid #38bdf8', borderRadius: '0 8px 8px 0', display: 'flex', alignItems: 'flex-start', gap: '16px' }}>
          <FiCheckCircle size={32} color="#38bdf8" style={{ flexShrink: 0, marginTop: '2px' }} />
          <div>
            <h3 style={{ color: '#38bdf8', margin: '0 0 6px 0', fontSize: '1.25rem' }}>
              Two-Stage Food Classification Complete
            </h3>
            <p style={{ margin: '0 0 6px 0', color: '#f8fafc', lineHeight: '1.5' }}>
              Stage 1 confirmed a food photo and Stage 2 classified the dish as <strong>{result.detectedFood || 'Food Item'}</strong>.
            </p>
            <p style={{ margin: 0, color: '#94a3b8', fontSize: '0.88rem', lineHeight: '1.4' }}>
              No numerical freshness or microbiological hygiene score was fabricated from RGB pixels.
            </p>
          </div>
        </div>
      )}

      {status === 'NO_OBVIOUS_VISUAL_CONCERN' && (
        <div style={{ marginBottom: '24px', padding: '18px 20px', background: 'rgba(56, 189, 248, 0.10)', borderLeft: '6px solid #38bdf8', borderRadius: '0 8px 8px 0', display: 'flex', alignItems: 'flex-start', gap: '16px' }}>
          <FiInfo size={32} color="#38bdf8" style={{ flexShrink: 0, marginTop: '2px' }} />
          <div>
            <h3 style={{ color: '#38bdf8', margin: '0 0 6px 0', fontSize: '1.25rem' }}>
              ℹ️ No Obvious Visual Concern Detected
            </h3>
            <p style={{ margin: '0 0 6px 0', color: '#f8fafc', lineHeight: '1.5' }}>
              No obvious visual concern detected on dish surface. <strong>This does not confirm food safety or absence of bacteria.</strong>
            </p>
            <p style={{ margin: 0, color: '#94a3b8', fontSize: '0.88rem', lineHeight: '1.4' }}>
              Microbial pathogens (e.g. Salmonella, Bacillus cereus) are invisible to optical RGB cameras. Always ensure proper food holding temperatures.
            </p>
          </div>
        </div>
      )}

      <div className="flex justify-between items-center mb-6">
        <h2>Visual Analysis Result</h2>
        <span style={{ padding: '4px 12px', background: 'rgba(255,255,255,0.1)', borderRadius: '20px', fontSize: '0.9rem' }}>
          {new Date(result.createdAt).toLocaleDateString()}
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '32px' }}>
        
        {/* Left Column: Image, Food Identification, and Visual Irregularity Evidence */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          
          {resolveAssetUrl(result.image) && (
            <div className="glass-card" style={{ padding: '0', overflow: 'hidden' }}>
              <img
                src={resolveAssetUrl(result.image)}
                alt="Food Scan"
                style={{ width: '100%', height: '300px', objectFit: 'cover' }}
                onError={(e) => { e.currentTarget.style.display = 'none'; }}
              />
            </div>
          )}

          {/* FOOD IDENTIFICATION CARD */}
          <div className="glass-card" style={{ borderLeft: '4px solid #38bdf8' }}>
            <h3 style={{ marginBottom: '16px', borderBottom: '1px solid var(--glass-border)', paddingBottom: '8px', color: '#38bdf8', display: 'flex', alignItems: 'center', gap: '8px' }}>
              🍲 FOOD CLASSIFICATION
            </h3>
            
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.85rem', display: 'block', textTransform: 'uppercase' }}>Identified Dish</span>
                <span style={{ fontWeight: 'bold', fontSize: '1.3rem', color: '#f8fafc' }}>{result.detectedFood || "Food Item"}</span>
              </div>
              <div style={{ textAlign: 'right' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.85rem', display: 'block', textTransform: 'uppercase' }}>Category Confidence</span>
                <span style={{ fontWeight: 'bold', fontSize: '1.3rem', color: '#38bdf8' }}>
                  {result.confidence ? `${Math.round(result.confidence * 100)}%` : 'Available'}
                </span>
              </div>
            </div>

            <p style={{ margin: 0, fontSize: '0.85rem', color: '#94a3b8', lineHeight: '1.4' }}>
              <em>Note: Food classification identifies the dish category. Category recognition does not measure or imply food hygiene or safety.</em>
            </p>
          </div>

          {/* AI MODEL INFORMATION & INFERENCE DIAGNOSTICS CARD */}
          <div className="glass-card" style={{ borderLeft: '4px solid #818cf8', background: 'rgba(30, 27, 75, 0.22)' }}>
            <h3 style={{ marginBottom: '16px', borderBottom: '1px solid var(--glass-border)', paddingBottom: '8px', color: '#a5b4fc', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <FiCpu /> AI MODEL & INFERENCE DIAGNOSTICS
            </h3>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '14px', marginBottom: '16px' }}>
              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', display: 'block', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Model Display Name</span>
                <span style={{ fontWeight: '600', color: '#f8fafc', fontSize: '0.95rem' }}>
                  {result.modelInfo?.display_name || "FoodSafe Biryani Classifier (MobileNetV3-Small)"}
                </span>
              </div>

              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', display: 'block', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Architecture</span>
                <span style={{ fontWeight: '600', color: '#c7d2fe', fontSize: '0.95rem' }}>
                  {result.modelInfo?.architecture || (result.modelVersion || "Architecture unknown")}
                </span>
              </div>

              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', display: 'block', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Framework / Runtime</span>
                <span style={{ fontWeight: '600', color: '#f8fafc', fontSize: '0.95rem' }}>
                  {result.modelInfo?.framework || "PyTorch (torch / torchvision)"}
                </span>
              </div>

              <div>
                <span style={{ color: '#94a3b8', fontSize: '0.78rem', display: 'block', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Checkpoint / Identifier</span>
                <span style={{ fontWeight: '600', color: '#e0e7ff', fontSize: '0.90rem', fontFamily: 'monospace' }}>
                  {result.modelInfo?.checkpoint || "biryani_classifier.pth"}
                </span>
              </div>
            </div>

            <div style={{ padding: '12px', background: 'rgba(255, 255, 255, 0.04)', borderRadius: '8px', border: '1px solid rgba(255, 255, 255, 0.08)', marginBottom: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.8rem', textTransform: 'uppercase' }}>Classification Task:</span>
                <span style={{ color: '#e2e8f0', fontSize: '0.85rem', fontWeight: '500' }}>
                  {result.modelInfo?.task || "Binary Biryani Classification (Biryani vs. Non-Biryani)"}
                </span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.8rem', textTransform: 'uppercase' }}>Supported Classes:</span>
                <span style={{ color: '#e2e8f0', fontSize: '0.85rem', fontFamily: 'monospace' }}>
                  {result.modelInfo?.supported_classes ? result.modelInfo.supported_classes.join(', ') : "biryani, not_biryani"}
                </span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.8rem', textTransform: 'uppercase' }}>Actual Inference Confidence:</span>
                <span style={{ color: '#38bdf8', fontSize: '0.88rem', fontWeight: '700' }}>
                  {result.modelInfo?.confidence ? `${Math.round(result.modelInfo.confidence * 100)}%` : (result.confidence ? `${Math.round(result.confidence * 100)}%` : 'Available')}
                </span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.8rem', textTransform: 'uppercase' }}>Validation Pipeline:</span>
                <span style={{ color: '#34d399', fontSize: '0.82rem', fontWeight: '600' }}>
                  {result.modelInfo?.food_validator?.checkpoint
                    ? `Two-Stage: ${result.modelInfo.food_validator.checkpoint} -> ${result.modelInfo.checkpoint}`
                    : (result.modelInfo?.separate_validation_model !== false
                      ? "Two-Stage Food Gatekeeper & Classifier"
                      : "Single Model Inference")}
                </span>
              </div>
              {result.stage1?.foodProbability !== undefined && (
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '6px' }}>
                  <span style={{ color: '#94a3b8', fontSize: '0.8rem', textTransform: 'uppercase' }}>Stage 1 Food Probability:</span>
                  <span style={{ color: '#34d399', fontSize: '0.85rem', fontWeight: '700' }}>
                    {`${(result.stage1.foodProbability * 100).toFixed(1)}%`}
                  </span>
                </div>
              )}
            </div>

            <p style={{ margin: 0, fontSize: '0.8rem', color: '#94a3b8', lineHeight: '1.4' }}>
              <em>{result.modelInfo?.framework || 'Model'} inference verified. Food classification confidence must never be interpreted as hygiene score or microbiological safety probability.</em>
            </p>
          </div>

          {/* VISUAL EVIDENCE & ANOMALY ASSESSMENT */}
          <div className="glass-card" style={{ borderLeft: status === 'POTENTIAL_VISUAL_CONCERN' ? '4px solid #f59e0b' : '4px solid #38bdf8' }}>

            <h3 style={{ marginBottom: '16px', borderBottom: '1px solid var(--glass-border)', paddingBottom: '8px', color: status === 'POTENTIAL_VISUAL_CONCERN' ? '#f59e0b' : '#38bdf8', display: 'flex', alignItems: 'center', gap: '8px' }}>
              🔎 VISUAL EVIDENCE & OBSERVATION
            </h3>
            
            <div style={{ marginBottom: '16px' }}>
              <span style={{ color: '#94a3b8', fontSize: '0.85rem', display: 'block', marginBottom: '4px', textTransform: 'uppercase' }}>Assessment Status</span>
              <span style={{ display: 'inline-block', padding: '6px 12px', borderRadius: '6px', fontWeight: 'bold', fontSize: '0.95rem', ...getStatusBadgeStyle(status) }}>
                {status}
              </span>
            </div>

            <div style={{ marginBottom: '16px' }}>
              <span style={{ color: '#94a3b8', fontSize: '0.85rem', display: 'block', marginBottom: '6px', textTransform: 'uppercase' }}>Verified Pipeline Observations</span>
              {result.visibleIssues && result.visibleIssues.length > 0 ? (
                <ul style={{ paddingLeft: '20px', margin: 0, color: '#f8fafc', lineHeight: '1.6' }}>
                  {result.visibleIssues.map((issue, idx) => (
                    <li key={idx} style={{ marginBottom: '6px' }}>{issue}</li>
                  ))}
                </ul>
              ) : (
                <p style={{ color: '#cbd5e1', margin: 0, fontSize: '0.92rem' }}>
                  {status === 'DISH_CLASSIFIED'
                    ? 'Dish recognition & optical clarity measurements completed. Surface spoilage or freshness scoring is not claimed without a dedicated quality analyzer.'
                    : 'No visual defect flags raised.'}
                </p>
              )}
            </div>

            {result.riceAnalysis && (
              <div style={{ marginTop: '12px', padding: '12px', background: 'rgba(56, 189, 248, 0.08)', borderRadius: '6px', border: '1px solid rgba(56, 189, 248, 0.25)' }}>
                <span style={{ color: '#38bdf8', fontWeight: 'bold', fontSize: '0.88rem', display: 'block', marginBottom: '4px' }}>
                  Rice Analysis Eligibility: {result.riceAnalysis.applicable ? 'Supported Rice Dish (Biryani)' : 'Not Applicable'}
                </span>
                <p style={{ margin: 0, fontSize: '0.84rem', color: '#cbd5e1' }}>
                  {result.riceAnalysis.message}
                </p>
              </div>
            )}

            {result.irregularities && result.irregularities.length > 0 && (
              <div style={{ marginTop: '12px', padding: '12px', background: 'rgba(245, 158, 11, 0.1)', borderRadius: '6px', border: '1px solid rgba(245, 158, 11, 0.3)' }}>
                <span style={{ color: '#f59e0b', fontWeight: 'bold', fontSize: '0.9rem', display: 'block', marginBottom: '6px' }}>
                  Observed Irregular Regions ({result.irregularities.length}):
                </span>
                <ul style={{ paddingLeft: '18px', margin: 0, fontSize: '0.85rem', color: '#f1f5f9' }}>
                  {result.irregularities.map((ir, idx) => (
                    <li key={idx} style={{ marginBottom: '4px' }}>
                      Region {idx + 1}: {ir.description || "Unusual dark or irregular area"} {ir.area_ratio ? `(~${(ir.area_ratio * 100).toFixed(2)}% of dish)` : ''}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {result.positiveIndicators && result.positiveIndicators.length > 0 && (
              <div style={{ marginTop: '16px', paddingTop: '12px', borderTop: '1px solid var(--glass-border)' }}>
                <span style={{ color: '#94a3b8', fontSize: '0.85rem', display: 'block', marginBottom: '6px', textTransform: 'uppercase' }}>Stage Metrics &amp; Measured Observations</span>
                <ul style={{ paddingLeft: '20px', margin: 0, color: '#cbd5e1', fontSize: '0.9rem', lineHeight: '1.5' }}>
                  {result.positiveIndicators.map((ind, idx) => (
                    <li key={idx}>{ind}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Customer Assessment, Scientific Limitations & Culinary Suggestions */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          
          {/* SYSTEM LIMITATIONS & SCIENTIFIC DISCLAIMER */}
          <div className="glass-card" style={{ border: '1px solid var(--glass-border)', background: 'rgba(255, 255, 255, 0.03)', borderLeft: '4px solid #8b5cf6' }}>
            <h4 style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#a78bfa', marginBottom: '12px', fontSize: '0.95rem', textTransform: 'uppercase' }}>
              <FiInfo /> Scientific Capabilities & Limitations
            </h4>
            <p style={{ fontSize: '0.88rem', lineHeight: '1.6', margin: 0, color: '#cbd5e1' }}>
              {result.limitations || "This system evaluates visible optical RGB appearance. It cannot detect bacterial pathogens (e.g., Bacillus cereus, Salmonella), toxins, chemical residue, or internal temperature. Visual analysis does not confirm food safety."}
            </p>
          </div>

          {/* CUSTOMER ASSESSMENT SECTION */}
          <div className="glass-card">
            <h3 style={{ marginBottom: '16px', borderBottom: '1px solid var(--glass-border)', paddingBottom: '8px', color: '#38bdf8' }}>
              Customer Assessment
            </h3>
            
            {!result.customerAssessment?.quality ? (
              <>
                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', color: '#cbd5e1' }}>Overall Experience / Quality:</label>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {['Excellent', 'Good', 'Average', 'Poor', 'Very Poor'].map(opt => (
                      <button 
                        key={opt}
                        className={`btn ${quality === opt ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => setQuality(opt)}
                        style={{ padding: '6px 12px', fontSize: '0.9rem' }}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', color: '#cbd5e1' }}>Taste (If eaten):</label>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {['Excellent', 'Good', 'Average', 'Poor', 'Very Poor'].map(opt => (
                      <button 
                        key={opt}
                        className={`btn ${taste === opt ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => setTaste(opt)}
                        style={{ padding: '6px 12px', fontSize: '0.9rem' }}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>

                <div style={{ marginBottom: '16px' }}>
                  <label style={{ display: 'block', marginBottom: '8px', color: '#cbd5e1' }}>Comment:</label>
                  <textarea 
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="Optional customer feedback..."
                    style={{ width: '100%', padding: '12px', borderRadius: '8px', background: 'rgba(255,255,255,0.05)', border: '1px solid var(--glass-border)', color: 'white', minHeight: '80px' }}
                  />
                </div>
                
                <button 
                  className="btn btn-primary" 
                  style={{ width: '100%' }}
                  onClick={handleSubmitAssessment}
                  disabled={isSubmitting}
                >
                  {isSubmitting ? 'Submitting...' : 'Submit Assessment'}
                </button>
              </>
            ) : (
              <div style={{ display: 'grid', gap: '12px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', padding: '12px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px' }}>
                  <span style={{ color: '#cbd5e1' }}>Experience Quality:</span>
                  <span style={{ fontWeight: 'bold' }}>{result.customerAssessment?.quality}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', padding: '12px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px' }}>
                  <span style={{ color: '#cbd5e1' }}>Taste:</span>
                  <span style={{ fontWeight: 'bold' }}>{result.customerAssessment?.taste}</span>
                </div>
                {result.customerAssessment?.comment && (
                  <div style={{ padding: '12px', background: 'rgba(255,255,255,0.05)', borderRadius: '8px' }}>
                    <span style={{ color: '#cbd5e1', display: 'block', marginBottom: '4px' }}>Comment:</span>
                    <span style={{ fontStyle: 'italic' }}>"{result.customerAssessment.comment}"</span>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* CULINARY SUGGESTIONS (HOW TO EAT) */}
          {result.howToEat && result.howToEat.length > 0 && (
            <div className="glass-card" style={{ borderLeft: '4px solid #10b981' }}>
              <h3 style={{ marginBottom: '16px', borderBottom: '1px solid var(--glass-border)', paddingBottom: '8px', color: '#10b981' }}>
                🍴 Culinary Recommendations
              </h3>
              <ul style={{ paddingLeft: '20px', margin: 0, color: '#e2e8f0', lineHeight: '1.6' }}>
                {result.howToEat.map((guide, idx) => (
                  <li key={idx} style={{ marginBottom: '8px' }}>{guide}</li>
                ))}
              </ul>
            </div>
          )}

        </div>
      </div>

      <div style={{ display: 'flex', justifyContent: 'center', gap: '16px', marginTop: '40px', flexWrap: 'wrap' }}>
        <Link to="/scan" className="btn btn-primary">Scan Another Dish</Link>
        <Link to="/history" className="btn btn-secondary">View Scan History</Link>
        <Link to="/dashboard" className="btn btn-secondary" style={{ border: 'none', textDecoration: 'underline' }}>Back to Dashboard</Link>
      </div>

    </div>
  );
};

export default Result;
