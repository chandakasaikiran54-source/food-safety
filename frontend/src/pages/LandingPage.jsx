import React from 'react';
import { Link } from 'react-router-dom';
import { FiCamera, FiShield, FiAlertTriangle } from 'react-icons/fi';
import BiryaniUploadCard from '../components/BiryaniUploadCard';

const LandingPage = () => {
  return (
    <div className="animate-fade-in" style={{ padding: '32px 5%' }}>
      <header className="text-center mb-8">
        <h1 style={{ fontSize: 'clamp(2rem, 4vw, 3rem)', marginBottom: '12px', fontWeight: '800' }}>
          FoodSafe AI — Dish Recognition
        </h1>
        <p style={{ fontSize: '1.1rem', color: '#cbd5e1', maxWidth: '640px', margin: '0 auto 28px' }}>
          Upload a dish photo right from your phone or browser to run our verified MobileNetV2 TensorFlow Lite classifier.
        </p>
      </header>

      <section className="mb-8">
        <BiryaniUploadCard compact />
      </section>

      <section className="glass-card mb-8" style={{ maxWidth: '760px', margin: '0 auto 32px', textAlign: 'center' }}>
        <h3 style={{ marginBottom: '16px', color: '#cbd5e1' }}>Inspector &amp; Full Platform Access</h3>
        <div className="flex justify-center gap-4 flex-wrap" style={{ justifyContent: 'center', flexWrap: 'wrap' }}>
          <Link to="/login" className="btn btn-primary" style={{ gap: '8px' }}>
            <FiCamera /> User Login
          </Link>
          <Link to="/officer-login" className="btn btn-secondary" style={{ gap: '8px' }}>
            <FiShield /> Food Inspector Mode
          </Link>
        </div>
      </section>

      <section className="glass-card mb-8" style={{ maxWidth: '960px', margin: '0 auto 32px' }}>
        <h2 className="text-center mb-4" style={{ fontSize: '1.75rem' }}>How It Works</h2>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '24px', textAlign: 'center' }}>
          <div>
            <FiCamera size={40} color="var(--primary-color)" />
            <h3 className="mt-4 mb-2">1. Upload a Photo</h3>
            <p style={{ color: '#cbd5e1' }}>Choose a JPG, PNG, or WEBP photo from your camera or gallery.</p>
          </div>
          <div>
            <FiShield size={40} color="var(--secondary-color)" />
            <h3 className="mt-4 mb-2">2. TFLite Inference</h3>
            <p style={{ color: '#cbd5e1' }}>Images are resized to 224×224 RGB and scored using the verified MobileNetV2 TFLite model.</p>
          </div>
          <div>
            <FiAlertTriangle size={40} color="var(--warning-color)" />
            <h3 className="mt-4 mb-2">3. Instant Prediction</h3>
            <p style={{ color: '#cbd5e1' }}>View Biryani vs. Other Food prediction along with exact model score and threshold.</p>
          </div>
        </div>
      </section>

      <section className="glass-card mb-8" style={{ maxWidth: '960px', margin: '0 auto', borderLeft: '4px solid var(--error-color)' }}>
        <h3 className="flex items-center" style={{ color: 'var(--error-color)', gap: '8px', marginBottom: '12px' }}>
          <FiAlertTriangle /> Important AI Limitation
        </h3>
        <p style={{ lineHeight: '1.6', color: '#e2e8f0' }}>
          <strong>Visual dish classification cannot confirm chemical or microbial food safety.</strong>
          <br />
          This deployment is scoped to optical dish recognition (Biryani vs. Other Food). It does not detect bacteria, viruses, toxins, pesticides, or improper holding temperatures.
        </p>
      </section>
    </div>
  );
};

export default LandingPage;
