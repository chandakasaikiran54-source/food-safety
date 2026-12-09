import React, { useState, useContext, useRef } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { getAuthErrorMessage } from '../utils/authErrors';

const Login = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const { login } = useContext(AuthContext);
  const navigate = useNavigate();
  const location = useLocation();
  const successMessage = location.state?.successMessage || '';

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    submittingRef.current = true;
    setError('');
    setSubmitting(true);
    try {
      const loggedInUser = await login(email, password);
      if (loggedInUser) {
        const isInspector =
          (loggedInUser.role === 'officer' || loggedInUser.role === 'admin') &&
          Boolean(loggedInUser.officerId);
        navigate(isInspector ? '/inspector-dashboard' : '/scan');
      } else {
        setError('Invalid credentials');
      }
    } catch (err) {
      setError(getAuthErrorMessage(err, 'Login failed'));
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="animate-fade-in" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '80vh', padding: '20px' }}>
      <div className="glass-card" style={{ width: '100%', maxWidth: '420px', borderTop: '4px solid var(--primary-color)' }}>
        <div className="text-center mb-4">
          <span style={{ display: 'inline-block', padding: '4px 12px', borderRadius: '999px', background: '#fff7ed', color: '#ea580c', fontSize: '0.78rem', fontWeight: 700, border: '1px solid #fed7aa', marginBottom: '8px' }}>
            FoodSafe AI
          </span>
          <h2 style={{ color: '#111827', margin: 0 }}>Sign In</h2>
        </div>
        {successMessage && !error && (
          <div className="mb-4 text-center" style={{ color: 'var(--secondary-color)', fontSize: '0.9rem' }}>
            {successMessage}
          </div>
        )}
        {error && <div className="text-error mb-4 text-center">{error}</div>}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Email</label>
            <input 
              type="email" 
              className="input-field" 
              value={email} 
              onChange={(e) => setEmail(e.target.value)} 
              required 
            />
          </div>
          <div className="form-group">
            <label>Password</label>
            <input 
              type="password" 
              className="input-field" 
              value={password} 
              onChange={(e) => setPassword(e.target.value)} 
              required 
            />
          </div>
          <button type="submit" className="btn btn-primary w-full mt-4" disabled={submitting}>
            {submitting ? 'Signing in...' : 'Login'}
          </button>
        </form>
        <p className="text-center mt-4 text-sm">
          <Link to="/forgot-password" style={{ color: 'var(--primary-color)' }}>Forgot password?</Link>
        </p>
        <p className="text-center mt-4 text-sm">
          Don't have an account? <Link to="/register" style={{ color: 'var(--primary-color)' }}>Register</Link>
        </p>
      </div>
    </div>
  );
};

export default Login;
