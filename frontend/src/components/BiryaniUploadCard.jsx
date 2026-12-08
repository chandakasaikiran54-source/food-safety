import React, { useState, useRef, useEffect } from 'react';
import { FiUpload, FiRefreshCw, FiCheckCircle, FiAlertCircle, FiCpu, FiInfo } from 'react-icons/fi';
import api from '../utils/api';

const ALLOWED_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp'];
const ALLOWED_MIME_TYPES = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/webp']);
const MAX_FILE_BYTES = 10 * 1024 * 1024;

function isAllowedImageFile(file) {
  const name = (file.name || '').toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext));
  const hasAllowedMime = file.type ? ALLOWED_MIME_TYPES.has(file.type.toLowerCase()) : false;
  return hasAllowedExt || hasAllowedMime;
}

const BiryaniUploadCard = ({ compact = false }) => {
  const [selectedFile, setSelectedFile] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const fileInputRef = useRef(null);
  const submittingRef = useRef(false);

  useEffect(() => {
    return () => {
      if (imagePreview) {
        URL.revokeObjectURL(imagePreview);
      }
    };
  }, [imagePreview]);

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size === 0) {
      setSelectedFile(null);
      setImagePreview(null);
      setResult(null);
      setError('Selected file is empty. Please upload a valid JPG, PNG, or WEBP food photo.');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    if (file.size > MAX_FILE_BYTES) {
      setSelectedFile(null);
      setImagePreview(null);
      setResult(null);
      setError('Image size exceeds the 10 MB limit.');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    if (!isAllowedImageFile(file)) {
      setSelectedFile(null);
      setImagePreview(null);
      setResult(null);
      setError('Invalid file format. Please upload a JPG, PNG, or WEBP food image.');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    setSelectedFile(file);
    setImagePreview(URL.createObjectURL(file));
    setResult(null);
    setError('');
  };

  const handleIdentify = async (e) => {
    e.preventDefault();
    if (submittingRef.current || loading) return;
    if (!selectedFile) {
      setError('Please select or capture a food photo first.');
      return;
    }

    submittingRef.current = true;
    setLoading(true);
    setError('');
    setResult(null);

    const formData = new FormData();
    formData.append('image', selectedFile);

    try {
      const response = await api.post('/biryani/predict', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      if (!response.data || response.data.success === false) {
        setError(response.data?.message || 'Prediction service did not return a valid result.');
        return;
      }
      if (response.data.isFood === false) {
        setResult(response.data);
        return;
      }
      if (!response.data.prediction) {
        setError(response.data?.message || 'Prediction service did not return a valid result.');
        return;
      }
      setResult(response.data);
    } catch (err) {
      const serverMessage = err.response?.data?.message;
      const status = err.response?.status;
      if (serverMessage) {
        setError(serverMessage);
      } else if (status === 503) {
        setError('Biryani classification model is currently unavailable.');
      } else {
        setError('Unable to reach the classification service. Please try again.');
      }
    } finally {
      submittingRef.current = false;
      setLoading(false);
    }
  };

  const handleReset = () => {
    setSelectedFile(null);
    setImagePreview(null);
    setResult(null);
    setError('');
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const isBiryani = result?.prediction === 'Biryani' || result?.is_biryani === true;
  const rawScore = result?.biryani_score ?? result?.score;

  return (
    <div
      className="glass-card"
      style={{
        maxWidth: compact ? '760px' : '860px',
        margin: '0 auto',
        padding: compact ? '28px' : '32px',
        border: '1px solid rgba(59, 130, 246, 0.25)',
      }}
    >
      <div className="text-center mb-4">
        <span
          style={{
            display: 'inline-block',
            padding: '4px 12px',
            borderRadius: '999px',
            fontSize: '0.78rem',
            fontWeight: 700,
            letterSpacing: '0.04em',
            textTransform: 'uppercase',
            background: 'rgba(59, 130, 246, 0.16)',
            color: '#93c5fd',
            marginBottom: '12px',
          }}
        >
          MobileNetV2 TFLite Dish Classifier
        </span>
        <h2 style={{ fontSize: compact ? '1.75rem' : '2rem', fontWeight: 800, marginBottom: '8px' }}>
          Biryani vs. Other Food Identifier
        </h2>
        <p style={{ color: '#cbd5e1', fontSize: '0.96rem', maxWidth: '600px', margin: '0 auto' }}>
          Upload a food photo from your phone or computer to classify whether the dish is{' '}
          <strong>Biryani</strong> or <strong>Other Food</strong>.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          data-testid="upload-error"
          style={{
            backgroundColor: 'rgba(239, 68, 68, 0.14)',
            color: '#fecaca',
            padding: '14px 16px',
            borderRadius: '10px',
            marginBottom: '20px',
            border: '1px solid rgba(239, 68, 68, 0.5)',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            fontSize: '0.95rem',
          }}
        >
          <FiAlertCircle size={20} style={{ color: '#f87171', flexShrink: 0 }} />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleIdentify}>
        <div
          onClick={() => fileInputRef.current && fileInputRef.current.click()}
          style={{
            border: '2px dashed rgba(148, 163, 184, 0.45)',
            borderRadius: '12px',
            padding: '28px 20px',
            textAlign: 'center',
            backgroundColor: 'rgba(15, 23, 42, 0.55)',
            cursor: 'pointer',
            marginBottom: '20px',
          }}
        >
          <input
            type="file"
            ref={fileInputRef}
            onChange={handleFileChange}
            accept="image/jpeg,image/png,image/webp"
            data-testid="food-file-input"
            style={{ display: 'none' }}
          />
          {imagePreview ? (
            <div>
              <img
                src={imagePreview}
                alt="Selected food preview"
                style={{
                  maxHeight: '280px',
                  maxWidth: '100%',
                  borderRadius: '10px',
                  objectFit: 'contain',
                  border: '1px solid rgba(255, 255, 255, 0.12)',
                }}
              />
              <p style={{ marginTop: '10px', fontSize: '0.85rem', color: '#94a3b8' }}>
                {selectedFile?.name} — Click to choose a different photo
              </p>
            </div>
          ) : (
            <div>
              <FiUpload size={36} style={{ color: '#60a5fa', marginBottom: '12px' }} />
              <p style={{ fontWeight: 600, color: '#f1f5f9', marginBottom: '6px' }}>
                Tap or click to upload a food photo
              </p>
              <p style={{ fontSize: '0.85rem', color: '#94a3b8' }}>
                Supports JPG, PNG, and WEBP up to 10 MB
              </p>
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: '12px', justifyContent: 'center', flexWrap: 'wrap' }}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading}
            data-testid="predict-submit-btn"
            style={{
              minWidth: '185px',
              gap: '8px',
              opacity: loading || !selectedFile ? 0.65 : 1,
            }}
          >
            {loading ? (
              <>
                <FiRefreshCw className="spin" /> Analyzing Photo...
              </>
            ) : (
              'Identify Dish'
            )}
          </button>

          {(selectedFile || result || error) && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleReset}
              disabled={loading}
            >
              Reset
            </button>
          )}
        </div>
      </form>

      {result && result.isFood === false && (
        <div
          data-testid="stage1-rejection"
          role="status"
          style={{
            marginTop: '24px',
            padding: '22px',
            borderRadius: '12px',
            backgroundColor: result.status === 'NOT_FOOD' ? 'rgba(127, 29, 29, 0.25)' : 'rgba(120, 53, 15, 0.25)',
            border: `1px solid ${result.status === 'NOT_FOOD' ? 'rgba(239, 68, 68, 0.55)' : 'rgba(245, 158, 11, 0.55)'}`,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '10px' }}>
            <FiAlertCircle
              size={28}
              style={{ color: result.status === 'NOT_FOOD' ? '#f87171' : '#fbbf24', flexShrink: 0 }}
            />
            <div>
              <span style={{ fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.05em', color: '#94a3b8', display: 'block' }}>
                Stage 1 Gatekeeper ({result.status || 'REJECTED'})
              </span>
              <h3
                data-testid="rejection-message"
                style={{ margin: 0, fontSize: '1.25rem', fontWeight: 700, color: result.status === 'NOT_FOOD' ? '#fecaca' : '#fde68a' }}
              >
                {result.message}
              </h3>
            </div>
          </div>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.9rem', lineHeight: 1.5 }}>
            Stage 2 dish classification and nutritional/quality assessments were stopped because Stage 1 food validation did not confirm a clear food image.
          </p>
        </div>
      )}

      {result && result.isFood !== false && (
        <div
          data-testid="prediction-result"
          style={{
            marginTop: '24px',
            padding: '22px',
            borderRadius: '12px',
            backgroundColor: 'rgba(15, 23, 42, 0.78)',
            border: `1px solid ${isBiryani ? 'rgba(16, 185, 129, 0.45)' : 'rgba(59, 130, 246, 0.45)'}`,
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '12px',
              flexWrap: 'wrap',
              marginBottom: '18px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <FiCheckCircle
                size={28}
                style={{ color: isBiryani ? '#10b981' : '#60a5fa', flexShrink: 0 }}
              />
              <div>
                <span
                  style={{
                    fontSize: '0.75rem',
                    textTransform: 'uppercase',
                    letterSpacing: '0.05em',
                    color: '#94a3b8',
                    display: 'block',
                  }}
                >
                  Prediction
                </span>
                <h3
                  data-testid="prediction-label"
                  style={{
                    margin: 0,
                    fontSize: '1.6rem',
                    fontWeight: 800,
                    color: isBiryani ? '#34d399' : '#93c5fd',
                  }}
                >
                  {result.prediction}
                </h3>
              </div>
            </div>

            <div
              style={{
                padding: '8px 14px',
                borderRadius: '999px',
                fontWeight: 700,
                fontSize: '0.9rem',
                background: isBiryani ? 'rgba(16, 185, 129, 0.16)' : 'rgba(59, 130, 246, 0.16)',
                color: isBiryani ? '#6ee7b7' : '#bfdbfe',
              }}
            >
              Model Score: {typeof rawScore === 'number' ? rawScore.toFixed(6) : 'N/A'}
            </div>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
              gap: '12px',
              marginBottom: '16px',
            }}
          >
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '8px',
                background: 'rgba(255, 255, 255, 0.04)',
                border: '1px solid rgba(255, 255, 255, 0.08)',
              }}
            >
              <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>
                Biryani Score
              </span>
              <strong data-testid="prediction-score" style={{ fontSize: '1.15rem', color: '#f8fafc' }}>
                {typeof rawScore === 'number'
                  ? `${rawScore.toFixed(6)} (${(rawScore * 100).toFixed(2)}%)`
                  : 'N/A'}
              </strong>
            </div>

            <div
              style={{
                padding: '12px 14px',
                borderRadius: '8px',
                background: 'rgba(255, 255, 255, 0.04)',
                border: '1px solid rgba(255, 255, 255, 0.08)',
              }}
            >
              <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>
                Decision Threshold
              </span>
              <strong style={{ fontSize: '1.15rem', color: '#f8fafc' }}>
                {typeof result.decision_threshold === 'number'
                  ? result.decision_threshold.toFixed(3)
                  : 'N/A'}
              </strong>
            </div>

            <div
              style={{
                padding: '12px 14px',
                borderRadius: '8px',
                background: 'rgba(255, 255, 255, 0.04)',
                border: '1px solid rgba(255, 255, 255, 0.08)',
              }}
            >
              <span style={{ fontSize: '0.75rem', color: '#94a3b8', display: 'block', textTransform: 'uppercase' }}>
                Model Runtime
              </span>
              <strong style={{ fontSize: '0.95rem', color: '#cbd5e1', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <FiCpu /> {result.model_info?.checkpoint || 'biryani_classifier.tflite'}
              </strong>
            </div>
          </div>

          <div
            style={{
              padding: '10px 12px',
              borderRadius: '8px',
              background: 'rgba(255, 255, 255, 0.03)',
              color: '#94a3b8',
              fontSize: '0.84rem',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '8px',
              lineHeight: 1.5,
            }}
          >
            <FiInfo style={{ marginTop: '2px', flexShrink: 0 }} />
            <span>
              Dish recognition only (<strong>Biryani</strong> vs. <strong>Other Food</strong>).
              Visual dish predictions do not measure or confirm microbiological or chemical food safety.
            </span>
          </div>
        </div>
      )}
    </div>
  );
};

export default BiryaniUploadCard;
