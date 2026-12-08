const axios = require('axios');
const path = require('path');
const fs = require('fs');
const FormData = require('form-data');

/**
 * Controller for Rice Intelligence Analysis
 * Connects Express backend with Python AI microservice.
 */
exports.analyzeRice = async (req, res, next) => {
    try {
        if (!req.file) {
            return res.status(400).json({
                success: false,
                message: 'Please upload an image of rice (raw grains or cooked Biryani rice).'
            });
        }

        if (req.file.size === 0 || (req.file.buffer && req.file.buffer.length === 0)) {
            return res.status(400).json({
                success: false,
                message: 'Uploaded image file is empty. Please choose a valid JPG, PNG, or WEBP image.'
            });
        }

        const aiServiceBase = (process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000')
            .replace(/\/analyze$/, '')
            .replace(/\/+$/, '');

        const targetUrl = `${aiServiceBase}/api/rice-intelligence/analyze`;
        const uploadName = req.file.originalname || req.file.filename || 'rice-upload.jpg';
        console.log(`[Rice Intelligence Controller] Calling AI service at: ${targetUrl}`);

        const formData = new FormData();
        if (req.file.buffer) {
            formData.append('image', req.file.buffer, {
                filename: uploadName,
                contentType: req.file.mimetype || 'image/jpeg',
            });
        } else {
            const absolutePath = path.resolve(req.file.path);
            formData.append('image', fs.createReadStream(absolutePath), uploadName);
        }
        formData.append('filename', uploadName);

        if (req.body && req.body.weight) {
            formData.append('weight', req.body.weight);
        }

        const isLoopbackAi = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/i.test(aiServiceBase);
        try {
            const response = await axios.post(targetUrl, formData, {
                headers: formData.getHeaders(),
                timeout: 20000,
                ...(isLoopbackAi ? { proxy: false } : {}),
            });

            return res.status(200).json({
                success: true,
                ...response.data
            });
        } catch (error) {
            if (error.response) {
                console.error(`[Rice Controller] AI Service returned error: ${error.response.status}`, error.response.data);
                return res.status(error.response.status).json({
                    success: false,
                    ...error.response.data
                });
            }
            console.error(`[Rice Controller] AI Service unreachable:`, error.message);
            return res.status(503).json({
                success: false,
                message: 'Rice Intelligence AI Service is currently unavailable.'
            });
        }
    } catch (err) {
        console.error(`[Rice Controller] Server error:`, err);
        return res.status(500).json({
            success: false,
            message: 'Internal server error during rice intelligence analysis.'
        });
    }
};
