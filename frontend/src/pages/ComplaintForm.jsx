import React, { useRef, useState } from 'react';
import { useSearchParams, useNavigate, Link } from 'react-router-dom';
import api from '../utils/api';

const ComplaintForm = () => {
  const [searchParams] = useSearchParams();
  const scanId = searchParams.get('scanId');
  const dishName = searchParams.get('dish');
  const restaurantId = searchParams.get('restaurantId');
  const restaurantName = searchParams.get('restaurantName');

  const [issueCategory, setIssueCategory] = useState(
    scanId ? 'Suspected foreign object in rice' : 'Poor Hygiene'
  );
  const [description, setDescription] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');
  const submittingRef = useRef(false);

  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    if (!scanId && !restaurantId) {
      return setError('No food scan or restaurant selected for this report.');
    }

    submittingRef.current = true;
    setLoading(true);
    setError('');
    setSuccessMsg('');

    try {
      const payload = {
        issueCategory,
        description,
        ...(scanId ? { scanId } : {}),
        ...(restaurantId ? { restaurantId } : {}),
      };
      const res = await api.post('/complaints', payload);
      if (res.data?.success) {
        const refId = res.data?.data?.complaintId || 'Submitted';
        setSuccessMsg(
          `Concern submitted (${refId}). Review status: ${
            res.data?.inspectorReviewStatus || 'Pending Review'
          }.`
        );
        setTimeout(() => {
          if (scanId) {
            navigate(`/result/${scanId}`);
          } else {
            navigate(-1);
          }
        }, 700);
      }
    } catch (err) {
      setError(err.response?.data?.message || 'Failed to submit complaint.');
    } finally {
      submittingRef.current = false;
      setLoading(false);
    }
  };

  return (
    <div className="animate-fade-in" style={{ padding: '36px 5%', maxWidth: '680px', margin: '0 auto' }}>
      <div className="glass-card" style={{ background: '#ffffff', borderTop: '4px solid #ea580c' }}>
        <h2 className="text-center mb-2" style={{ color: '#ea580c' }}>
          Report Food Safety Concern
        </h2>
        <p className="text-center mb-6" style={{ color: '#4b5563', fontSize: '0.95rem' }}>
          For:{' '}
          <strong style={{ color: '#111827' }}>
            {dishName || restaurantName || (scanId ? 'Food Scan' : 'Selected Restaurant')}
          </strong>
        </p>

        {error && (
          <div
            role="alert"
            className="text-error text-center mb-4 p-3"
            style={{ background: '#fef2f2', border: '1px solid #fecaca', borderRadius: '8px' }}
          >
            {error}
          </div>
        )}
        {successMsg && (
          <div
            data-testid="complaint-success-msg"
            className="text-center mb-4 p-3"
            style={{
              color: '#166534',
              background: '#f0fdf4',
              border: '1px solid #bbf7d0',
              borderRadius: '8px',
              fontWeight: 'bold',
            }}
          >
            {successMsg}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Issue Category</label>
            <select
              className="input-field"
              value={issueCategory}
              onChange={(e) => setIssueCategory(e.target.value)}
              data-testid="complaint-category-select"
            >
              <option value="Suspected foreign object in rice">
                Suspected foreign object in rice
              </option>
              <option value="Suspected Spoiled Food">Suspected Spoiled Food</option>
              <option value="Excessive charring / burnt food">
                Excessive charring / burnt food
              </option>
              <option value="Poor Hygiene">Poor Hygiene</option>
              <option value="Suspected Adulteration">Suspected Adulteration</option>
              <option value="Insects/Pests">Insects/Pests</option>
              <option value="Poor Storage">Poor Storage</option>
              <option value="Other">Other</option>
            </select>
          </div>

          <div className="form-group">
            <label>Description of Issue</label>
            <textarea
              className="input-field"
              rows="4"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              required
              placeholder="Describe what you observed in the dish or packaging..."
              data-testid="complaint-description-input"
            />
          </div>

          <p style={{ fontSize: '0.82rem', color: '#6b7280', marginBottom: '16px' }}>
            Submitting links your report directly to this scan in the inspector review queue so an inspector can review the original photo and record findings.
          </p>

          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            {scanId && (
              <Link to={`/result/${scanId}`} className="btn btn-secondary">
                Back to Scan Result
              </Link>
            )}
            <button
              type="submit"
              className="btn btn-primary"
              disabled={loading}
              style={{ flex: 1 }}
              data-testid="submit-complaint-btn"
            >
              {loading ? 'Submitting...' : 'Submit Concern for Review'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default ComplaintForm;
