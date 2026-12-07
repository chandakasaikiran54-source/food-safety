import React, { useState, useRef } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import api from '../utils/api';
import { getAuthErrorMessage } from '../utils/authErrors';

const ForgotPassword = () => {
  const [searchParams] = useSearchParams();
  const initialToken = searchParams.get('token') || '';

  const [email, setEmail] = useState('');
  const [token, setToken] = useState(initialToken);
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [mode, setMode] = useState(initialToken ? 'reset' : 'request');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const navigate = useNavigate();

  const handleRequestReset = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    submittingRef.current = true;
    setError('');
    setMessage('');
    setSubmitting(true);
    try {
      const res = await api.post('/auth/forgot-password', { email });
      setMessage(res.data?.message || 'Password recovery request processed.');
    } catch (err) {
      setError(getAuthErrorMessage(err, 'Unable to submit recovery request.'));
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    setError('');
    setMessage('');

    if (password !== confirmPassword) {
      setError('Passwords do not match');
      return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    try {
      const res = await api.post('/auth/reset-password', { token, password });
      navigate('/login', {
        state: {
          successMessage: res.data?.message || 'Password reset successful. Please log in.',
        },
      });
    } catch (err) {
      setError(getAuthErrorMessage(err, 'Password reset failed.'));
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="animate-fade-in" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '80vh', padding: '20px' }}>
      <div className="glass-card" style={{ width: '100%', maxWidth: '440px' }}>
        <h2 className="text-center mb-4">Password Recovery</h2>
        <div style={{ display: 'flex', gap: '8px', marginBottom: '18px' }}>
          <button
            type="button"
            className={`btn ${mode === 'request' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ flex: 1, padding: '8px 12px', fontSize: '0.9rem' }}
            onClick={() => { setMode('request'); setError(''); setMessage(''); }}
          >
            Request Recovery
          </button>
          <button
            type="button"
            className={`btn ${mode === 'reset' ? 'btn-primary' : 'btn-secondary'}`}
            style={{ flex: 1, padding: '8px 12px', fontSize: '0.9rem' }}
            onClick={() => { setMode('reset'); setError(''); setMessage(''); }}
          >
            Use Reset Token
          </button>
        </div>

        {error && <div className="text-error mb-4 text-center">{error}</div>}
        {message && (
          <div className="mb-4 text-center" style={{ color: 'var(--secondary-color)', fontSize: '0.9rem', lineHeight: 1.5 }}>
            {message}
          </div>
        )}

        {mode === 'request' ? (
          <form onSubmit={handleRequestReset}>
            <div className="form-group">
              <label>Registered Email</label>
              <input
                type="email"
                className="input-field"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary w-full mt-4" disabled={submitting}>
              {submitting ? 'Submitting...' : 'Request Recovery'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleResetPassword}>
            <div className="form-group">
              <label>Recovery Token</label>
              <input
                type="text"
                className="input-field"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label>New Password</label>
              <input
                type="password"
                className="input-field"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label>Confirm New Password</label>
              <input
                type="password"
                className="input-field"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary w-full mt-4" disabled={submitting}>
              {submitting ? 'Resetting...' : 'Reset Password'}
            </button>
          </form>
        )}

        <p className="text-center mt-4 text-sm">
          Remembered your password? <Link to="/login" style={{ color: 'var(--primary-color)' }}>Return to Login</Link>
        </p>
      </div>
    </div>
  );
};

export default ForgotPassword;
