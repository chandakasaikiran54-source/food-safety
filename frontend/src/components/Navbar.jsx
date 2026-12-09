import React, { useContext, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { FiMenu, FiX, FiShield } from 'react-icons/fi';

const Navbar = () => {
  const { user, logout } = useContext(AuthContext);
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate('/login');
    setMobileMenuOpen(false);
  };

  const isVerifiedInspector =
    Boolean(user && (user.role === 'officer' || user.role === 'admin') && user.officerId);

  return (
    <nav className="navbar">
      <Link to={user ? (isVerifiedInspector ? '/inspector-dashboard' : '/scan') : '/login'} className="nav-brand">
        <FiShield style={{ color: 'var(--primary-color)' }} />
        <span>FoodSafe <span style={{ color: 'var(--primary-color)' }}>AI</span></span>
      </Link>
      
      <button className="mobile-menu-btn" onClick={() => setMobileMenuOpen(!mobileMenuOpen)}>
        {mobileMenuOpen ? <FiX /> : <FiMenu />}
      </button>

      <div className={`nav-links ${mobileMenuOpen ? 'mobile-active' : ''}`}>
        {user ? (
          <>
            {isVerifiedInspector ? (
              <>
                <Link to="/inspector-dashboard" className="nav-link" style={{ color: 'var(--accent-color)', fontWeight: 700 }} onClick={() => setMobileMenuOpen(false)}>Inspector Dashboard</Link>
                <Link to="/restaurants/search" className="nav-link" onClick={() => setMobileMenuOpen(false)}>Restaurants</Link>
              </>
            ) : null}
            <Link to="/scan" className="nav-link" onClick={() => setMobileMenuOpen(false)}>Scan Food</Link>
            <Link to="/food-identification" className="nav-link" onClick={() => setMobileMenuOpen(false)}>Biryani Identifier</Link>
            <Link to="/history" className="nav-link" onClick={() => setMobileMenuOpen(false)}>History</Link>
            <button className="btn btn-secondary" onClick={handleLogout}>Logout</button>
          </>
        ) : (
          <>
            <Link to="/food-identification" className="nav-link" onClick={() => setMobileMenuOpen(false)}>Biryani Identifier</Link>
            <Link to="/login" className="nav-link" onClick={() => setMobileMenuOpen(false)}>Login</Link>
            <Link to="/register" className="btn btn-primary" onClick={() => setMobileMenuOpen(false)}>Register</Link>
          </>
        )}
      </div>
    </nav>
  );
};

export default Navbar;
