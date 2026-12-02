const express = require("express");
const mongoose = require("mongoose");
const cors = require("cors");
const dotenv = require("dotenv");
const axios = require("axios");
const fs = require("fs");
const path = require("path");
const { errorHandler } = require('./middleware/errorMiddleware');
const VerifiedOfficer = require('./models/VerifiedOfficer');

dotenv.config();

const app = express();

const uploadsDir = path.join(__dirname, 'uploads');
fs.mkdirSync(uploadsDir, { recursive: true });

// Middleware
app.use(cors());
app.use(express.json());
app.use('/uploads', express.static(uploadsDir));

// API Routes
app.use('/api/auth', require('./routes/authRoutes'));
app.use('/api/scans', require('./routes/scanRoutes'));
app.use('/api/restaurants', require('./routes/restaurantRoutes'));
app.use('/api/officers', require('./routes/officerRoutes'));
app.use('/api/complaints', require('./routes/complaintRoutes'));
app.use('/api/raw-food', require('./routes/rawFoodRoutes'));
app.use('/api/microbial', require('./routes/microbialRoutes'));
app.use('/api/food-identification', require('./routes/foodIdentificationRoutes'));
app.use('/api/rice', require('./routes/riceRoutes'));
app.use('/api/biryani', require('./routes/biryaniRoutes'));

let lastDbError = null;
let officerSeeded = false;

const sanitizeDbMessage = (msg) => {
  if (!msg) return null;
  return String(msg).replace(/mongodb(\+srv)?:\/\/[^\s@]+@/gi, 'mongodb$1://<redacted>@');
};

// Health Endpoints
app.get('/api/health/db', (_req, res) => {
  const isDbConnected = mongoose.connection.readyState === 1;
  res.status(isDbConnected ? 200 : 503).json({
    success: isDbConnected,
    database: isDbConnected ? 'connected' : 'disconnected',
    detail: isDbConnected ? null : (lastDbError || 'MongoDB is not connected'),
  });
});

app.get('/api/health', async (_req, res) => {
  const isDbConnected = mongoose.connection.readyState === 1;
  const aiServiceBase = (process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000')
    .replace(/\/analyze$/, '')
    .replace(/\/+$/, '');

  let aiHealth = { model_loaded: false, status: 'unreachable' };
  let aiReady = false;
  const isLoopbackAi = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/i.test(aiServiceBase);
  try {
    const aiRes = await axios.get(`${aiServiceBase}/api/health`, {
      timeout: 2500,
      ...(isLoopbackAi ? { proxy: false } : {}),
    });
    aiHealth = aiRes.data || {};
    aiReady = Boolean(aiRes.status === 200 && aiHealth.model_loaded);
  } catch (err) {
    aiHealth = {
      model_loaded: false,
      status: 'unavailable',
      message: err.response?.data?.message || err.message,
    };
  }

  res.status(200).json({
    success: true,
    server: 'running',
    database: isDbConnected ? 'connected' : 'disconnected',
    db_ready: isDbConnected,
    db_error: isDbConnected ? null : lastDbError,
    model_loaded: aiReady,
    ai_service: aiHealth,
  });
});

// JSON 404 for unknown API paths
app.use('/api', (_req, res) => {
  res.status(404).json({
    success: false,
    status: 'NOT_FOUND',
    message: 'Requested API endpoint is not available in this deployment.',
  });
});

// Error Handler for API routes
app.use(errorHandler);

// Serve built React SPA when frontend/dist exists
const frontendDist = path.resolve(__dirname, '..', 'frontend', 'dist');
const frontendIndex = path.join(frontendDist, 'index.html');
if (fs.existsSync(frontendIndex)) {
  app.use(express.static(frontendDist));
  app.use((req, res, next) => {
    if (
      req.method !== 'GET' ||
      req.path === '/api' ||
      req.path.startsWith('/api/') ||
      req.path.startsWith('/uploads/')
    ) {
      return next();
    }
    return res.sendFile(frontendIndex);
  });
} else {
  app.get('/', (_req, res) => {
    res.json({ success: true, message: "FoodSafe AI Backend is running" });
  });
}

const seedMockOfficer = async () => {
  if (officerSeeded) return;
  try {
    const officerExists = await VerifiedOfficer.findOne({ officerId: 'FDA-HYD-001' });
    if (!officerExists) {
      await VerifiedOfficer.create({
        officerId: 'FDA-HYD-001',
        name: 'System Admin',
        state: 'Telangana',
        district: 'Hyderabad',
        verificationStatus: 'VERIFIED'
      });
      console.log('Mock Officer seeded: FDA-HYD-001');
    }
    officerSeeded = true;
  } catch (e) {
    console.error("Error seeding mock officer:", e.message);
  }
};

let reconnectTimer = null;
const scheduleMongoRetry = () => {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectMongoWithRetry();
  }, 15000);
  reconnectTimer.unref();
};

const connectMongoWithRetry = async () => {
  const mongoUri = process.env.MONGO_URI;
  if (!mongoUri) {
    lastDbError = 'MONGO_URI environment variable is not configured.';
    console.error(`MongoDB connection skipped: ${lastDbError}`);
    return;
  }

  if (mongoose.connection.readyState === 1 || mongoose.connection.readyState === 2) {
    return;
  }

  try {
    await mongoose.connect(mongoUri, { serverSelectionTimeoutMS: 10000 });
    lastDbError = null;
    console.log("MongoDB connected successfully");
    await seedMockOfficer();
  } catch (err) {
    lastDbError = sanitizeDbMessage(`${err.name}: ${err.message}`);
    console.error("MongoDB connection failed:", lastDbError);
    scheduleMongoRetry();
  }
};

mongoose.connection.on('disconnected', () => {
  if (!lastDbError) {
    lastDbError = 'MongoDB connection disconnected.';
  }
  scheduleMongoRetry();
});

mongoose.connection.on('connected', () => {
  lastDbError = null;
});

const PORT = Number(process.env.PORT) || 5000;
const HOST = process.env.HOST || '0.0.0.0';

app.listen(PORT, HOST, () => {
  console.log(`Server running on http://${HOST}:${PORT}`);
  connectMongoWithRetry();
});
