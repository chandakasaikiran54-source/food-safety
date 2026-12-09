import React, { useContext, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AuthContext } from '../context/AuthContext';
import { FiClipboard, FiSearch, FiAlertTriangle, FiClock, FiCheckCircle, FiArrowRight } from 'react-icons/fi';
import api from '../utils/api';

const QUEUE_SECTIONS = [
  { key: 'Pending Review', label: 'Pending Review', accent: '#ea580c', softBg: '#fff7ed', border: '#fed7aa' },
  { key: 'In Review', label: 'In Review', accent: '#d97706', softBg: '#fffbeb', border: '#fde68a' },
  { key: 'Completed', label: 'Completed', accent: '#15803d', softBg: '#f0fdf4', border: '#bbf7d0' },
];

const InspectorDashboard = () => {
  const { user } = useContext(AuthContext);
  const [queuesData, setQueuesData] = useState({
    queues: { 'Pending Review': [], 'In Review': [], Completed: [] },
    counts: { pendingReview: 0, inReview: 0, completed: 0, total: 0 },
  });
  const [stats, setStats] = useState(null);
  const [activeQueueFilter, setActiveQueueFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const fetchDashboard = async () => {
      setLoading(true);
      setError('');
      try {
        const [reviewsRes, statsRes] = await Promise.all([
          api.get('/officers/reviews'),
          api.get('/officers/dashboard-stats'),
        ]);
        if (!active) return;
        if (reviewsRes.data?.data) {
          setQueuesData(reviewsRes.data.data);
        }
        if (statsRes.data?.data) {
          setStats(statsRes.data.data);
        }
      } catch (err) {
        if (!active) return;
        setError(
          err.response?.data?.message ||
            'Unable to load inspector queues. Verify your officer credentials.'
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchDashboard();
    return () => {
      active = false;
    };
  }, []);

  const visibleSections =
    activeQueueFilter === 'ALL'
      ? QUEUE_SECTIONS
      : QUEUE_SECTIONS.filter((s) => s.key === activeQueueFilter);

  return (
    <div
      className="animate-fade-in"
      style={{ padding: '28px 5% 60px', maxWidth: '1160px', margin: '0 auto' }}
    >
      {/* Header */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: '24px',
          flexWrap: 'wrap',
          gap: '16px',
        }}
      >
        <div>
          <span
            style={{
              display: 'inline-block',
              fontSize: '0.78rem',
              fontWeight: 700,
              textTransform: 'uppercase',
              color: '#ea580c',
              letterSpacing: '0.04em',
              marginBottom: '4px',
            }}
          >
            FoodSafe AI Official Portal
          </span>
          <h1 style={{ fontSize: '2rem', color: '#111827', margin: '0 0 4px' }}>
            Inspector Dashboard
          </h1>
          <p style={{ color: '#4b5563', fontSize: '0.95rem' }}>
            Welcome, Inspector {user?.name}{' '}
            {user?.officerId && (
              <span
                style={{
                  marginLeft: '8px',
                  padding: '3px 10px',
                  borderRadius: '999px',
                  background: '#fff7ed',
                  border: '1px solid #fed7aa',
                  color: '#9a3412',
                  fontSize: '0.82rem',
                  fontWeight: 700,
                }}
              >
                ID: {user.officerId}
              </span>
            )}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <Link to="/restaurants/search" className="btn btn-secondary">
            <FiSearch style={{ marginRight: '6px' }} /> Restaurant Search
          </Link>
          <Link to="/inspect" className="btn btn-primary">
            <FiClipboard style={{ marginRight: '6px' }} /> New Restaurant Inspection
          </Link>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          style={{
            background: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#b91c1c',
            padding: '12px 16px',
            borderRadius: '10px',
            marginBottom: '20px',
          }}
        >
          {error}
        </div>
      )}

      {loading ? (
        <div style={{ textAlign: 'center', padding: '48px 0', color: '#4b5563' }}>
          Loading inspector queues...
        </div>
      ) : (
        <>
          {/* Three Queue Counter Cards */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
              gap: '16px',
              marginBottom: '22px',
            }}
          >
            <button
              type="button"
              onClick={() =>
                setActiveQueueFilter(
                  activeQueueFilter === 'Pending Review' ? 'ALL' : 'Pending Review'
                )
              }
              className="glass-card"
              style={{
                textAlign: 'left',
                cursor: 'pointer',
                borderTop: '4px solid #ea580c',
                background: activeQueueFilter === 'Pending Review' ? '#fff7ed' : '#ffffff',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: '#9a3412', fontWeight: 700, fontSize: '0.9rem' }}>
                <span>Pending Review</span>
                <FiAlertTriangle />
              </div>
              <p style={{ fontSize: '2rem', fontWeight: 800, color: '#111827', marginTop: '6px' }}>
                {queuesData.counts?.pendingReview ?? 0}
              </p>
            </button>

            <button
              type="button"
              onClick={() =>
                setActiveQueueFilter(activeQueueFilter === 'In Review' ? 'ALL' : 'In Review')
              }
              className="glass-card"
              style={{
                textAlign: 'left',
                cursor: 'pointer',
                borderTop: '4px solid #d97706',
                background: activeQueueFilter === 'In Review' ? '#fffbeb' : '#ffffff',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: '#92400e', fontWeight: 700, fontSize: '0.9rem' }}>
                <span>In Review</span>
                <FiClock />
              </div>
              <p style={{ fontSize: '2rem', fontWeight: 800, color: '#111827', marginTop: '6px' }}>
                {queuesData.counts?.inReview ?? 0}
              </p>
            </button>

            <button
              type="button"
              onClick={() =>
                setActiveQueueFilter(activeQueueFilter === 'Completed' ? 'ALL' : 'Completed')
              }
              className="glass-card"
              style={{
                textAlign: 'left',
                cursor: 'pointer',
                borderTop: '4px solid #15803d',
                background: activeQueueFilter === 'Completed' ? '#f0fdf4' : '#ffffff',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: '#166534', fontWeight: 700, fontSize: '0.9rem' }}>
                <span>Completed</span>
                <FiCheckCircle />
              </div>
              <p style={{ fontSize: '2rem', fontWeight: 800, color: '#111827', marginTop: '6px' }}>
                {queuesData.counts?.completed ?? 0}
              </p>
            </button>
          </div>

          {/* Queue Filter Strip */}
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '20px' }}>
            {['ALL', 'Pending Review', 'In Review', 'Completed'].map((tab) => {
              const active = activeQueueFilter === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setActiveQueueFilter(tab)}
                  style={{
                    padding: '7px 14px',
                    borderRadius: '999px',
                    cursor: 'pointer',
                    fontSize: '0.85rem',
                    fontWeight: 600,
                    background: active ? '#ea580c' : '#ffffff',
                    color: active ? '#ffffff' : '#4b5563',
                    border: `1px solid ${active ? '#ea580c' : '#fed7aa'}`,
                  }}
                >
                  {tab === 'ALL' ? 'All Queues' : tab}
                </button>
              );
            })}
          </div>

          {/* Three Queue Tables: Pending Review, In Review, Completed */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', marginBottom: '28px' }}>
            {visibleSections.map((section) => {
              const rows = queuesData.queues?.[section.key] || [];
              return (
                <section
                  key={section.key}
                  className="glass-card"
                  data-testid={`queue-${section.key.toLowerCase().replace(/\s+/g, '-')}`}
                  style={{ background: '#ffffff', borderLeft: `4px solid ${section.accent}` }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      marginBottom: '12px',
                    }}
                  >
                    <h2 style={{ fontSize: '1.2rem', color: '#111827', margin: 0 }}>
                      {section.label}
                    </h2>
                    <span
                      style={{
                        background: section.softBg,
                        border: `1px solid ${section.border}`,
                        color: section.accent,
                        padding: '3px 10px',
                        borderRadius: '999px',
                        fontSize: '0.82rem',
                        fontWeight: 700,
                      }}
                    >
                      {rows.length} {rows.length === 1 ? 'case' : 'cases'}
                    </span>
                  </div>

                  {rows.length === 0 ? (
                    <p style={{ color: '#6b7280', fontSize: '0.9rem', padding: '10px 0' }}>
                      No scans currently in {section.label}.
                    </p>
                  ) : (
                    <div style={{ overflowX: 'auto' }}>
                      <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                        <thead>
                          <tr style={{ borderBottom: '1px solid #fed7aa', textAlign: 'left', fontSize: '0.84rem', color: '#6b7280' }}>
                            <th style={{ padding: '10px 8px' }}>Dish</th>
                            <th style={{ padding: '10px 8px' }}>Scan Date</th>
                            <th style={{ padding: '10px 8px' }}>Reason for Review</th>
                            <th style={{ padding: '10px 8px' }}>Status</th>
                            <th style={{ padding: '10px 8px', textAlign: 'right' }}>Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((row) => (
                            <tr
                              key={row._id}
                              data-testid={`review-row-${row.scanId || row._id}`}
                              style={{ borderBottom: '1px solid #f3f4f6' }}
                            >
                              <td style={{ padding: '12px 8px', fontWeight: 700, color: '#111827' }}>
                                {row.dishName || 'Food Item'}
                                {row.complaintCount > 1 && (
                                  <span
                                    style={{
                                      marginLeft: '8px',
                                      fontSize: '0.74rem',
                                      background: '#fff7ed',
                                      border: '1px solid #fed7aa',
                                      color: '#9a3412',
                                      padding: '2px 7px',
                                      borderRadius: '999px',
                                    }}
                                  >
                                    {row.complaintCount} complaints
                                  </span>
                                )}
                              </td>
                              <td style={{ padding: '12px 8px', color: '#4b5563', fontSize: '0.88rem', whiteSpace: 'nowrap' }}>
                                {row.scanDate ? new Date(row.scanDate).toLocaleDateString() : 'N/A'}
                              </td>
                              <td style={{ padding: '12px 8px', color: '#374151', fontSize: '0.88rem' }}>
                                {(row.reasons || []).join(' • ')}
                                {row.flaggedForOnSite && (
                                  <span
                                    style={{
                                      marginLeft: '8px',
                                      fontSize: '0.74rem',
                                      fontWeight: 700,
                                      color: '#b45309',
                                      background: '#fef3c7',
                                      padding: '2px 6px',
                                      borderRadius: '6px',
                                    }}
                                  >
                                    On-site recommended
                                  </span>
                                )}
                              </td>
                              <td style={{ padding: '12px 8px' }}>
                                <span
                                  style={{
                                    background: section.softBg,
                                    border: `1px solid ${section.border}`,
                                    color: section.accent,
                                    padding: '4px 10px',
                                    borderRadius: '999px',
                                    fontSize: '0.8rem',
                                    fontWeight: 700,
                                    whiteSpace: 'nowrap',
                                  }}
                                >
                                  {row.reviewQueueStatus}
                                </span>
                              </td>
                              <td style={{ padding: '12px 8px', textAlign: 'right' }}>
                                <Link
                                  to={`/inspector/reviews/${row._id}`}
                                  className="btn btn-primary"
                                  style={{ padding: '6px 12px', fontSize: '0.84rem' }}
                                >
                                  Review <FiArrowRight style={{ marginLeft: '4px' }} />
                                </Link>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              );
            })}
          </div>

          {/* Restaurant Inspections Summary (Preserved) */}
          <div className="glass-card" style={{ background: '#ffffff' }}>
            <h3 style={{ fontSize: '1.15rem', color: '#111827', marginBottom: '12px' }}>
              Recent Premises Inspections ({stats?.totalInspections || 0})
            </h3>
            {!stats?.recentInspections || stats.recentInspections.length === 0 ? (
              <p style={{ color: '#6b7280', fontSize: '0.9rem' }}>
                No restaurant premises inspections recorded yet.
              </p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid #fed7aa', textAlign: 'left', color: '#6b7280', fontSize: '0.84rem' }}>
                      <th style={{ padding: '10px 8px' }}>Date</th>
                      <th style={{ padding: '10px 8px' }}>Food Status</th>
                      <th style={{ padding: '10px 8px' }}>Hygiene Rating</th>
                      <th style={{ padding: '10px 8px' }}>Next Due</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.recentInspections.map((insp) => (
                      <tr key={insp._id} style={{ borderBottom: '1px solid #f3f4f6' }}>
                        <td style={{ padding: '10px 8px', color: '#1f2937' }}>
                          {insp.date ? new Date(insp.date).toLocaleDateString() : 'N/A'}
                        </td>
                        <td style={{ padding: '10px 8px', color: '#1f2937' }}>{insp.foodStatus}</td>
                        <td style={{ padding: '10px 8px', fontWeight: 700, color: '#1f2937' }}>
                          {insp.hygieneRating}/5
                        </td>
                        <td style={{ padding: '10px 8px', color: '#4b5563' }}>
                          {insp.nextInspectionDate
                            ? new Date(insp.nextInspectionDate).toLocaleDateString()
                            : 'N/A'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};

export default InspectorDashboard;
