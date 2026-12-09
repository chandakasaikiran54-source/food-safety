const crypto = require('crypto');
const jwt = require('jsonwebtoken');
const mongoose = require('mongoose');
const User = require('../models/User');

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const getJwtSecret = () => {
    const secret = process.env.JWT_SECRET;
    if (!secret || !String(secret).trim()) {
        return null;
    }
    return String(secret);
};

const generateToken = (id) => {
    const secret = getJwtSecret();
    if (!secret) {
        throw new Error('Server authentication configuration error: JWT_SECRET is not set.');
    }
    return jwt.sign({ id }, secret, {
        expiresIn: '30d',
    });
};

const ensureDbReady = (res) => {
    if (mongoose.connection.readyState !== 1) {
        res.status(503).json({
            success: false,
            status: 'DATABASE_UNAVAILABLE',
            message: 'Database is temporarily unavailable. Please verify MongoDB connection and network access.',
        });
        return false;
    }
    return true;
};

const ensureAuthConfigured = (res) => {
    if (!getJwtSecret()) {
        res.status(503).json({
            success: false,
            status: 'AUTH_CONFIG_UNAVAILABLE',
            message: 'Server authentication configuration error: JWT_SECRET is not set. Please configure JWT_SECRET in the backend environment.',
        });
        return false;
    }
    return true;
};

exports.registerUser = async (req, res, next) => {
    if (!ensureDbReady(res) || !ensureAuthConfigured(res)) return;

    const { name, email, password, role, officerId } = req.body;
    try {
        if ((role && String(role).toLowerCase() !== 'user') || (officerId && String(officerId).trim())) {
            return res.status(403).json({
                success: false,
                code: 'ROLE_FORBIDDEN',
                message: 'Public registration cannot grant inspector or admin access. Verify officer credentials after registration.',
            });
        }
        if (!name || !email || !password || !String(name).trim()) {
            res.status(400);
            throw new Error('Please provide all fields');
        }

        const normalizedEmail = String(email).trim().toLowerCase();
        if (!EMAIL_PATTERN.test(normalizedEmail)) {
            res.status(400);
            throw new Error('Please provide a valid email address');
        }

        const userExists = await User.findOne({ email: normalizedEmail });
        if (userExists) {
            return res.status(409).json({
                success: false,
                code: 'EMAIL_EXISTS',
                errorCode: 'EMAIL_EXISTS',
                message: 'Email already exists',
            });
        }

        const user = await User.create({
            name: String(name).trim(),
            email: normalizedEmail,
            password: String(password),
            role: 'user',
        });

        let token;
        try {
            token = generateToken(user._id);
        } catch (tokenErr) {
            await User.deleteOne({ _id: user._id }).catch(() => {});
            throw tokenErr;
        }

        return res.status(201).json({
            success: true,
            message: 'Account created successfully.',
            data: {
                _id: user._id,
                name: user.name,
                email: user.email,
                role: user.role,
                token,
            },
        });
    } catch (error) {
        if (error && error.code === 11000) {
            return res.status(409).json({
                success: false,
                code: 'EMAIL_EXISTS',
                errorCode: 'EMAIL_EXISTS',
                message: 'Email already exists',
            });
        }
        next(error);
    }
};

exports.loginUser = async (req, res, next) => {
    if (!ensureDbReady(res) || !ensureAuthConfigured(res)) return;

    const { email, password } = req.body;
    try {
        if (!email || !password) {
            res.status(400);
            throw new Error('Please provide credentials');
        }

        const identifier = String(email).trim();
        let user;
        if (identifier.includes('@')) {
            user = await User.findOne({ email: identifier.toLowerCase() });
        } else {
            user = await User.findOne({ officerId: identifier });
        }

        if (user && (await user.matchPassword(String(password)))) {
            const token = generateToken(user._id);
            return res.json({
                success: true,
                data: {
                    _id: user._id,
                    name: user.name,
                    email: user.email,
                    role: user.role,
                    officerId: user.officerId,
                    token,
                },
            });
        }

        res.status(401);
        throw new Error('Invalid credentials');
    } catch (error) {
        next(error);
    }
};

exports.getProfile = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

    try {
        const user = await User.findById(req.user._id).select('-password');
        if (user) {
            return res.json({ success: true, data: user });
        }
        res.status(404);
        throw new Error('User not found');
    } catch (error) {
        next(error);
    }
};

exports.requestPasswordReset = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

    try {
        const rawEmail = req.body?.email;
        if (!rawEmail) {
            res.status(400);
            throw new Error('Please provide your registered email address');
        }

        const normalizedEmail = String(rawEmail).trim().toLowerCase();
        if (!EMAIL_PATTERN.test(normalizedEmail)) {
            res.status(400);
            throw new Error('Please provide a valid email address');
        }

        const user = await User.findOne({ email: normalizedEmail });
        if (user) {
            const rawToken = crypto.randomBytes(32).toString('hex');
            const tokenHash = crypto.createHash('sha256').update(rawToken).digest('hex');
            const expires = new Date(Date.now() + 15 * 60 * 1000);

            if (typeof User.updateOne === 'function') {
                await User.updateOne(
                    { _id: user._id },
                    { $set: { resetPasswordTokenHash: tokenHash, resetPasswordExpires: expires } }
                );
            } else {
                user.resetPasswordTokenHash = tokenHash;
                user.resetPasswordExpires = expires;
                await user.save();
            }
        }

        return res.json({
            success: true,
            message:
                'If an account exists for that email, a time-limited password recovery token has been issued. Accounts created earlier can also sign in directly with their chosen password once server authentication is configured.',
        });
    } catch (error) {
        next(error);
    }
};

exports.resetPassword = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

    try {
        const token = req.body?.token || req.params?.token;
        const newPassword = req.body?.password;
        if (!token || !newPassword) {
            res.status(400);
            throw new Error('Recovery token and new password are required');
        }

        const tokenHash = crypto.createHash('sha256').update(String(token).trim()).digest('hex');
        const user = await User.findOne({
            resetPasswordTokenHash: tokenHash,
            resetPasswordExpires: { $gt: new Date() },
        });

        if (!user) {
            res.status(400);
            throw new Error('Invalid or expired password recovery token');
        }

        user.password = String(newPassword);
        user.resetPasswordTokenHash = undefined;
        user.resetPasswordExpires = undefined;
        await user.save();

        return res.json({
            success: true,
            message: 'Password updated successfully. Please log in with your new password.',
        });
    } catch (error) {
        next(error);
    }
};

exports.changePassword = async (req, res, next) => {
    if (!ensureDbReady(res) || !ensureAuthConfigured(res)) return;

    try {
        const { currentPassword, newPassword } = req.body || {};
        if (!currentPassword || !newPassword) {
            res.status(400);
            throw new Error('Current password and new password are required');
        }

        const user = await User.findById(req.user._id);
        if (!user || !(await user.matchPassword(String(currentPassword)))) {
            res.status(401);
            throw new Error('Current password is incorrect');
        }

        user.password = String(newPassword);
        await user.save();

        const token = generateToken(user._id);
        return res.json({
            success: true,
            message: 'Password changed successfully.',
            data: { token },
        });
    } catch (error) {
        next(error);
    }
};
