import React, { useContext, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { FiCamera } from 'react-icons/fi';
import api from '../utils/api';

const Dashboard = () => {
  const { user } = useContext(AuthContext);
  const [scans, setScans] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchScans = async () => {
      try {
        const res = await api.get('/scans');
        setScans(res.data.data);
      } catch (err) {
        console.error(err);
      }
      setLoading(false);
    };
    fetchScans();
  }, []);

  const getScoreColor = (score) => {
    if (typeof score !== 'number') return 'var(--primary-color)';
    if (score >= 80) return 'var(--score-excellent)';
    if (score >= 60) return 'var(--score-good)';
    if (score >= 40) return 'var(--score-poor)';
    return 'var(--score-high-concern)';
  };

  const totalScans = scans.length;
  const scoredScans = scans.filter(s => typeof s.score === 'number');
  const avgScore = scoredScans.length > 0 ? (scoredScans.reduce((acc, curr) => acc + curr.score, 0) / scoredScans.length).toFixed(0) : 'N/A';
  const highConcern = scoredScans.filter(s => s.score < 40).length;

  return (
    <div className="animate-fade-in" style={{ padding: '40px 5%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px', flexWrap: 'wrap', gap: '16px' }}>
        <h2 style={{ fontSize: '2rem' }}>Welcome, {user?.name}</h2>
        {user?.role === 'user' && (
          <Link to="/officer-verification" style={{ color: 'var(--primary-color)', textDecoration: 'none', borderBottom: '1px solid var(--primary-color)' }}>
            Are you a Food Safety Officer? Verify Identity
          </Link>
        )}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '24px', marginBottom: '32px' }}>
        <div className="glass-card text-center" style={{ padding: '32px', borderTop: '4px solid var(--primary-color)' }}>
          <h3 style={{ fontSize: '1.4rem', marginBottom: '12px', color: '#111827' }}>Capture Picture</h3>
          <p style={{ color: '#4b5563', marginBottom: '20px' }}>Get an AI visual food quality &amp; dish analysis.</p>
          <Link to="/scan" className="btn btn-primary" style={{ padding: '14px 28px', fontSize: '1.1rem' }}>
            <FiCamera style={{ marginRight: '8px' }} /> Scan Food
          </Link>
        </div>
        <div className="glass-card text-center" style={{ padding: '32px', borderTop: '4px solid var(--primary-color)' }}>
          <h3 style={{ fontSize: '1.4rem', marginBottom: '12px', color: '#111827' }}>Check Restaurant</h3>
          <p style={{ color: '#4b5563', marginBottom: '20px' }}>View public inspection records for local restaurants.</p>
          <Link to="/restaurants/search" className="btn btn-secondary" style={{ padding: '14px 28px', fontSize: '1.1rem' }}>
            Check Restaurant
          </Link>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '24px', marginBottom: '32px' }}>
        <div className="glass-card text-center">
          <h4 style={{ color: '#4b5563' }}>Total Scans</h4>
          <p style={{ fontSize: '2rem', fontWeight: 'bold', color: '#111827' }}>{totalScans}</p>
        </div>
        <div className="glass-card text-center">
          <h4 style={{ color: '#4b5563' }}>Avg Quality Score</h4>
          <p style={{ fontSize: '2rem', fontWeight: 'bold', color: getScoreColor(avgScore) }}>{avgScore === 'N/A' ? 'N/A' : `${avgScore}/100`}</p>
        </div>
        <div className="glass-card text-center">
          <h4 style={{ color: '#4b5563' }}>High Concern</h4>
          <p style={{ fontSize: '2rem', fontWeight: 'bold', color: 'var(--score-high-concern)' }}>{highConcern}</p>
        </div>
      </div>

      <div className="glass-card">
        <div className="flex justify-between items-center mb-4">
          <h3 style={{ fontSize: '1.4rem', color: '#111827' }}>Recent Scans</h3>
          <Link to="/history" style={{ color: 'var(--primary-color)', fontWeight: 600 }}>View All</Link>
        </div>
        
        {loading ? (
          <p>Loading...</p>
        ) : scans.length === 0 ? (
          <p style={{ color: '#4b5563', textAlign: 'center', padding: '20px 0' }}>No scans yet. Start by scanning your food!</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ borderBottom: '2px solid var(--glass-border)', textAlign: 'left', color: '#374151' }}>
                  <th style={{ padding: '12px 8px' }}>Food</th>
                  <th style={{ padding: '12px 8px' }}>Category</th>
                  <th style={{ padding: '12px 8px' }}>Quality Score</th>
                  <th style={{ padding: '12px 8px' }}>Action</th>
                </tr>
              </thead>
              <tbody>
                {scans.slice(0, 5).map(scan => (
                  <tr key={scan._id} style={{ borderBottom: '1px solid #f3f4f6' }}>
                    <td style={{ padding: '12px 8px', fontWeight: 600 }}>
                      {scan.isFood === false
                        ? (scan.status === 'UNCERTAIN' || scan.status === 'LOW_IMAGE_QUALITY' ? 'Unclear Photo' : 'No Food Detected')
                        : (scan.biryaniVariant?.display_name || scan.detectedFood)}
                    </td>
                    <td style={{ padding: '12px 8px', color: '#4b5563' }}>
                      {scan.isFood === false ? (scan.status === 'UNCERTAIN' || scan.status === 'LOW_IMAGE_QUALITY' ? 'Uncertain' : 'Not Food') : scan.category}
                    </td>
                    <td style={{ padding: '12px 8px', color: scan.isFood === false ? '#dc2626' : getScoreColor(scan.finalQualityScore ?? scan.score), fontWeight: 'bold' }}>
                      {scan.isFood === false
                        ? 'Rejected'
                        : (typeof scan.finalQualityScore === 'number'
                          ? `${scan.finalQualityScore}/100`
                          : (typeof scan.qualityScore === 'number'
                            ? `${scan.qualityScore}/100 (Visual only)`
                            : 'Classified'))}
                    </td>
                    <td style={{ padding: '12px 8px' }}>
                      <Link to={`/result/${scan._id}`} style={{ color: 'var(--primary-color)', fontWeight: 600 }}>View</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default Dashboard;
