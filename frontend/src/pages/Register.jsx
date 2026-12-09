import React, { useState, useContext, useRef } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { getAuthErrorMessage } from '../utils/authErrors';

const Register = () => {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [duplicateEmail, setDuplicateEmail] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const { register } = useContext(AuthContext);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return;
    setError('');
    setDuplicateEmail(false);

    if (password !== confirmPassword) {
      return setError('Passwords do not match');
    }

    submittingRef.current = true;
    setSubmitting(true);
    try {
      const result = await register(name, email, password);
      if (result?.authenticated) {
        navigate('/dashboard');
      } else {
        navigate('/login', {
          state: { successMessage: result?.message || 'Account created. Please log in.' },
        });
      }
    } catch (err) {
      const code = err?.response?.data?.errorCode || err?.response?.data?.code;
      const msg = getAuthErrorMessage(err, 'Registration failed');
      setDuplicateEmail(code === 'EMAIL_EXISTS' || /email already exists/i.test(msg));
      setError(msg);
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="animate-fade-in" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '80vh', padding: '20px' }}>
      <div className="glass-card" style={{ width: '100%', maxWidth: '420px', borderTop: '4px solid var(--primary-color)' }}>
        <h2 className="text-center mb-4" style={{ color: '#111827' }}>Register</h2>
        {error && (
          <div role="alert" className="text-error mb-4 text-center">
            <div>{error}</div>
            {duplicateEmail && (
              <div className="text-sm" style={{ marginTop: '6px', color: '#4b5563' }}>
                <Link to="/login" style={{ color: 'var(--primary-color)', textDecoration: 'underline' }}>Log in</Link>
                {' or '}
                <Link to="/forgot-password" style={{ color: 'var(--primary-color)', textDecoration: 'underline' }}>recover password</Link>
              </div>
            )}
          </div>
        )}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Full Name</label>
            <input 
              type="text" 
              className="input-field" 
              value={name} 
              onChange={(e) => setName(e.target.value)} 
              required 
            />
          </div>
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
          <div className="form-group">
            <label>Confirm Password</label>
            <input 
              type="password" 
              className="input-field" 
              value={confirmPassword} 
              onChange={(e) => setConfirmPassword(e.target.value)} 
              required 
            />
          </div>
          <button type="submit" className="btn btn-primary w-full mt-4" disabled={submitting}>
            {submitting ? 'Creating account...' : 'Register'}
          </button>
        </form>
        <p className="text-center mt-4 text-sm">
          Already have an account? <Link to="/login" style={{ color: 'var(--primary-color)' }}>Login</Link>
        </p>
      </div>
    </div>
  );
};

export default Register;
