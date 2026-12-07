const jwt = require('jsonwebtoken');
const mongoose = require('mongoose');
const User = require('../models/User');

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

module.exports = { protect };
