import React, { useState } from 'react';
import { FiChevronDown, FiChevronUp } from 'react-icons/fi';

const ExpandableSection = ({
  title,
  icon = null,
  accentColor = '#ea580c',
  defaultOpen = true,
  forceOpen = null,
  badge = null,
  testId = undefined,
  children,
}) => {
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isOpen = forceOpen !== null ? forceOpen : internalOpen;

  return (
    <div
      data-testid={testId}
      className="glass-card"
      style={{
        borderLeft: `4px solid ${accentColor}`,
        padding: '20px 22px',
        transition: 'all 0.2s ease',
      }}
    >
      <button
        type="button"
        onClick={() => setInternalOpen((v) => !v)}
        style={{
          width: '100%',
          background: 'none',
          border: 'none',
          padding: 0,
          marginBottom: isOpen ? '14px' : 0,
          paddingBottom: isOpen ? '10px' : 0,
          borderBottom: isOpen ? '1px solid var(--glass-border)' : 'none',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          cursor: 'pointer',
          color: accentColor,
          textAlign: 'left',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', fontSize: '1.05rem', fontWeight: 700 }}>
          {icon}
          {title}
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '10px', flexShrink: 0 }}>
          {badge}
          {isOpen ? <FiChevronUp size={18} /> : <FiChevronDown size={18} />}
        </span>
      </button>

      {isOpen && <div>{children}</div>}
    </div>
  );
};

export default ExpandableSection;
