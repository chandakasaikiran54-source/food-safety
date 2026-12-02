const jwt = require('jsonwebtoken');
const mongoose = require('mongoose');
const User = require('../models/User');

const generateToken = (id) => {
    if (!process.env.JWT_SECRET) {
        throw new Error('Server authentication configuration error: JWT_SECRET is not set.');
    }
    return jwt.sign({ id }, process.env.JWT_SECRET, {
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

exports.registerUser = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

    const { name, email, password } = req.body;
    try {
        if (!name || !email || !password) {
            res.status(400);
            throw new Error('Please provide all fields');
        }

        const normalizedEmail = String(email).trim().toLowerCase();
        const userExists = await User.findOne({ email: normalizedEmail });
        if (userExists) {
            res.status(400);
            throw new Error('Email already exists');
        }

        const user = await User.create({
            name: String(name).trim(),
            email: normalizedEmail,
            password
        });

        if (user) {
            res.status(201).json({
                success: true,
                data: {
                    _id: user._id,
                    name: user.name,
                    email: user.email,
                    role: user.role,
                    token: generateToken(user._id)
                }
            });
        } else {
            res.status(400);
            throw new Error('Invalid user data');
        }
    } catch (error) {
        next(error);
    }
};

exports.loginUser = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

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

        if (user && (await user.matchPassword(password))) {
            res.json({
                success: true,
                data: {
                    _id: user._id,
                    name: user.name,
                    email: user.email,
                    role: user.role,
                    officerId: user.officerId,
                    token: generateToken(user._id)
                }
            });
        } else {
            res.status(401);
            throw new Error('Invalid credentials');
        }
    } catch (error) {
        next(error);
    }
};

exports.getProfile = async (req, res, next) => {
    if (!ensureDbReady(res)) return;

    try {
        const user = await User.findById(req.user._id).select('-password');
        if (user) {
            res.json({ success: true, data: user });
        } else {
            res.status(404);
            throw new Error('User not found');
        }
    } catch (error) {
        next(error);
    }
};
