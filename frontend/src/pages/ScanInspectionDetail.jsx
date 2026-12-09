import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  FiArrowLeft,
  FiAlertTriangle,
  FiCheckCircle,
  FiClipboard,
  FiLock,
  FiShield,
  FiStar,
} from 'react-icons/fi';
import api from '../utils/api';

const resolveImageUrl = (rawPath) => {
  if (!rawPath) return '';
  if (rawPath.startsWith('http://') || rawPath.startsWith('https://')) return rawPath;
  const cleaned = String(rawPath).replace(/\\/g, '/').replace(/^backend\//i, '');
  return cleaned.startsWith('/') ? cleaned : `/${cleaned}`;
};

const statusBadgeStyle = (status) => {
  if (status === 'Completed') {
    return {
      background: '#dcfce7',
      color: '#166534',
      border: '1px solid #86efac',
    };
  }
  if (status === 'In Review') {
    return {
      background: '#fef3c7',
      color: '#92400e',
      border: '1px solid #fcd34d',
    };
  }
  return {
    background: '#ffedd5',
    color: '#9a3412',
    border: '1px solid #fdba74',
  };
};

const ScanInspectionDetail = () => {
  const { id } = useParams();
  const navigate = useNavigate();

  const [bundle, setBundle] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saveMessage, setSaveMessage] = useState('');
  const [saveError, setSaveError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [inspectionMode, setInspectionMode] = useState('Photo review');
  const [flaggedForOnSite, setFlaggedForOnSite] = useState(false);
  const [finding, setFinding] = useState('');
  const [supportingObservation, setSupportingObservation] = useState('');
  const [followUpAction, setFollowUpAction] = useState('');
  const [internalNotes, setInternalNotes] = useState('');

  const [attachLabResult, setAttachLabResult] = useState(false);
  const [labTestType, setLabTestType] = useState('Microbiological swab / culture');
  const [labResultText, setLabResultText] = useState('');
  const [labMeasuredValue, setLabMeasuredValue] = useState('');
  const [labReferenceLimit, setLabReferenceLimit] = useState('');
  const [labName, setLabName] = useState('');
  const [labReportRef, setLabReportRef] = useState('');

  const applyBundle = (data) => {
    setBundle(data);
    const insp = data?.inspection || {};
    if (insp.inspectionMode) {
      setInspectionMode(insp.inspectionMode);
    } else if (insp.flaggedForOnSite) {
      setInspectionMode('On-site inspection');
    } else {
      setInspectionMode('Photo review');
    }
    setFlaggedForOnSite(Boolean(insp.flaggedForOnSite));
    setFinding(insp.finding || '');
    setSupportingObservation(insp.supportingObservation || '');
    setFollowUpAction(insp.followUpAction || '');
    setInternalNotes(insp.internalNotes || '');
  };

  useEffect(() => {
    let active = true;
    const loadDetail = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await api.get(`/officers/reviews/${id}`);
        if (!active) return;
        applyBundle(res.data?.data);
      } catch (err) {
        if (!active) return;
        const msg =
          err.response?.data?.message ||
          'Unable to load this inspection record.';
        setError(msg);
      } finally {
        if (active) setLoading(false);
      }
    };
    loadDetail();
    return () => {
      active = false;
    };
  }, [id]);

  const handleSubmit = async (targetAction) => {
    setSaveMessage('');
    setSaveError('');

    if (targetAction === 'complete') {
      if (!finding.trim() || !supportingObservation.trim() || !followUpAction.trim()) {
        setSaveError(
          'Please enter Finding, Supporting observation, and Follow-up action to complete the review.'
        );
        return;
      }
    }

    setSubmitting(true);
    try {
      const payload = {
        action: targetAction,
        inspectionMode,
        flaggedForOnSite,
        finding: finding.trim(),
        supportingObservation: supportingObservation.trim(),
        followUpAction: followUpAction.trim(),
        internalNotes: internalNotes.trim(),
      };

      if (attachLabResult && labTestType.trim() && (labResultText.trim() || labMeasuredValue.trim())) {
        payload.labResult = {
          testType: labTestType.trim(),
          result: labResultText.trim(),
          measuredValue: labMeasuredValue.trim(),
          referenceLimit: labReferenceLimit.trim(),
          laboratory: labName.trim(),
          reportReference: labReportRef.trim(),
        };
      }

      const res = await api.patch(`/officers/reviews/${id}`, payload);
      applyBundle(res.data?.data);
      setSaveMessage(res.data?.message || 'Inspection record updated.');
      setAttachLabResult(false);
    } catch (err) {
      setSaveError(err.response?.data?.message || 'Failed to update inspection review.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div style={{ padding: '48px 5%', textAlign: 'center', color: '#4b5563' }}>
        Loading inspection case...
      </div>
    );
  }

  if (error || !bundle) {
    return (
      <div style={{ padding: '40px 5%', maxWidth: '820px', margin: '0 auto' }}>
        <div
          className="glass-card"
          style={{ borderLeft: '4px solid #dc2626', background: '#ffffff' }}
        >
          <h3 style={{ color: '#b91c1c', marginBottom: '8px' }}>Inspection Access Error</h3>
          <p style={{ color: '#4b5563', marginBottom: '16px' }}>
            {error || 'Inspection record not found.'}
          </p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => navigate('/inspector-dashboard')}
          >
            Back to Inspector Dashboard
          </button>
        </div>
      </div>
    );
  }

  const { inspection, scan, complaints = [], labResult } = bundle;
  const rc = scan?.riceChickenVisualCheck || {};
  const riceStatus = rc?.rice?.status || null;
  const riceObs = rc?.rice?.observation || null;
  const chickenStatus = rc?.chicken?.status || null;
  const chickenObs = rc?.chicken?.observation || null;
  const tasteRating = scan?.customerAssessment?.tasteRating ?? null;
  const overallRating = scan?.customerAssessment?.overallQualityRating ?? null;
  const photoUrl = resolveImageUrl(scan?.image);

  return (
    <div
      className="animate-fade-in"
      style={{ padding: '28px 5% 60px', maxWidth: '1080px', margin: '0 auto' }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '20px',
        }}
      >
        <Link
          to="/inspector-dashboard"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            color: '#ea580c',
            fontWeight: 600,
          }}
        >
          <FiArrowLeft /> Back to Inspector Dashboard
        </Link>

        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <span
            data-testid="inspection-status-badge"
            style={{
              ...statusBadgeStyle(inspection.reviewQueueStatus),
              padding: '6px 12px',
              borderRadius: '999px',
              fontSize: '0.85rem',
              fontWeight: 700,
            }}
          >
            {inspection.reviewQueueStatus}
          </span>
          {inspection.inspectorOfficerId && (
            <span
              data-testid="recorded-inspector-badge"
              style={{
                background: '#fff7ed',
                border: '1px solid #fed7aa',
                color: '#9a3412',
                padding: '6px 12px',
                borderRadius: '999px',
                fontSize: '0.82rem',
                fontWeight: 600,
              }}
            >
              Inspector ID: {inspection.inspectorOfficerId}
              {inspection.reviewedAt
                ? ` • Reviewed ${new Date(inspection.reviewedAt).toLocaleString()}`
                : ''}
            </span>
          )}
        </div>
      </div>

      {/* Case Overview Banner */}
      <div
        className="glass-card"
        style={{
          marginBottom: '20px',
          borderLeft: '5px solid #ea580c',
          background: '#ffffff',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <div>
            <p style={{ fontSize: '0.82rem', fontWeight: 700, color: '#ea580c', textTransform: 'uppercase' }}>
              Assigned Scan Inspection Case
            </p>
            <h1 style={{ fontSize: '1.75rem', color: '#111827', margin: '4px 0' }}>
              {inspection.dishName || scan?.detectedFood || 'Food Item'}
            </h1>
            <p style={{ color: '#4b5563', fontSize: '0.92rem' }}>
              Scan Date:{' '}
              <strong>
                {inspection.scanDate
                  ? new Date(inspection.scanDate).toLocaleString()
                  : 'Recorded at upload'}
              </strong>{' '}
              • Complaints Linked: <strong>{inspection.complaintCount || complaints.length}</strong>
            </p>
          </div>

          {inspection.reviewQueueStatus === 'Pending Review' && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={submitting}
              onClick={() => handleSubmit('start')}
              data-testid="start-review-btn"
            >
              Move to In Review
            </button>
          )}
        </div>

        {Array.isArray(inspection.reasons) && inspection.reasons.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '14px' }}>
            {inspection.reasons.map((reason, idx) => (
              <span
                key={idx}
                style={{
                  background: '#fff7ed',
                  border: '1px solid #fed7aa',
                  color: '#9a3412',
                  borderRadius: '8px',
                  padding: '5px 10px',
                  fontSize: '0.84rem',
                  fontWeight: 600,
                }}
              >
                {reason}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Main Split Grid: Left Evidence, Right Review Form */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '20px',
          alignItems: 'start',
        }}
      >
        {/* Left Column: Photo + AI Visual Observations + Customer Feedback + Complaints */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          <div className="glass-card" style={{ background: '#ffffff' }}>
            <h3 style={{ color: '#111827', marginBottom: '12px', fontSize: '1.1rem' }}>
              Original Uploaded Photo
            </h3>
            {photoUrl ? (
              <img
                src={photoUrl}
                alt={inspection.dishName || 'Uploaded food'}
                style={{
                  width: '100%',
                  maxHeight: '300px',
                  objectFit: 'cover',
                  borderRadius: '10px',
                  border: '1px solid #fed7aa',
                }}
              />
            ) : (
              <div
                style={{
                  padding: '28px',
                  textAlign: 'center',
                  background: '#fff7ed',
                  borderRadius: '10px',
                  color: '#6b7280',
                }}
              >
                Original photo unavailable
              </div>
            )}
            <p style={{ marginTop: '10px', fontSize: '0.82rem', color: '#6b7280' }}>
              {scan?.hygieneNote || 'A photo cannot verify hygiene or detect bacteria.'}
            </p>
          </div>

          <div className="glass-card" style={{ background: '#ffffff' }}>
            <h3 style={{ color: '#111827', marginBottom: '12px', fontSize: '1.1rem' }}>
              AI Observations (Rice &amp; Chicken)
            </h3>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {riceStatus && (
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: riceStatus === 'Visible concern' ? '#fff7ed' : '#f9fafb',
                    border: `1px solid ${riceStatus === 'Visible concern' ? '#fdba74' : '#e5e7eb'}`,
                  }}
                >
                  <div style={{ fontWeight: 700, color: '#111827', fontSize: '0.92rem' }}>
                    Rice visual check — {riceStatus}
                  </div>
                  <div style={{ color: '#4b5563', fontSize: '0.88rem', marginTop: '4px' }}>
                    {riceObs || 'No additional observation text.'}
                  </div>
                </div>
              )}

              {chickenStatus && (
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '10px',
                    background: chickenStatus === 'Visible concern' ? '#fff7ed' : '#f9fafb',
                    border: `1px solid ${chickenStatus === 'Visible concern' ? '#fdba74' : '#e5e7eb'}`,
                  }}
                >
                  <div style={{ fontWeight: 700, color: '#111827', fontSize: '0.92rem' }}>
                    Chicken visual check — {chickenStatus}
                  </div>
                  <div style={{ color: '#4b5563', fontSize: '0.88rem', marginTop: '4px' }}>
                    {chickenObs || 'No additional observation text.'}
                  </div>
                </div>
              )}

              {!riceStatus && !chickenStatus && (
                <p style={{ color: '#6b7280', fontSize: '0.9rem' }}>
                  No ingredient-specific AI visual flags recorded for this photo.
                </p>
              )}
            </div>
          </div>

          <div className="glass-card" style={{ background: '#ffffff' }}>
            <h3 style={{ color: '#111827', marginBottom: '10px', fontSize: '1.1rem' }}>
              Customer Ratings &amp; Original Scan Score
            </h3>
            <p style={{ fontSize: '0.8rem', color: '#6b7280', marginBottom: '12px' }}>
              Original score formula (70% validated AI visual quality + 30% customer feedback) is preserved read-only.
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div style={{ padding: '10px', background: '#fff7ed', borderRadius: '8px', border: '1px solid #fed7aa' }}>
                <div style={{ fontSize: '0.78rem', color: '#6b7280' }}>Taste Rating</div>
                <div data-testid="inspector-customer-taste" style={{ fontWeight: 700, color: '#111827', fontSize: '1rem', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <FiStar color="#ea580c" />
                  {tasteRating ? `${tasteRating} / 5` : 'Skipped'}
                </div>
              </div>
              <div style={{ padding: '10px', background: '#fff7ed', borderRadius: '8px', border: '1px solid #fed7aa' }}>
                <div style={{ fontSize: '0.78rem', color: '#6b7280' }}>Overall Food Quality</div>
                <div data-testid="inspector-customer-overall" style={{ fontWeight: 700, color: '#111827', fontSize: '1rem', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <FiStar color="#ea580c" />
                  {overallRating ? `${overallRating} / 5` : 'Skipped'}
                </div>
              </div>
              <div style={{ padding: '10px', background: '#f9fafb', borderRadius: '8px', border: '1px solid #e5e7eb' }}>
                <div style={{ fontSize: '0.78rem', color: '#6b7280' }}>AI Visual Quality</div>
                <div style={{ fontWeight: 700, color: '#111827' }}>
                  {scan?.qualityScore !== null && scan?.qualityScore !== undefined
                    ? `${Math.round(scan.qualityScore)} / 100`
                    : 'Unavailable'}
                </div>
              </div>
              <div style={{ padding: '10px', background: '#f9fafb', borderRadius: '8px', border: '1px solid #e5e7eb' }}>
                <div style={{ fontSize: '0.78rem', color: '#6b7280' }}>Combined Score</div>
                <div style={{ fontWeight: 700, color: '#111827' }}>
                  {scan?.finalQualityScore !== null && scan?.finalQualityScore !== undefined
                    ? `${Math.round(scan.finalQualityScore)} / 100`
                    : 'Visual assessment only'}
                </div>
              </div>
            </div>
          </div>

          {complaints.length > 0 && (
            <div className="glass-card" style={{ background: '#ffffff' }}>
              <h3 style={{ color: '#111827', marginBottom: '10px', fontSize: '1.1rem' }}>
                Linked Customer Complaints ({complaints.length})
              </h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                {complaints.map((comp) => (
                  <div
                    key={comp._id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: '8px',
                      background: '#fff7ed',
                      border: '1px solid #fed7aa',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem', fontWeight: 700, color: '#9a3412' }}>
                      <span>{comp.issueCategory}</span>
                      <span>{comp.complaintId}</span>
                    </div>
                    <p style={{ color: '#374151', fontSize: '0.88rem', marginTop: '4px' }}>
                      {comp.description}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {labResult && (
            <div
              className="glass-card"
              style={{ background: '#ffffff', borderLeft: '4px solid #16a34a' }}
              data-testid="linked-bacteria-result-card"
            >
              <h3 style={{ color: '#166534', marginBottom: '8px', fontSize: '1.05rem' }}>
                Documented Bacteria / Lab Test Result
              </h3>
              <p style={{ fontSize: '0.9rem', color: '#1f2937' }}>
                <strong>{labResult.testType}:</strong> {labResult.result || labResult.measuredValue}
              </p>
              {labResult.measuredValue && (
                <p style={{ fontSize: '0.84rem', color: '#4b5563' }}>
                  Measured: {labResult.measuredValue}
                  {labResult.referenceLimit ? ` (Limit: ${labResult.referenceLimit})` : ''}
                </p>
              )}
              {(labResult.laboratory || labResult.reportReference) && (
                <p style={{ fontSize: '0.82rem', color: '#6b7280', marginTop: '4px' }}>
                  {[labResult.laboratory, labResult.reportReference].filter(Boolean).join(' • ')}
                </p>
              )}
            </div>
          )}
        </div>

        {/* Right Column: Inspector Review Form */}
        <div className="glass-card" style={{ background: '#ffffff', borderTop: '4px solid #ea580c' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
            <FiClipboard color="#ea580c" size={20} />
            <h2 style={{ fontSize: '1.3rem', color: '#111827', margin: 0 }}>
              Record Official Review
            </h2>
          </div>

          <p style={{ fontSize: '0.85rem', color: '#4b5563', marginBottom: '16px' }}>
            Your inspector finding is displayed separately to the customer without altering their ratings or AI visual observations.
          </p>

          {saveError && (
            <div
              role="alert"
              style={{
                background: '#fef2f2',
                border: '1px solid #fecaca',
                color: '#b91c1c',
                padding: '10px 12px',
                borderRadius: '8px',
                marginBottom: '14px',
                fontSize: '0.9rem',
              }}
            >
              {saveError}
            </div>
          )}

          {saveMessage && (
            <div
              style={{
                background: '#f0fdf4',
                border: '1px solid #bbf7d0',
                color: '#166534',
                padding: '10px 12px',
                borderRadius: '8px',
                marginBottom: '14px',
                fontSize: '0.9rem',
                fontWeight: 600,
              }}
            >
              <FiCheckCircle style={{ verticalAlign: 'middle', marginRight: '6px' }} />
              {saveMessage}
            </div>
          )}

          <div className="form-group">
            <label>Inspection Type</label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', marginTop: '6px' }}>
              {['Photo review', 'On-site inspection'].map((modeOption) => {
                const selected = inspectionMode === modeOption;
                return (
                  <button
                    key={modeOption}
                    type="button"
                    data-testid={`mode-${modeOption === 'Photo review' ? 'photo' : 'onsite'}`}
                    onClick={() => setInspectionMode(modeOption)}
                    style={{
                      padding: '10px 12px',
                      borderRadius: '8px',
                      cursor: 'pointer',
                      fontWeight: 600,
                      fontSize: '0.9rem',
                      background: selected ? '#ea580c' : '#fff7ed',
                      color: selected ? '#ffffff' : '#9a3412',
                      border: `1.5px solid ${selected ? '#ea580c' : '#fdba74'}`,
                    }}
                  >
                    {modeOption}
                  </button>
                );
              })}
            </div>
            <p style={{ fontSize: '0.8rem', color: '#6b7280', marginTop: '6px' }}>
              {inspectionMode === 'Photo review'
                ? 'Photo reviews report only visible concerns from the uploaded image.'
                : 'On-site inspections must describe conditions actually observed at the premises.'}
            </p>
          </div>

          <div style={{ marginBottom: '14px', padding: '10px 12px', background: '#fff7ed', borderRadius: '8px', border: '1px solid #fed7aa' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 600, color: '#9a3412', fontSize: '0.9rem' }}>
              <input
                type="checkbox"
                checked={flaggedForOnSite}
                onChange={(e) => setFlaggedForOnSite(e.target.checked)}
              />
              <FiAlertTriangle /> Flag for on-site hygiene check (e.g., suspected foreign object)
            </label>
          </div>

          <div className="form-group">
            <label>Finding (Visible to customer once Completed)</label>
            <textarea
              className="input-field"
              rows="2"
              value={finding}
              onChange={(e) => setFinding(e.target.value)}
              placeholder={
                inspectionMode === 'Photo review'
                  ? 'e.g., Suspected dark foreign particle visible in rice layer; requires physical verification.'
                  : 'e.g., On-site kitchen check confirmed improper open rice storage near waste bin.'
              }
              data-testid="inspection-finding-input"
            />
          </div>

          <div className="form-group">
            <label>Supporting Observation</label>
            <textarea
              className="input-field"
              rows="2"
              value={supportingObservation}
              onChange={(e) => setSupportingObservation(e.target.value)}
              placeholder="Specific visual detail or direct on-site observation supporting this finding..."
              data-testid="inspection-observation-input"
            />
          </div>

          <div className="form-group">
            <label>Follow-up Action (Visible to customer once Completed)</label>
            <textarea
              className="input-field"
              rows="2"
              value={followUpAction}
              onChange={(e) => setFollowUpAction(e.target.value)}
              placeholder="e.g., Scheduled on-site kitchen inspection and vendor sorting check within 48 hours."
              data-testid="inspection-followup-input"
            />
          </div>

          <div className="form-group">
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <FiLock size={14} color="#ea580c" />
              Internal Inspector Notes (Private — never shown to customer)
            </label>
            <textarea
              className="input-field"
              rows="2"
              value={internalNotes}
              onChange={(e) => setInternalNotes(e.target.value)}
              placeholder="Private escalation notes, officer follow-up remarks, or evidence log..."
              data-testid="inspection-internal-notes-input"
            />
          </div>

          {/* Optional Documented Lab / Bacteria Test Link */}
          <div style={{ marginBottom: '16px', padding: '12px', background: '#f9fafb', borderRadius: '8px', border: '1px solid #e5e7eb' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 600, color: '#1f2937', fontSize: '0.88rem' }}>
              <input
                type="checkbox"
                checked={attachLabResult}
                onChange={(e) => setAttachLabResult(e.target.checked)}
              />
              Link documented bacteria / laboratory test result
            </label>
            <p style={{ fontSize: '0.78rem', color: '#6b7280', marginTop: '4px' }}>
              Leave unchecked if no laboratory bacteria test has been conducted.
            </p>

            {attachLabResult && (
              <div style={{ marginTop: '10px', display: 'grid', gap: '8px' }}>
                <input
                  type="text"
                  className="input-field"
                  placeholder="Test type (e.g., Total Plate Count)"
                  value={labTestType}
                  onChange={(e) => setLabTestType(e.target.value)}
                />
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                  <input
                    type="text"
                    className="input-field"
                    placeholder="Result (e.g., Within limit / Elevated)"
                    value={labResultText}
                    onChange={(e) => setLabResultText(e.target.value)}
                  />
                  <input
                    type="text"
                    className="input-field"
                    placeholder="Measured value (e.g., < 10 CFU/g)"
                    value={labMeasuredValue}
                    onChange={(e) => setLabMeasuredValue(e.target.value)}
                  />
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                  <input
                    type="text"
                    className="input-field"
                    placeholder="Reference limit"
                    value={labReferenceLimit}
                    onChange={(e) => setLabReferenceLimit(e.target.value)}
                  />
                  <input
                    type="text"
                    className="input-field"
                    placeholder="Laboratory / Report Ref"
                    value={labReportRef || labName}
                    onChange={(e) => {
                      setLabReportRef(e.target.value);
                      setLabName(e.target.value);
                    }}
                  />
                </div>
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={submitting}
              onClick={() => handleSubmit('start')}
            >
              Save In Review
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={submitting}
              onClick={() => handleSubmit('complete')}
              style={{ flex: 1 }}
              data-testid="complete-review-btn"
            >
              <FiShield style={{ marginRight: '6px' }} />
              {submitting ? 'Saving...' : 'Complete Review'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ScanInspectionDetail;
