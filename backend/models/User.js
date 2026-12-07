const mongoose = require('mongoose');
const bcrypt = require('bcryptjs');

const userSchema = new mongoose.Schema(
    {
        name: {
            type: String,
            required: true,
            trim: true
        },

        email: {
            type: String,
            required: true,
            unique: true,
            lowercase: true,
            trim: true
        },

        password: {
            type: String,
            required: true
        },

        role: {
            type: String,
            enum: ['user', 'officer', 'admin'],
            default: 'user'
        },
        officerId: {
            type: String,
            trim: true
        },
        resetPasswordTokenHash: {
            type: String,
            select: false
        },
        resetPasswordExpires: {
            type: Date,
            select: false
        }
    },
    {
        timestamps: true
    }
);

// Hash password before saving without double-hashing existing bcrypt digests
userSchema.pre('save', async function () {
    if (!this.isModified('password') || !this.password) {
        return;
    }
    if (/^\$2[aby]\$\d{2}\$.{53}$/.test(this.password)) {
        return;
    }

    const salt = await bcrypt.genSalt(10);
    this.password = await bcrypt.hash(this.password, salt);
});

// Match password
userSchema.methods.matchPassword = async function (enteredPassword) {
    return await bcrypt.compare(enteredPassword, this.password);
};

module.exports = mongoose.model('User', userSchema);