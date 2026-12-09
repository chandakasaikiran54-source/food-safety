const jwt = require('jsonwebtoken');
const mongoose = require('mongoose');
const User = require('../models/User');
const VerifiedOfficer = require('../models/VerifiedOfficer');

const protect = async (req, res, next) => {
    let token;

    if (req.headers.authorization && req.headers.authorization.startsWith('Bearer')) {
        try {
            if (!process.env.JWT_SECRET || !String(process.env.JWT_SECRET).trim()) {
                return res.status(503).json({
                    success: false,
                    status: 'AUTH_CONFIG_UNAVAILABLE',
                    message: 'Server authentication configuration error: JWT_SECRET is not set.',
                });
            }

            token = req.headers.authorization.split(' ')[1];
            const decoded = jwt.verify(token, process.env.JWT_SECRET);

            if (mongoose.connection.readyState !== 1) {
                return res.status(503).json({
                    success: false,
                    status: 'DATABASE_UNAVAILABLE',
                    message: 'Database is temporarily unavailable. Please try again.',
                });
            }

            const user = await User.findById(decoded.id).select('-password');
            if (!user) {
                return res.status(401).json({ success: false, message: 'Not authorized, user not found' });
            }

            req.user = user;
            return next();
        } catch (error) {
            console.error('Auth token verification failed:', error.message);
            return res.status(401).json({ success: false, message: 'Not authorized, token failed' });
        }
    }

    return res.status(401).json({ success: false, message: 'Not authorized, no token' });
};

const requireVerifiedInspector = async (req, res, next) => {
    try {
        if (!req.user) {
            return res.status(401).json({ success: false, message: 'Authentication required.' });
        }
        if (req.user.role !== 'officer' && req.user.role !== 'admin') {
            return res.status(403).json({
                success: false,
                message: 'Access denied: verified inspector role required.',
            });
        }
        if (!req.user.officerId || !String(req.user.officerId).trim()) {
            return res.status(403).json({
                success: false,
                message: 'Access denied: officer verification against official registry is required.',
            });
        }
        const officialRecord = await VerifiedOfficer.findOne({ officerId: String(req.user.officerId).trim() });
        if (!officialRecord || officialRecord.verificationStatus !== 'VERIFIED') {
            return res.status(403).json({
                success: false,
                message: 'Access denied: inspector record is not verified or is inactive.',
            });
        }
        req.verifiedOfficer = officialRecord;
        return next();
    } catch (error) {
        console.error('Inspector role verification failed:', error.message);
        return res.status(500).json({ success: false, message: 'Unable to verify inspector authorization.' });
    }
};

module.exports = { protect, requireVerifiedInspector };
