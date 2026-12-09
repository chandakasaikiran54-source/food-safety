import React, { useState, useContext, useRef } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { FiShield } from 'react-icons/fi';
import { getAuthErrorMessage } from '../utils/authErrors';

const OfficerLogin = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const { login, logout } = useContext(AuthContext);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    submittingRef.current = true;
    setError('');
    setSubmitting(true);
    try {
      const user = await login(email, password);
      if (user) {
        if ((user.role === 'officer' || user.role === 'admin') && user.officerId) {
          navigate('/inspector-dashboard');
        } else if (user.role === 'officer' || user.role === 'admin') {
          navigate('/officer-verification');
        } else {
          // Log them out because they logged into the wrong portal
          logout();
          setError('Access Denied. You do not have verified Food Inspector privileges.');
        }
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
    <div className="animate-fade-in" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '80vh' }}>
      <div className="glass-card" style={{ width: '100%', maxWidth: '400px', borderTop: '4px solid var(--accent-color)' }}>
        <div style={{ textAlign: 'center', marginBottom: '16px' }}>
            <FiShield size={48} color="var(--accent-color)" />
        </div>
        <h2 className="text-center mb-4" style={{ color: 'var(--accent-color)' }}>Food Inspector Login</h2>
        <p className="text-center mb-6" style={{ fontSize: '0.9rem', color: '#4b5563' }}>Authorized personnel only</p>
        
        {error && <div className="text-error mb-4 text-center">{error}</div>}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Official Officer ID / Email</label>
            <input 
              type="text" 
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
          <button type="submit" className="btn btn-secondary w-full mt-4" disabled={submitting} style={{ borderColor: 'var(--accent-color)', color: 'var(--accent-color)' }}>
            {submitting ? 'Signing in...' : 'Access Secure Portal'}
          </button>
        </form>
        <p className="text-center mt-6 text-sm">
          <Link to="/login" style={{ color: 'var(--primary-color)' }}>&larr; Return to User Login</Link>
        </p>
      </div>
    </div>
  );
};

export default OfficerLogin;
